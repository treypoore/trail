// Credential-free synth of the Trail stack with a plain CDK App (no Amplify, no AWS calls).
// Run: npm run synth:offline   (builds the Python bundle locally, then prints a resource summary)
import { App, Stack } from 'aws-cdk-lib';
import { TrailBackend } from '../trail/trail-backend.js';

const app = new App({ outdir: '.build/cdk.out' });
const stack = new Stack(app, 'TrailOffline', { env: { account: '123456789012', region: 'us-east-2' } });
new TrailBackend(stack, 'Trail', {
  nameSuffix: '',
  corsOrigins: 'https://main.d1234.amplifyapp.com',
  fetchBotUrl: 'https://main.d1234.amplifyapp.com/bot',
  alertEmail: 'alerts@example.com',
  weeklyReportsEnabled: false,
  llmModelSmart: 'claude-sonnet-5-5',
  llmModelFast: 'claude-haiku-5-5',
  embeddingModel: 'text-embedding-3-small',
  llmDailyBudgetUsd: '5',
});
const assembly = app.synth();
const template = assembly.getStackByName('TrailOffline').template as { Resources: Record<string, { Type: string }> };
const counts: Record<string, number> = {};
for (const r of Object.values(template.Resources)) counts[r.Type] = (counts[r.Type] ?? 0) + 1;
console.log(JSON.stringify(counts, null, 2));
