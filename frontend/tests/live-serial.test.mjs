import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import ts from 'typescript';

const source = await readFile(new URL('../src/features/live/serial.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const live = await import(`data:text/javascript;base64,${Buffer.from(javascript).toString('base64')}`);

const record = (overrides = {}) => ({
  type: 'telemetry', schema_version: 1, sequence: 8, uptime_ms: 16000, device_id: 'ESP32-1',
  mq3_raw: 765, mq135_raw: 527, mq3_pin_voltage_v: 0.62, mq135_pin_voltage_v: 0.42,
  mq3_relative_index: 18.68, mq135_relative_index: 12.87, combined_gas_index: 15.78, gas_status: 'GOOD',
  ...overrides,
});

test('preserves exact MQ ADC values when BME680 is flagged simulated', () => {
  const parsed = live.parseTelemetry(record({ bme680_simulated: true, bme680_valid: false }));
  assert.equal(parsed.mq3_raw, 765);
  assert.equal(parsed.mq135_raw, 527);
  assert.equal(parsed.bme680_simulated, true);
  assert.equal(parsed.bme680_valid, false);
  assert.equal(parsed.temperature_c, null);
});

test('accepts firmware records with no BME fields or BME quality flag', () => {
  const parsed = live.parseTelemetry(record());
  assert.ok(parsed);
  assert.equal(parsed.mq3_raw, 765);
  assert.equal(parsed.mq135_raw, 527);
  assert.equal(parsed.bme680_valid, false);
});

test('rejects invalid MQ values rather than normalizing or clamping them', () => {
  assert.equal(live.parseTelemetry(record({ mq3_raw: 4096 })), null);
  assert.equal(live.parseTelemetry(record({ mq135_raw: 12.5 })), null);
});

test('source state distinguishes missing, stale, simulated, measured and invalid readings', () => {
  assert.equal(live.sensorSource(null, 'mq3', 20000), 'missing');
  const sample = { ...live.parseTelemetry(record({ bme680_simulated: true })), received_at: 15000 };
  assert.equal(live.sensorSource(sample, 'mq3', 20000), 'measured');
  assert.equal(live.sensorSource(sample, 'bme680', 20000), 'simulated');
  assert.equal(live.sensorSource(sample, 'mq135', 50000), 'stale');
  assert.equal(live.sensorSource({ ...sample, mq3_raw: -1 }, 'mq3', 20000), 'invalid');
});

test('text parser drops incomplete cycles and does not combine them with later values', () => {
  const parser = live.createMonitorParser();
  parser.push('MQ-3 (Alcohol)');
  parser.push('Raw ADC: 765');
  assert.equal(parser.push('--------------------------------'), null);
  parser.push('MQ-135 (Air Q)');
  parser.push('Raw ADC: 527');
  assert.equal(parser.push('--------------------------------'), null);
  parser.push('MQ-3 (Alcohol)');
  parser.push('Raw ADC: 765');
  parser.push('MQ-135 (Air Q)');
  parser.push('Raw ADC: 527');
  const complete = parser.push('--------------------------------');
  assert.equal(complete.mq3_raw, 765);
  assert.equal(complete.mq135_raw, 527);
});

test('record de-duplication permits a new boot and rejects repeated sequence values', () => {
  const previous = { device: 'ESP32-1', sequence: 8, uptime: 16000 };
  assert.equal(live.shouldAcceptRecord(previous, { device_id: 'ESP32-1', sequence: 8, uptime_ms: 16100 }), false);
  assert.equal(live.shouldAcceptRecord(previous, { device_id: 'ESP32-1', sequence: 0, uptime_ms: 30 }), true);
  assert.equal(live.shouldAcceptRecord(previous, { device_id: 'ESP32-2', sequence: 0, uptime_ms: 30 }), true);
  assert.equal(live.shouldAcceptRecord(null, { device_id: 'ESP32-1', sequence: 8, uptime_ms: 16000 }), true);
});

const encode = (text) => new TextEncoder().encode(text);
test('JSON reconstructs at every byte boundary including UTF-8 and CRLF', () => {
  const bytes = encode(JSON.stringify(record({ device_id: 'ESP32-µ', boot_id: 'bootA' })) + '\n');
  for (let split = 0; split <= bytes.length; split++) {
    const records = [];
    const parser = live.createSerialProcessor((r) => records.push(r));
    parser.push(bytes.slice(0, split)); parser.push(bytes.slice(split));
    assert.equal(records.length, 1, `split ${split}`);
    assert.equal(records[0].device_id, 'ESP32-µ');
    assert.equal(records[0].mq3_raw, 765);
  }
});
test('fragmented legacy text waits for cycle delimiter and preserves exact ADCs', () => {
  const records = []; const parser = live.createSerialProcessor((r) => records.push(r));
  const text = 'MQ-3 (Alcohol): Raw = 765 | Pin = 0.62 V | Sensor = 0.96 V\nMQ-135 (Air Q): Raw = 527 | Pin = 0.42 V | Sensor = 0.62 V\n';
  for (const byte of encode(text)) parser.push(Uint8Array.of(byte));
  assert.equal(records.length, 0);
  parser.push(encode('----------------\n'));
  assert.equal(records.length, 1); assert.equal(records[0].mq135_raw, 527);
});
test('canonical text header prevents duplicates even after arbitrary delay before JSON', async () => {
  const records = []; const parser = live.createSerialProcessor((r) => records.push(r));
  parser.push(encode('IoTSense sensor readings\nMQ-3: Raw ADC = 765\nMQ-135: Raw ADC = 527\n----------------\n'));
  await new Promise((resolve) => setTimeout(resolve, 600));
  assert.equal(records.length, 0);
  parser.push(encode(JSON.stringify(record({ boot_id: 'A' })) + '\n'));
  parser.push(encode(JSON.stringify(record({ boot_id: 'A', sequence: 9 })) + '\n'));
  assert.equal(records.length, 2); // Identical ADCs are legitimate consecutive records.
});
test('changed boot ID accepts higher uptime, rejects old boot replay and duplicate', () => {
  const records = []; const parser = live.createSerialProcessor((r) => records.push(r));
  for (const r of [record({boot_id:'A'}), record({boot_id:'A'}), record({boot_id:'B',sequence:0,uptime_ms:20000}), record({boot_id:'A',sequence:9})]) parser.push(encode(JSON.stringify(r)+'\n'));
  assert.deepEqual(records.map((r)=>r.boot_id), ['A','B']);
});
test('oversized and malformed frames are discarded through delimiter; next frame survives', () => {
  const records = []; const parser = live.createSerialProcessor((r) => records.push(r));
  parser.push(encode('x'.repeat(17000) + JSON.stringify(record()) + '\n{broken\nnull\n'));
  parser.push(encode(JSON.stringify(record())+'\n'));
  assert.equal(records.length, 1);
});
test('reset discards partial bytes and previous device cursor', () => {
  const records=[]; const parser=live.createSerialProcessor((r)=>records.push(r));
  parser.push(encode('{"type":')); parser.reset();
  parser.push(encode(JSON.stringify(record())+'\n')); assert.equal(records.length,1);
});
test('environment remains measured when gas is invalid and sample fallback is opt-in', () => {
  const parsed=live.parseTelemetry(record({bme680_environment_valid:true,bme680_valid:false,bme680_gas_valid:false,temperature_c:26,humidity_pct:60,pressure_hpa:1000,gas_resistance_kohm:null}));
  assert.equal(parsed.temperature_c,26); assert.equal(parsed.gas_resistance_kohm,null);
  const reading={...parsed,received_at:1000};
  assert.equal(live.sensorSource(reading,'environment',1001),'measured');
  assert.equal(live.withBmeSample(reading),reading);
  assert.equal(live.withBmeSample(reading,true).bme680_simulated,true);
  assert.equal(live.withBmeSample(reading,true).mq3_raw,765);
});
test('canonical malformed records cannot be repaired by legacy adapter', () => {
  assert.equal(live.parseSensorRecord(record({gas_status:undefined}),1,2),null);
});

test('calibrated and averaged fields do not alter raw ADCs and missing is distinct from invalid',()=>{
 const parsed=live.parseTelemetry(record({mq3_adc_mv:610,mq3_average_raw:764.5,mq3_average_mv:609.5}));
 assert.equal(parsed.mq3_raw,765); assert.equal(parsed.mq3_adc_mv,610); assert.equal(parsed.mq3_average_raw,764.5);
 assert.equal(live.sensorSource({...parsed,received_at:1000},'bme680',1001),'missing');
 const invalid=live.parseTelemetry(record({bme680_valid:false}));
 assert.equal(live.sensorSource({...invalid,received_at:1000},'bme680',1001),'invalid');
});

test('heater recovery metadata preserves environment while excluding gas',()=>{
 const parsed=live.parseTelemetry(record({bme680_valid:true,bme680_environment_valid:true,bme680_gas_valid:true,bme680_heater_stable:true,bme680_heater_enabled:false,bme680_heater_temperature_c:0,bme680_heater_duration_ms:0,bme680_recovery_reason:'heated_conversion_failed',temperature_c:28,humidity_pct:60,pressure_hpa:920,gas_resistance_kohm:80}));
 assert.equal(parsed.bme680_recovery_reason,'heated_conversion_failed');
 assert.equal(parsed.temperature_c,28); assert.equal(parsed.gas_resistance_kohm,null);
 assert.equal(parsed.bme680_valid,false);
});

test('parses structured physical BME680 values in Pa and ohms and preserves their quality metadata',()=>{
 const parsed=live.parseTelemetry(record({
  firmware_version:'1.1.0',clock_status:'unsynchronized',pressure_pa:101425,gas_resistance_ohm:55123,
  pressure_hpa:undefined,gas_resistance_kohm:undefined,bme680_valid:true,bme680_environment_valid:true,bme680_gas_valid:true,bme680_heater_stable:true,
  temperature_c:undefined,humidity_pct:undefined,
  sensors:{mq135:{id:'MQ-135',gpio:34,raw_adc:527,quality:'valid',calibration:'uncalibrated'},mq3:{id:'MQ-3',gpio:35,raw_adc:765,quality:'valid',calibration:'uncalibrated'},bme680:{id:'BME680',i2c_address:'0x76',temperature:{value:26.2,unit:'Cel',quality:'valid'},humidity:{value:55.4,unit:'%',quality:'valid'},pressure:{value:101425,unit:'Pa',quality:'valid'},gas_resistance:{value:55123,unit:'ohm',quality:'valid'}}},
 }));
 assert.equal(parsed.temperature_c,26.2); assert.equal(parsed.pressure_pa,101425); assert.equal(parsed.pressure_hpa,1014.25);
 assert.equal(parsed.gas_resistance_ohm,55123); assert.equal(parsed.gas_resistance_kohm,55.123);
 assert.equal(parsed.firmware_version,'1.1.0'); assert.equal(parsed.clock_status,'unsynchronized');
 assert.equal(parsed.mq135_raw,527); assert.equal(parsed.mq135_calibration_status,'uncalibrated');
 assert.equal(live.sensorSource({...parsed,received_at:1000},'pressure',1001),'measured');
 assert.equal(live.sensorSource({...parsed,pressure_quality:'missing',received_at:1000},'pressure',1001),'missing');
});

test('keeps valid BME environment fields when gas is warming up, and represents absent fields as missing',()=>{
 const warming=live.parseTelemetry(record({bme680_environment_valid:true,bme680_valid:false,bme680_gas_valid:false,temperature_c:25,humidity_pct:50,pressure_pa:100000,pressure_hpa:undefined,gas_resistance_ohm:null,gas_resistance_kohm:undefined,quality:{temperature:'valid',humidity:'valid',pressure:'valid',gas_resistance:'warming_up'}}));
 assert.equal(warming.temperature_c,25); assert.equal(warming.pressure_pa,100000); assert.equal(warming.gas_resistance_ohm,null);
 assert.equal(warming.gas_resistance_quality,'warming_up');
 const missing=live.parseTelemetry(record({bme680_environment_valid:false,bme680_valid:false,bme680_gas_valid:false,temperature_c:null,humidity_pct:null,pressure_pa:null,pressure_hpa:null,gas_resistance_ohm:null,gas_resistance_kohm:null,quality:{temperature:'missing',humidity:'missing',pressure:'missing',gas_resistance:'missing'}}));
 assert.equal(missing.temperature_quality,'missing'); assert.equal(missing.gas_resistance_quality,'missing');
});

test('invalid physical BME values are not promoted to valid measurements and simulation remains explicit',()=>{
 const invalid=live.parseTelemetry(record({bme680_environment_valid:true,bme680_valid:true,bme680_gas_valid:true,bme680_heater_stable:true,temperature_c:25,humidity_pct:50,pressure_pa:130000,pressure_hpa:undefined,gas_resistance_ohm:50000,gas_resistance_kohm:undefined,quality:{temperature:'valid',humidity:'valid',pressure:'valid',gas_resistance:'valid'}}));
 assert.equal(invalid.temperature_c,null); assert.equal(invalid.pressure_quality,'invalid'); assert.equal(invalid.bme680_valid,false);
 const simulated=live.parseTelemetry(record({bme680_simulated:true,bme680_valid:false,bme680_environment_valid:true,temperature_c:30,humidity_pct:60,pressure_hpa:1000}));
 assert.equal(simulated.temperature_c,null); assert.equal(simulated.bme680_simulated,true);
});

test('USB hardware delivery never applies the demo BME substitution helper',()=>{
 const connectionSource=source.slice(source.indexOf('export async function connectSerial'),source.indexOf('// No time-based flush'));
 assert.doesNotMatch(connectionSource,/withBmeSample/);
 assert.match(connectionSource,/onReading\(\{ \.\.\.parsed, received_at: Date\.now\(\) \}\)/);
});

test('rejects structured BME values whose units do not match their fields',()=>{
 const parsed=live.parseTelemetry(record({bme680_valid:true,bme680_environment_valid:true,bme680_gas_valid:true,bme680_heater_stable:true,
  sensors:{bme680:{temperature:{value:26,unit:'Cel',quality:'valid'},humidity:{value:55,unit:'%',quality:'valid'},pressure:{value:1014,unit:'hPa',quality:'valid'},gas_resistance:{value:55,unit:'kOhm',quality:'valid'}}}}));
 assert.equal(parsed.temperature_c,null); assert.equal(parsed.pressure_quality,'invalid'); assert.equal(parsed.bme680_valid,false);
});
