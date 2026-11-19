import { CfnOutput, Duration, RemovalPolicy, Stack, aws_events as events } from 'aws-cdk-lib';
import { HttpApi, CfnStage } from 'aws-cdk-lib/aws-apigatewayv2';
import { HttpLambdaIntegration } from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import { Alarm, ComparisonOperator, TreatMissingData } from 'aws-cdk-lib/aws-cloudwatch';
import { SnsAction } from 'aws-cdk-lib/aws-cloudwatch-actions';
import { SqsQueue } from 'aws-cdk-lib/aws-events-targets';
import { Architecture, Function as LambdaFunction, Runtime } from 'aws-cdk-lib/aws-lambda';
import { SqsEventSource } from 'aws-cdk-lib/aws-lambda-event-sources';
import { LogGroup, RetentionDays } from 'aws-cdk-lib/aws-logs';
import { Secret } from 'aws-cdk-lib/aws-secretsmanager';
import { Topic } from 'aws-cdk-lib/aws-sns';
import { EmailSubscription } from 'aws-cdk-lib/aws-sns-subscriptions';
import { Queue, QueueEncryption } from 'aws-cdk-lib/aws-sqs';
import { Trigger } from 'aws-cdk-lib/triggers';
import { Construct } from 'constructs';
import { trailPythonCode } from './python-code.js';

export interface TrailBackendProps {
  /** Suffix for physical names: '' for prod (main), '-sbx' for a sandbox, etc. */
  nameSuffix: string;
  /** Allowed browser origin(s) for the API (comma-separated). */
  corsOrigins: string;
  /** Contact URL placed in the fetcher's User-Agent. */
  fetchBotUrl: string;
  /** Email for alarm notifications; the subscription must be confirmed by the owner. */
  alertEmail?: string;
  /** Whether the weekly report EventBridge rule is enabled (Phase 8; default false). */
  weeklyReportsEnabled: boolean;
  llmModelSmart: string;
  llmModelFast: string;
  embeddingModel: string;
  llmDailyBudgetUsd: string;
}

/** Name of the secret James creates with scripts/put_secrets.sh. Values never enter Lambda env. */
export const SECRET_NAME = 'trail/prod/app';

/**
 * Every AWS resource Trail needs besides Amplify Hosting (DEPLOY.md section 5).
 * Plain aws-cdk-lib constructs only, so it can also be synthesized offline.
 */
export class TrailBackend extends Construct {
  public readonly httpApi: HttpApi;
  public readonly queue: Queue;
  public readonly dlq: Queue;

