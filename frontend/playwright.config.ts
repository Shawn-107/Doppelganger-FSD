import { defineConfig } from '@playwright/test';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

// Runs the production setup: the backend serves the API and the built frontend. Run `npm run build` first.
export default defineConfig({
  testDir: './e2e',
  workers: 1,
  timeout: 60_000,
  reporter: [['list']],
  use: { baseURL: 'http://127.0.0.1:8123', viewport: { width: 1600, height: 1000 }, trace: 'retain-on-failure' },
  webServer: {
    command: 'python -m uvicorn app.main:app --port 8123',
    cwd: '../backend',
    url: 'http://127.0.0.1:8123/api/health',
    env: { DOPPEL_DB: join(tmpdir(), `doppel-e2e-${Date.now()}`, 'e2e.db') },
    timeout: 60_000,
  },
});
