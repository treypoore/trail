import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { AssetHashType, DockerImage } from 'aws-cdk-lib';
import { Code } from 'aws-cdk-lib/aws-lambda';

const here = path.dirname(fileURLToPath(import.meta.url));
export const repoRoot = path.resolve(here, '../..');

/** Files whose content decides whether the Lambda package changed. */
const HASH_INPUTS = ['backend/src', 'backend/alembic', 'backend/alembic.ini', 'backend/requirements.lock', 'scripts/build_lambda_bundle.sh'];
const SKIP = new Set(['__pycache__', '.pytest_cache', '.ruff_cache', '.venv', 'node_modules']);

function hashInto(h: ReturnType<typeof createHash>, rel: string): void {
  const abs = path.join(repoRoot, rel);
  if (!existsSync(abs)) return;
  if (statSync(abs).isDirectory()) {
    for (const name of readdirSync(abs).sort()) {
      if (!SKIP.has(name) && !name.endsWith('.pyc')) hashInto(h, path.join(rel, name));
    }
  } else {
    h.update(rel).update('\0').update(readFileSync(abs)).update('\0');
  }
}

/** Stable content hash, so the asset (and the migrate Trigger) only change when the code does. */
export function bundleHash(): string {
  const h = createHash('sha256');
  for (const rel of HASH_INPUTS) hashInto(h, rel);
  return h.digest('hex');
}

/**
 * One Python package for all three Lambdas (API, worker, migrate), built WITHOUT Docker.
 *
 * Amplify's Git builds have no Docker daemon, so CDK's usual container bundling cannot run.
 * `local.tryBundle` runs scripts/build_lambda_bundle.sh on the build host instead (uv installs
 * manylinux x86_64 wheels with `--target`). `make lambda-bundle` runs the same script. If the
 * script fails we throw: returning false would fall through to the dummy Docker image and hide
 * the real error.
 */
export function trailPythonCode(): Code {
  return Code.fromAsset(path.join(repoRoot, 'backend'), {
    assetHashType: AssetHashType.CUSTOM,
    assetHash: bundleHash(),
    bundling: {
      image: DockerImage.fromRegistry('dummy'), // never used; local bundling must succeed
      local: {
        tryBundle(outputDir: string): boolean {
          execFileSync('bash', [path.join(repoRoot, 'scripts/build_lambda_bundle.sh'), outputDir], {
            cwd: repoRoot,
            stdio: 'inherit',
          });
          return true;
        },
      },
    },
  });
}
