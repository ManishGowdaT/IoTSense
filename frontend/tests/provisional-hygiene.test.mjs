import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../src/features/live/provisionalHygiene.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { provisionalHygiene } = await import(`data:text/javascript;base64,${Buffer.from(javascript).toString('base64')}`);
const now = 1700000000000;
const reference = { deviceId: 'device-1', index: 57.3 };
const event = (value, quality = 'uncalibrated') => ({
  device_id: 'device-1',
  source_mode: 'live_hardware', observed_at: new Date(now - 1000).toISOString(),
  received_at: new Date(now - 500).toISOString(),
  readings: [{ sensor_key: 'mq135', metric: 'relative_index', value, unit: '1', quality }],
});

test('live response changes provisional score and classification', () => {
  assert.deepEqual(provisionalHygiene(event(50), reference, now), { score: 100, classification: 'Clean' });
  assert.deepEqual(provisionalHygiene(event(57.3), reference, now), { score: 100, classification: 'Clean' });
  assert.deepEqual(provisionalHygiene(event(63.3), reference, now), { score: 86, classification: 'Clean' });
  assert.deepEqual(provisionalHygiene(event(78.65), reference, now), { score: 50, classification: 'Moderate' });
  assert.deepEqual(provisionalHygiene(event(100), reference, now), { score: 0, classification: 'Dirty' });
});

test('unavailable, invalid, stale and simulated samples produce no estimate', () => {
  for (const sample of [null, event(null), event(101), event(30, 'invalid'),
    { ...event(30), source_mode: 'simulation' },
    { ...event(30), observed_at: new Date(now - 31000).toISOString() }]) {
    assert.equal(provisionalHygiene(sample, reference, now), null);
  }
});

test('a room reference cannot be used for another device or an invalid anchor', () => {
  assert.equal(provisionalHygiene({ ...event(57), device_id: 'other' }, reference, now), null);
  assert.equal(provisionalHygiene(event(57), { ...reference, index: 100 }, now), null);
});
