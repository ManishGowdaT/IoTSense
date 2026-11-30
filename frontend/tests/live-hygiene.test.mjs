import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../src/features/live/hygiene.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const hygiene = await import(`data:text/javascript;base64,${Buffer.from(javascript).toString('base64')}`);
const reading = (overrides = {}) => ({
  sequence: 1, uptime_ms: 2000, device_id: 'ESP32-1', mq3_raw: 1500, mq135_raw: 500,
  mq3_pin_voltage_v: 1, mq3_sensor_voltage_v: 1.55, mq135_pin_voltage_v: 0.4, mq135_sensor_voltage_v: 0.62,
  mq3_relative_index: 36, mq135_relative_index: 12, combined_gas_index: 24, gas_status: 'GOOD',
  temperature_c: 30, humidity_pct: 68, pressure_hpa: 1014, gas_resistance_kohm: 55,
  bme680_valid: false, bme680_simulated: true, received_at: 10000, ...overrides,
});

test('simulated BME can support only a demo estimate, not cleaning verification or alert', () => {
  const result = hygiene.calculateHygiene(reading(), []);
  assert.equal(result.available, true);
  assert.equal(result.score !== null, true);
  assert.equal(result.cleaningDetected, false);
  assert.equal(result.cleaningBonus, 0);
  assert.equal(result.alert, false);
});

test('failed BME input leaves hygiene score unavailable', () => {
  const result = hygiene.calculateHygiene(reading({ bme680_simulated: false }), []);
  assert.equal(result.available, false);
  assert.equal(result.score, null);
  assert.equal(result.status, 'Unavailable');
});

test('valid but uncalibrated physical MQ/BME values cannot create a live score or alert',()=>{
 const physical=reading({bme680_simulated:false,bme680_valid:true,bme680_environment_valid:true,mq135_calibration_status:'uncalibrated',mq3_calibration_status:'uncalibrated',received_at:10000});
 const result=hygiene.calculateHygiene(physical,[],20000);
 assert.equal(result.available,false); assert.equal(result.score,null); assert.equal(result.alert,false);
});

test('new boot cannot create a cleaning trend even when uptime increases',()=>{
  const previous=reading({boot_id:'A',bme680_valid:true,bme680_simulated:false,sequence:0,uptime_ms:1000,received_at:8000,humidity_pct:60});
  const current=reading({boot_id:'B',bme680_valid:true,bme680_simulated:false,sequence:1,uptime_ms:2000,humidity_pct:61});
  assert.equal(hygiene.calculateHygiene(current,[previous]).cleaningDetected,false);
});
test('invalid gap breaks trends and stale current evidence cannot alert',()=>{
  const previous=reading({bme680_valid:true,bme680_simulated:false,sequence:0,received_at:6000,humidity_pct:60});
  const invalid=reading({sequence:1,received_at:8000,bme680_valid:false,bme680_simulated:false});
  const current=reading({bme680_valid:true,bme680_simulated:false,sequence:2,humidity_pct:61,mq135_raw:1800,gas_resistance_kohm:10});
  assert.equal(hygiene.calculateHygiene(current,[previous,invalid]).cleaningDetected,false);
  const stale=hygiene.calculateHygiene(current,[],40000);
  assert.equal(stale.available,false); assert.equal(stale.alert,false);
});
