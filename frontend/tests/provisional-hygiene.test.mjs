import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../src/features/live/provisionalHygiene.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { provisionalHygiene } = await import(`data:text/javascript;base64,${Buffer.from(javascript).toString('base64')}`);
const now = 1700000000000;
const event = (value, quality = 'uncalibrated') => ({
  source_mode: 'live_hardware', observed_at: new Date(now - 1000).toISOString(),
  received_at: new Date(now - 500).toISOString(),
  readings: [{ sensor_key: 'mq135', metric: 'relative_index', value, unit: '1', quality }],
});

test('live response changes provisional score and classification', () => {
  assert.deepEqual(provisionalHygiene(event(20), now), { score: 80, classification: 'Clean' });
  assert.deepEqual(provisionalHygiene(event(50), now), { score: 50, classification: 'Moderate' });
  assert.deepEqual(provisionalHygiene(event(51), now), { score: 49, classification: 'Dirty' });
});

test('unavailable, invalid, stale and simulated samples produce no estimate', () => {
  for (const sample of [null, event(null), event(101), event(30, 'invalid'),
    { ...event(30), source_mode: 'simulation' },
    { ...event(30), observed_at: new Date(now - 31000).toISOString() }]) {
    assert.equal(provisionalHygiene(sample, now), null);
  }
});
