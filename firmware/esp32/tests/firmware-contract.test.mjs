import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const firmware = await readFile(new URL('../IoTSenseLive.ino', import.meta.url), 'utf8');

test('hardware pinout and BME680 address remain fixed to the project wiring', () => {
  assert.match(firmware, /BME680_ADDRESS\s*=\s*0x76/);
  assert.match(firmware, /I2C_SDA_PIN\s*=\s*21/);
  assert.match(firmware, /I2C_SCL_PIN\s*=\s*22/);
  assert.match(firmware, /MQ135_PIN\s*=\s*34/);
  assert.match(firmware, /MQ3_PIN\s*=\s*35/);
});

test('BME configuration reports success only after all requested settings are accepted', () => {
  for (const setting of [
    'setTemperatureOversampling(BME680_OS_8X)',
    'setHumidityOversampling(BME680_OS_2X)',
    'setPressureOversampling(BME680_OS_4X)',
    'setIIRFilterSize(BME680_FILTER_SIZE_3)',
    'setGasHeater(300, 100)',
  ]) assert.ok(firmware.includes(setting), `Missing ${setting}`);
  assert.match(firmware, /return temperatureConfigured && humidityConfigured && pressureConfigured\s*&& filterConfigured && heaterConfigured/);
});

test('gas resistance requires both BME status bits and a nonzero resistance', () => {
  assert.match(firmware, /BME680_GAS_VALID_MASK\s*=\s*0x20/);
  assert.match(firmware, /BME680_HEATER_STABLE_MASK\s*=\s*0x10/);
  assert.match(firmware, /gasValid\s*=\s*environmentValid && heaterStable && gasMeasurementValid\s*&& bme\.gas_resistance > 0/);
});

test('MQ channels are sampled before BME work and are included unchanged in telemetry', () => {
  const sampleBody = firmware.match(/void printSample\(\) \{([\s\S]*?)\n\}/)?.[1];
  assert.ok(sampleBody);
  assert.ok(sampleBody.indexOf('readMqSensor(Config::MQ135_PIN)') < sampleBody.indexOf('printBmeReading('));
  assert.ok(sampleBody.indexOf('readMqSensor(Config::MQ3_PIN)') < sampleBody.indexOf('printBmeReading('));
  assert.ok(firmware.includes('mq135_raw') && firmware.includes('mq3_raw'));
  assert.ok(firmware.includes('mq135.raw, mq3.raw'));
});

test('retry schedule is finite and telemetry includes boot identity and quality flags', () => {
  assert.match(firmware, /BME_MAX_INIT_ATTEMPTS\s*=\s*3/);
  assert.match(firmware, /BME_RETRY_INTERVAL_MS\s*=\s*10000/);
  assert.match(firmware, /bmeInitAttempts < Config::BME_MAX_INIT_ATTEMPTS/);
  assert.ok(firmware.includes('boot_id'));
  assert.ok(firmware.includes('bme680_gas_valid'));
  assert.ok(firmware.includes('bme680_heater_stable'));
  assert.ok(firmware.includes('bme680_field_status'));
});

test('gas status uses field gas byte and offline samples preserve retry scheduling',()=>{
  assert.match(firmware,/BME680_FIELD0_REGISTER\s*=\s*0x2B/);
  const offline=firmware.match(/if \(!bmeDetected\) \{([\s\S]*?)\n  \}/)[1];
  assert.ok(!offline.includes('nextBmeRetryAt =')); assert.ok(!offline.includes('bmeInitAttempts ='));
});
test('environment quality and calibrated ADC averages are separate from exact raw samples',()=>{
  assert.ok(firmware.includes('if (bmeEnvironmentValid)'));
  assert.ok(firmware.includes('if (gasValid) Serial.printf'));
  assert.ok(firmware.includes('analogReadMilliVolts(pin)'));
  assert.ok(firmware.includes('reading.raw = analogRead(pin)'));
  assert.ok(firmware.includes('reading.averageRaw ='));
  assert.ok(firmware.includes('verifyBmeConfiguration()'));
  assert.ok(firmware.includes('measurementIndex != lastBmeMeasurementIndex'));
});
