import { defineBackend } from '@aws-amplify/backend';
import { TrailBackend } from './trail/trail-backend.js';

/**
 * Trail backend. Everything lives in one custom CDK stack (see trail/trail-backend.ts); Amplify
 * Hosting serves the SPA. Configuration comes from Amplify console env vars at build time:
 *   ALERT_EMAIL, WEEKLY_REPORTS_ENABLED, CORS_ORIGINS, FETCH_BOT_URL, LLM_MODEL_SMART,
 *   LLM_MODEL_FAST, EMBEDDING_MODEL, LLM_DAILY_BUDGET_USD  (all optional; safe defaults below).
 * AWS_APP_ID and AWS_BRANCH are set by Amplify itself.
 */
const backend = defineBackend({});

const branch = process.env.AWS_BRANCH; // undefined in a sandbox
const nameSuffix = branch === 'main' ? '' : `-${(branch ?? 'sbx').replace(/[^a-zA-Z0-9]/g, '-').slice(0, 20)}`;

// The Amplify domain is derivable at build time, so no second deploy is needed to set CORS.
const amplifyOrigin = process.env.AWS_APP_ID && branch ? `https://${branch.replace(/[^a-zA-Z0-9]/g, '-')}.${process.env.AWS_APP_ID}.amplifyapp.com` : undefined;
const corsOrigins = process.env.CORS_ORIGINS || amplifyOrigin || 'http://localhost:5173';

const stack = backend.createStack('TrailBackend');
const trail = new TrailBackend(stack, 'Trail', {
  nameSuffix,
  corsOrigins,
  fetchBotUrl: process.env.FETCH_BOT_URL || (amplifyOrigin ? `${amplifyOrigin}/bot` : 'https://trail.invalid/bot'),
  alertEmail: process.env.ALERT_EMAIL || undefined,
  weeklyReportsEnabled: process.env.WEEKLY_REPORTS_ENABLED === 'true',
  llmModelSmart: process.env.LLM_MODEL_SMART || 'claude-sonnet-5-5',
  llmModelFast: process.env.LLM_MODEL_FAST || 'claude-haiku-5-5',
  embeddingModel: process.env.EMBEDDING_MODEL || 'text-embedding-3-small',
  llmDailyBudgetUsd: process.env.LLM_DAILY_BUDGET_USD || '5',
});

// Lands in amplify_outputs.json; the frontend reads custom.apiUrl (frontend/src/lib/config.ts).
backend.addOutput({
  custom: {
    apiUrl: trail.httpApi.apiEndpoint,
    region: stack.region,
  },
});
