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

test('hybrid context, cause, recovery, source, and export labels preserve provenance', async () => {
  const workspace = await read('../src/features/live/PersistedWorkspace.tsx');
  assert.match(workspace, /External facility context/);
  assert.match(workspace, /Modeled outdoor provider data/);
  assert.match(workspace, /separate from indoor sensor measurements and hygiene scoring/);
  assert.match(workspace, /Cause indicators and evidence quality/);
  assert.match(workspace, /sensor_response_trend/);
  assert.match(workspace, /modeled outdoor context is separate and not included in these exports/);
  assert.match(workspace, /item\.source_mode\.replaceAll/);
  assert.match(workspace, /Physical hardware/);
});

test('dashboard prioritizes the selected washroom score and keeps outdoor context identified', async () => {
  const workspace = await read('../src/features/live/PersistedWorkspace.tsx');
  const primaryStart = workspace.indexOf('api-dashboard-title');
  const primaryScore = workspace.indexOf('api-dashboard-score');
  const primaryReadings = workspace.indexOf('api-primary-metrics');
  const secondaryOverview = workspace.indexOf('api-dashboard-secondary');
  assert.ok(primaryStart >= 0 && primaryStart < primaryScore && primaryScore < primaryReadings);
  assert.ok(primaryReadings < secondaryOverview, 'facility counts follow primary room metrics');
  assert.match(workspace, /Relative response index/);
  assert.match(workspace, /Raw ADC/);
  assert.match(workspace, /Outdoor API/);
  assert.match(workspace, /external_context\.filter/);
  assert.match(workspace, /targetRoom\.hygiene_score\?\.value != null && targetRoom\.hygiene_score\.explanation/);
  assert.doesNotMatch(workspace, /Outdoor API[^\n]{0,80}BME680/);
});

test('sensor details show optional calibrated millivolts separately from original raw ADC', async () => {
  const workspace = await read('../src/features/live/PersistedWorkspace.tsx');
  assert.match(workspace, /metadataNumber\(raw, 'adc_mv'\)/);
  assert.match(workspace, /metadataNumber\(raw, 'average_raw'\)/);
  assert.match(workspace, /metadataNumber\(raw, 'average_mv'\)/);
  assert.match(workspace, /Raw sample remains/);
  assert.match(workspace, /Outdoor air-quality context/);
  assert.match(workspace, /do not represent indoor washroom air or BME680 gas resistance/);
});

test('authenticated workspace navigation uses browser routes and distinct page views', async () => {
  const workspace = await read('../src/features/live/PersistedWorkspace.tsx');
  for (const path of ['/app/dashboard', '/app/washrooms', '/app/sensors/mq135-sample', '/app/reading-history', '/app/analytics', '/app/alerts', '/app/devices', '/app/settings']) {
    assert.ok(workspace.includes(`path: '${path}'`), `missing live workspace route ${path}`);
  }
  assert.match(workspace, /useLocation\(\)/);
  assert.match(workspace, /useNavigate\(\)/);
  assert.match(workspace, /aria-current=\{page\.id === item\.id \? 'page' : undefined\}/);
  assert.match(workspace, /page\.id === 'history' && <>/);
  assert.match(workspace, /page\.id === 'analytics' && <>/);
  assert.match(workspace, /page\.id === 'operations' && <>/);
  assert.doesNotMatch(workspace, /scrollIntoView/);
});

test('washroom and sensor detail views are room-scoped and use persisted previous readings', async () => {
  const workspace = await read('../src/features/live/PersistedWorkspace.tsx');
  assert.match(workspace, /location\.pathname\.startsWith\('\/app\/washrooms\/'\)/);
  assert.match(workspace, /navigate\(`\/app\/washrooms\/\$\{room\.id\}`\)/);
  assert.match(workspace, /routeWashroomId \|\| selectedRoom/);
  assert.match(workspace, /page\.id === 'washroom-detail' \|\| page\.id === 'sensors'/);
  assert.match(workspace, /historyRows\.slice\(0, 10\)/);
  assert.match(workspace, /source_mode\.replaceAll/);
  assert.match(workspace, /quality\.replaceAll/);
  assert.match(workspace, /Raw sample remains/);
});

test('history UI plots persisted MQ relative indices and preserves unavailable gaps', async () => {
  const workspace = await read('../src/features/live/PersistedWorkspace.tsx');
  const styles = await read('../src/styles.css');
  assert.match(workspace, /row\.metric === 'relative_index'/);
  assert.match(workspace, /at - previousAt > 120_000/);
  assert.match(workspace, /Missing or invalid intervals are not connected/);
  assert.match(workspace, /History time range/);
  assert.match(workspace, /History source/);
  assert.match(workspace, /historyLoaded && historyMore/);
  assert.match(workspace, /approved hygiene-score history series is not present/);
  assert.match(workspace, /Observed \(\{localTimezone\}\)/);
  assert.match(styles, /\.api-history-trend/);
  assert.doesNotMatch(workspace, /hygieneScoreTrend\s*=|mockScoreHistory/);
});
