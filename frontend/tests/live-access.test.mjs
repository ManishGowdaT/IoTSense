import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import ts from 'typescript';

const accessSource = await readFile(new URL('../src/app/access.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(accessSource, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const access = await import(`data:text/javascript;base64,${Buffer.from(javascript).toString('base64')}`);

test('management pages are hidden from maintenance staff and viewers', () => {
  for (const screen of ['provision', 'users', 'settings', 'audit', 'health']) {
    assert.equal(access.canAccessScreen(screen, 'Maintenance Staff'), false);
    assert.equal(access.canAccessScreen(screen, 'Viewer'), false);
    assert.equal(access.canAccessScreen(screen, 'Facility Admin'), true);
    assert.equal(access.canAccessScreen(screen, 'Super Admin'), true);
  }
});

test('workspace and operational screens remain available to assigned staff and read-only viewers', () => {
  for (const screen of ['dashboard', 'washrooms', 'washroom-detail', 'sensor', 'analytics', 'alerts', 'cleaning']) {
    assert.equal(access.canAccessScreen(screen, 'Maintenance Staff'), true);
    assert.equal(access.canAccessScreen(screen, 'Viewer'), true);
  }
});

test('unauthenticated entry points remain public', () => {
  for (const screen of ['landing', 'login', 'forgot']) {
    assert.equal(access.canAccessScreen(screen, 'Viewer'), true);
  }
});
