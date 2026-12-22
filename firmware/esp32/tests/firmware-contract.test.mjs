import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const firmware = await readFile(new URL('../IoTSenseLive.ino', import.meta.url), 'utf8');

test('hybrid firmware disables BME acquisition and I2C retries by default', () => {
  assert.match(firmware, /BME680_ENABLED\s*=\s*false/);
  assert.match(firmware, /if \(Config::BME680_ENABLED\) \{\s*Wire\.begin/);
  assert.match(firmware, /if \(Config::BME680_ENABLED && !bmeDetected && bmeRetryScheduled/);
  assert.match(firmware, /bmeHeaterEnabled = Config::BME680_ENABLED/);
  assert.ok(firmware.includes('bme680_enabled'));
});

test('both gas branches close the sensor tree and outer JSON record', () => {
  const endings = [...firmware.matchAll(/Serial\.printf\("(\\"gas_resistance\\".*?\})",/g)];
  assert.equal(endings.length, 2);
  const close = firmware.match(/Serial\.println\("(\}+)".*Close BME680/)?.[1];
  for (const [, format] of endings) {
    const field = format.replaceAll('\\"', '"').replace('%lu', '1').replace('%s', 'missing');
    JSON.parse('{"sensors":{"bme680":{' + field + close);
  }
});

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
  assert.match(firmware, /pendingBme\.gasValid\s*=\s*pendingBme\.environmentValid && pendingBme\.heaterStable && gasStatusValid/);
  assert.match(firmware, /pendingBme\.gasResistanceOhm > 0/);
});

test('MQ raw counts are retained and BME conversion is asynchronously serviced', () => {
  const sampleBody = firmware.match(/void beginSample\(\) \{([\s\S]*?)\n\}/)?.[1];
  assert.ok(sampleBody);
  assert.ok(sampleBody.indexOf('readMqSensor(Config::MQ135_PIN)') < sampleBody.indexOf('bme.beginReading()'));
  assert.ok(sampleBody.indexOf('readMqSensor(Config::MQ3_PIN)') < sampleBody.indexOf('bme.beginReading()'));
  assert.ok(firmware.includes('mq135_raw') && firmware.includes('mq3_raw'));
  assert.ok(firmware.includes('mq135.raw, mqQuality(mq135), mq3.raw, mqQuality(mq3)'));
  assert.ok(firmware.includes('bme.endReading()'));
  assert.ok(firmware.includes('millis() - bmeConversionDeadline'));
});

test('retry schedule is finite and telemetry includes boot identity and quality flags', () => {
  assert.match(firmware, /BME_MAX_INIT_ATTEMPTS\s*=\s*3/);
  assert.match(firmware, /BME_RETRY_INTERVAL_MS\s*=\s*10000/);
  assert.match(firmware, /if \(bmeInitAttempts >= Config::BME_MAX_INIT_ATTEMPTS\) bmeInitAttempts = 0/);
  assert.ok(firmware.includes('boot_id'));
  assert.ok(firmware.includes('bme680_gas_valid'));
  assert.ok(firmware.includes('bme680_heater_stable'));
  assert.ok(firmware.includes('bme680_field_status'));
});

test('gas status uses field gas byte and missing BME samples preserve retry scheduling',()=>{
  assert.match(firmware,/BME680_FIELD0_REGISTER\s*=\s*0x2B/);
 const offline=firmware.match(/if \(!bmeDetected\) \{([\s\S]*?)\n  \}/)[1];
 assert.ok(offline.includes('environmentQuality = pendingBme.gasQuality = "missing"'));
 assert.ok(firmware.includes('bmeRetryScheduled = true'));
});
test('environment quality and calibrated ADC averages are separate from exact raw samples',()=>{
 assert.ok(firmware.includes('if (env.environmentValid)'));
 assert.ok(firmware.includes('if (env.gasValid) Serial.printf'));
  assert.ok(firmware.includes('analogReadMilliVolts(pin)'));
  assert.ok(firmware.includes('reading.raw = analogRead(pin)'));
  assert.ok(firmware.includes('reading.averageRaw ='));
  assert.ok(firmware.includes('verifyBmeConfiguration()'));
 assert.match(firmware, /SAMPLE_INTERVAL_MS\s*=\s*10000/);
});

test('telemetry exposes identities, version, unsynchronized clock, unit-tagged values and channel quality', () => {
 for (const marker of ['firmware_version', 'clock_status', 'sensor_ids', 'Pa', 'ohm', 'quality'])
    assert.ok(firmware.includes(marker), `Missing telemetry field ${marker}`);
  assert.ok(firmware.includes('pressure_pa'));
  assert.ok(firmware.includes('gas_resistance_ohm'));
 assert.ok(firmware.includes('uncalibrated'));
  assert.ok(firmware.includes('bme680_simulated'));
});

test('direct transport requires HTTPS with verified CA trust and a configured device key', () => {
  assert.match(firmware, /strncmp\(IOTSENSE_API_ORIGIN, "https:\/\/", 8\)/);
  assert.ok(firmware.includes('client.setCACert(IOTSENSE_TLS_ROOT_CA)'));
  assert.ok(firmware.includes('HTTPC_DISABLE_FOLLOW_REDIRECTS'));
  assert.ok(!firmware.includes('setInsecure('));
  assert.ok(firmware.includes('X-Device-Key'));
  assert.ok(firmware.includes('/api/v1/telemetry'));
  assert.ok(firmware.includes('strstr(IOTSENSE_API_ORIGIN, "example.com") == nullptr'));
  assert.ok(firmware.includes('strstr(IOTSENSE_TLS_ROOT_CA, "REPLACE_WITH_") == nullptr'));
  assert.ok(firmware.includes('configTime(0, 0, "pool.ntp.org", "time.google.com")'));
  assert.ok(firmware.includes('[NETWORK] UTC clock synchronized.'));
  assert.ok(firmware.includes('[NETWORK] Authenticated API sequence baseline initialized.'));
});

test('direct transport keeps an ordered bounded persistent outbox across reboot and outages', () => {
  assert.match(firmware, /OUTBOX_SLOTS\s*=\s*8/);
  assert.ok(firmware.includes('Preferences networkPrefs'));
  assert.ok(firmware.includes('networkPrefs.putString(key, record)'));
  assert.ok(firmware.includes('networkPrefs.putULong("netseq", sequence + 1)'));
  assert.ok(firmware.includes('oldestQueuedRecord'));
  assert.ok(firmware.includes('acknowledgeQueuedRecord(slot, record)'));
  assert.ok(firmware.includes('Telemetry sequence %lu retained after HTTP %d'));
  assert.ok(firmware.includes('time(nullptr) >= 1704067200 && networkSequenceInitialized()'));
});

test('direct HTTPS payload uses real raw ADC and BME values with explicit invalid states', () => {
  for (const marker of [
    'appendObservation(payload, first, "mq135", "analog_raw", String(mq135.raw)',
    'appendObservation(payload, first, "mq3", "analog_raw", String(mq3.raw)',
    'mqApiQuality(mq135)', 'mqApiQuality(mq3)',
    '"temperature_c"', '"relative_humidity_pct"', '"pressure_pa"', '"gas_resistance_ohm"',
    'bmeRead.environmentQuality', 'bmeRead.gasQuality',
  ]) assert.ok(firmware.includes(marker), `Missing HTTPS telemetry mapping ${marker}`);
  assert.ok(firmware.includes('xTaskCreatePinnedToCore(networkTask'));
});
