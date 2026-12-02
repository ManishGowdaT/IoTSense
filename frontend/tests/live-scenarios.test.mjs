import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../src/features/live/scenario.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const scenario = await import(`data:text/javascript;base64,${Buffer.from(javascript).toString('base64')}`);

const rooms = [
  { name: 'North Wing · Washroom 1', score: 92, status: 'Clean', task: 'No active task' },
  { name: 'North Wing · Level 2', score: 68, status: 'Moderate', task: 'Routine clean' },
  { name: 'South Wing · Ground', score: 82, status: 'Clean', task: 'No active task' },
  { name: 'West Lobby', score: 0, status: 'Offline', task: 'Device offline' },
];

test('scenario fixture replay is deterministic and never mutates sample source records', () => {
  for (const name of scenario.DASHBOARD_SCENARIOS) {
    assert.deepEqual(scenario.applyDashboardScenario(rooms, name), scenario.applyDashboardScenario(rooms, name));
  }
  assert.equal(rooms[0].status, 'Clean');
});

test('dirty, cleaning, recovery, sensor failure and offline scenarios target explicit rooms', () => {
  const find = (name, scenarioName) => scenario.applyDashboardScenario(rooms, scenarioName).find((room) => room.name === name);
  assert.equal(find('South Wing · Ground', 'Dirty').status, 'Dirty');
  assert.equal(find('North Wing · Level 2', 'Cleaning').status, 'Cleaning');
  assert.equal(find('South Wing · Ground', 'Recovery').task, 'Response observed');
  assert.equal(find('North Wing · Level 2', 'Sensor Failure').status, 'Unknown');
  assert.equal(find('West Lobby', 'Device Offline').status, 'Offline');
});

test('simulation mode cannot open a physical USB serial connection', () => {
  assert.equal(scenario.canConnectPhysicalHardware('simulation'), false);
  assert.equal(scenario.canConnectPhysicalHardware('sample'), true);
  assert.equal(scenario.canConnectPhysicalHardware('live'), true);
});