  constructor(scope: Construct, id: string, props: TrailBackendProps) {
    super(scope, id);
    const stack = Stack.of(this);
    const sfx = props.nameSuffix;

    // 1. Queues ---------------------------------------------------------------------------------
    this.dlq = new Queue(this, 'JobsDlq', {
      queueName: `trail-jobs-dlq${sfx}`,
      retentionPeriod: Duration.days(14),
      encryption: QueueEncryption.SQS_MANAGED,
      enforceSSL: true,
    });
    this.queue = new Queue(this, 'Jobs', {
      queueName: `trail-jobs${sfx}`,
      // >= 6x the worker timeout (300 s), per the Lambda + SQS guidance.
      visibilityTimeout: Duration.seconds(1800),
      retentionPeriod: Duration.days(4),
      encryption: QueueEncryption.SQS_MANAGED,
      enforceSSL: true,
      deadLetterQueue: { queue: this.dlq, maxReceiveCount: 3 },
    });

    // 2. Secret (created by scripts/put_secrets.sh; only imported here) ---------------------------
    const secret = Secret.fromSecretNameV2(this, 'AppSecret', SECRET_NAME);

    // Shared, NON-secret environment. No keys, passwords or URLs with credentials.
    const baseEnv: Record<string, string> = {
      ENV: 'prod',
      LOG_LEVEL: 'INFO',
      AWS_SECRET_ID: SECRET_NAME,
      QUEUE_BACKEND: 'sqs',
      SQS_QUEUE_URL: this.queue.queueUrl,
      DB_NULLPOOL: 'true',
      CORS_ORIGINS: props.corsOrigins,
      FETCH_BOT_URL: props.fetchBotUrl,
      ENABLE_YT_FETCH: 'false',
      AI_FAKE: 'false',
      AUTH_TEST_MODE: 'false',
      LLM_MODEL_SMART: props.llmModelSmart,
      LLM_MODEL_FAST: props.llmModelFast,
      EMBEDDING_MODEL: props.embeddingModel,
      LLM_DAILY_BUDGET_USD: props.llmDailyBudgetUsd,
      WEEKLY_REPORTS_ENABLED: String(props.weeklyReportsEnabled),
      // tiktoken ships its BPE file inside the package (scripts/build_lambda_bundle.sh).
      TIKTOKEN_CACHE_DIR: '/var/task/tiktoken_cache',
    };

    const code = trailPythonCode(); // one asset shared by all three functions

    const makeFunction = (
      key: string,
      name: string,
      handler: string,
      memorySize: number,
      timeout: Duration,
      description: string,
    ): LambdaFunction => {
      const functionName = `${name}${sfx}`;
      const fn = new LambdaFunction(this, key, {
        functionName,
        description,
        runtime: Runtime.PYTHON_3_12,
        architecture: Architecture.X86_64,
        code,
        handler,
        memorySize,
        timeout,
        environment: { ...baseEnv },
        logGroup: new LogGroup(this, `${key}Logs`, {
          logGroupName: `/aws/lambda/${functionName}`,
          retention: RetentionDays.TWO_WEEKS,
          removalPolicy: RemovalPolicy.DESTROY,
        }),
      });
      secret.grantRead(fn); // least privilege: this one secret, GetSecretValue + DescribeSecret
      return fn;
    };

    // 3. API Lambda + HTTP API --------------------------------------------------------------------
    // 29 s: API Gateway HTTP APIs cut integrations at 30 s; anything slower is a job.
    const apiFn = makeFunction('ApiFn', 'trail-api', 'trail.lambda_api.handler', 1024, Duration.seconds(29), 'Trail FastAPI via Mangum');
    this.queue.grantSendMessages(apiFn);

    this.httpApi = new HttpApi(this, 'HttpApi', {
      apiName: `trail-api${sfx}`,
      createDefaultStage: true,
      // No API Gateway CORS config on purpose: FastAPI's CORS middleware answers preflights, so
      // headers are never duplicated.
      defaultIntegration: new HttpLambdaIntegration('ApiIntegration', apiFn), // $default ANY route
    });
    // Stage throttling (SECURITY section 5): 20 rps, burst 40, applied to every route.
    const stage = this.httpApi.defaultStage?.node.defaultChild as CfnStage;
    stage.defaultRouteSettings = { throttlingRateLimit: 20, throttlingBurstLimit: 40 };

    // 4. Worker Lambda ----------------------------------------------------------------------------
    const workerFn = makeFunction('WorkerFn', 'trail-worker', 'trail.worker.lambda_handler.handler', 2048, Duration.seconds(300), 'Trail SQS job worker');
    workerFn.addEventSource(
      new SqsEventSource(this.queue, { batchSize: 5, reportBatchItemFailures: true, maxConcurrency: 5 }),
    );
    this.queue.grantSendMessages(workerFn); // the weekly fan-out enqueues per-user jobs

    // 5. Migrate Lambda + Trigger (runs before the API and worker update) -------------------------
    const migrateFn = makeFunction('MigrateFn', 'trail-migrate', 'trail.migrate_handler.handler', 512, Duration.seconds(120), 'Runs alembic upgrade head on deploy');
    new Trigger(this, 'MigrateOnDeploy', {
      handler: migrateFn,
      timeout: Duration.seconds(150),
      executeBefore: [apiFn, workerFn],
      executeOnHandlerChange: true,
    });

    // 6. Schedules --------------------------------------------------------------------------------
    new events.Rule(this, 'KeepAlive', {
      ruleName: `trail-keepalive${sfx}`,
      description: 'Daily SELECT 1 so the free-tier Supabase project never pauses',
      schedule: events.Schedule.expression('cron(0 9 * * ? *)'),
      enabled: true,
      targets: [new SqsQueue(this.queue, { message: events.RuleTargetInput.fromObject({ scheduled: 'keepalive' }) })],
    });
    new events.Rule(this, 'WeeklyFanout', {
      ruleName: `trail-weekly-fanout${sfx}`,
      description: 'Mondays: enqueue one weekly-report job per user (enabled in Phase 8)',
      schedule: events.Schedule.expression('cron(0 12 ? * MON *)'),
      enabled: props.weeklyReportsEnabled,
      targets: [new SqsQueue(this.queue, { message: events.RuleTargetInput.fromObject({ scheduled: 'weekly_fanout' }) })],
    });

    // 7. Alarms -> SNS email ----------------------------------------------------------------------
    const alerts = new Topic(this, 'Alerts', { topicName: `trail-alerts${sfx}` });
    if (props.alertEmail) alerts.addSubscription(new EmailSubscription(props.alertEmail));
    const notify = new SnsAction(alerts);
    const mkAlarm = (_key: string, alarm: Alarm): void => {
      alarm.addAlarmAction(notify);
    };

    mkAlarm('dlq', new Alarm(this, 'DlqNotEmpty', {
      alarmName: `trail-dlq-not-empty${sfx}`,
      alarmDescription: 'A job failed 3 times and landed in the dead-letter queue',
      metric: this.dlq.metricApproximateNumberOfMessagesVisible({ period: Duration.minutes(5), statistic: 'Maximum' }),
      threshold: 0,
      evaluationPeriods: 1,
      comparisonOperator: ComparisonOperator.GREATER_THAN_THRESHOLD,
      treatMissingData: TreatMissingData.NOT_BREACHING,
    }));
    mkAlarm('api5xx', new Alarm(this, 'Api5xx', {
      alarmName: `trail-api-5xx${sfx}`,
      alarmDescription: 'More than 5 server errors from the HTTP API in 5 minutes',
      metric: this.httpApi.metricServerError({ period: Duration.minutes(5), statistic: 'Sum' }),
      threshold: 5,
      evaluationPeriods: 1,
      comparisonOperator: ComparisonOperator.GREATER_THAN_THRESHOLD,
      treatMissingData: TreatMissingData.NOT_BREACHING,
    }));
    mkAlarm('workerErrors', new Alarm(this, 'WorkerErrors', {
      alarmName: `trail-worker-errors${sfx}`,
      alarmDescription: 'More than 3 worker Lambda errors in 15 minutes',
      metric: workerFn.metricErrors({ period: Duration.minutes(15), statistic: 'Sum' }),
      threshold: 3,
      evaluationPeriods: 1,
      comparisonOperator: ComparisonOperator.GREATER_THAN_THRESHOLD,
      treatMissingData: TreatMissingData.NOT_BREACHING,
    }));

    // Handy in the CloudFormation console; the frontend uses amplify_outputs.json instead.
    new CfnOutput(stack, 'TrailApiUrl', { value: this.httpApi.apiEndpoint });
  }
}
