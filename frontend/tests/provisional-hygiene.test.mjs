import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../src/features/live/provisionalHygiene.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { provisionalHygiene, collectReference, stableReference } = await import(`data:text/javascript;base64,${Buffer.from(javascript).toString('base64')}`);
const now = 1700000000000;
const reference = { deviceId: 'device-1', index: 57.3 };
const event = (value, quality = 'uncalibrated') => ({
  device_id: 'device-1',
  source_mode: 'live_hardware', observed_at: new Date(now - 1000).toISOString(),
  received_at: new Date(now - 500).toISOString(),
  readings: [{ sensor_key: 'mq135', metric: 'relative_index', value, unit: '1', quality }],
});

test('live response changes provisional score and classification', () => {
  assert.deepEqual(provisionalHygiene(event(50), reference, now), { score: 87, classification: 'Near reference' });
  assert.deepEqual(provisionalHygiene(event(57.3), reference, now), { score: 100, classification: 'Near reference' });
  assert.deepEqual(provisionalHygiene(event(63.3), reference, now), { score: 86, classification: 'Near reference' });
  assert.deepEqual(provisionalHygiene(event(78.65), reference, now), { score: 50, classification: 'Changed' });
  assert.deepEqual(provisionalHygiene(event(100), reference, now), { score: 0, classification: 'Large change' });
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

test('washroom signal drops reduce reference similarity without claiming odor detection', () => {
  const match = value => provisionalHygiene(event(value), reference, now);
  assert.deepEqual(match(39.05), {score: 68, classification: 'Changed'});
  assert.equal(match(45.71).score, 80);
  assert.equal(match(0).score, 0);
  assert.equal(provisionalHygiene(event(0), {...reference,index:0}, now).score,100);
  assert.equal(match(57.3).score, 100);
});

test('room comparison uses a stable median only after 12 distinct consecutive hardware readings', () => {
  const sample = (i,value) => ({...event(value), observed_at:new Date(now+i*10000).toISOString(),received_at:new Date(now+i*10000).toISOString()});
  let points=[];
  for(let i=0;i<12;i++){
    assert.equal(stableReference(points),null);
    const frame=sample(i,i%2?42.9:42.5);
    points=collectReference(points,frame,reference,now+i*10000);
    points=collectReference(points,frame,reference,now+i*10000);
  }
  assert.equal(stableReference(points),42.7);
  assert.equal(stableReference(collectReference(points,sample(12,48),reference,now+120000)),null);
  assert.equal(collectReference(points,sample(14,43),reference,now+140000).length,1);
  assert.deepEqual(collectReference(points,{...sample(12,43),source_mode:'simulation'},reference,now+120000),[]);
  assert.deepEqual(collectReference(points,sample(12,43),reference,now+160000),[]);
});

test('raw/index inconsistency or invalid ADC cannot generate a comparison', () => {
  const sample=event(42.91);
  const adc={sensor_key:'mq135',metric:'analog_raw',value:1757,unit:'count',quality:'uncalibrated'};
  sample.readings.push(adc);
  assert.ok(provisionalHygiene(sample,reference,now));
  adc.value=1800;
  assert.equal(provisionalHygiene(sample,reference,now),null);
  adc.value=1757; adc.quality='invalid';
  assert.equal(provisionalHygiene(sample,reference,now),null);
});

test('a single spike is filtered, sustained changes pass and device restarts reset the window', () => {
  let window=[];
  function observe(i,value,boot='a',sequence=i){
    const at=now+i*10000;
    const t=new Date(at).toISOString();
    const sample={...event(value),observed_at:t,received_at:t};
    sample.readings[0].metadata={boot_id:boot,device_sequence:sequence};
    window=collectReference(window,sample,reference,at);
    return provisionalHygiene(sample,reference,at,window);
  }
  observe(0,57.3);observe(1,57.3);
  assert.equal(observe(2,80).score,100);
  assert.equal(observe(3,80).score,47);
  observe(4,50,'b');
  assert.equal(window.length,1);
  observe(5,51,'b',7);
  assert.equal(window.length,1);
});

test('reference tolerates old outliers but rejects drifting and unsettled signals',()=>{
  const points=values=>values.map((value,at)=>({value,at}));
  assert.equal(stableReference(points([43,43,48,43,43,43,43,43,43,43,43,43])),43);
  assert.equal(stableReference(points([...Array(6).fill(42),...Array(6).fill(43.5)])),null);
  assert.equal(stableReference(points([...Array(11).fill(43),48])),null);
});
