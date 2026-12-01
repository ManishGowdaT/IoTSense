import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('live authenticated APIs are the default and sample workspace is opt-in', async () => {
  const [runtimeConfig, viteConfig, app, exampleEnv] = await Promise.all([
    read('../src/shared/config/env.ts'),
    read('../vite.config.ts'),
    read('../src/App.tsx'),
    read('../.env.example'),
  ]);
  assert.match(runtimeConfig, /VITE_DATA_MODE,\s*'live'/);
  assert.match(viteConfig, /VITE_DATA_MODE\s*\|\|\s*'live'/);
  assert.match(exampleEnv, /VITE_DATA_MODE=live/);
  assert.match(app, /if\s*\(appConfig\.dataMode\s*===\s*'live'\)\s*return\s*<PersistedWorkspace\s*\/>/);
});

test('authenticated workspace uses organization-scoped backend endpoints and no sample records', async () => {
  const [workspace, api] = await Promise.all([
    read('../src/features/live/PersistedWorkspace.tsx'),
    read('../src/shared/api/http.ts'),
  ]);
  for (const route of ['/washrooms/live', '/dashboard', '/alerts?', '/cleaning/tasks?', '/analytics?']) {
    assert.ok(workspace.includes(route), `missing persisted API path ${route}`);
  }
  assert.match(api, /credentials:\s*'include'/);
  assert.match(workspace, /if\s*\(problem\s+instanceof\s+ApiError\s+&&\s+problem\.status\s+===\s+401\)/);
  assert.match(workspace, /problem\.status\s*===\s*401\)\s*\{[\s\S]{0,400}setRooms\(\[\]\)/);
  assert.match(workspace, /Device data is stale/);
  assert.match(workspace, /role\s*!==\s*'viewer'/);
});
