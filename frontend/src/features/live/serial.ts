export type LiveReading = {
  clock_status?: 'synchronized' | 'unsynchronized' | 'unknown';
  firmware_version?: string;
  mq3_quality?: ChannelQuality;
  mq135_quality?: ChannelQuality;
  mq3_calibration_status?: string;
  mq135_calibration_status?: string;
  temperature_quality?: ChannelQuality;
  humidity_quality?: ChannelQuality;
  pressure_quality?: ChannelQuality;
  gas_resistance_quality?: ChannelQuality;
  pressure_pa?: number | null;
  gas_resistance_ohm?: number | null;
  bme680_environment_source?: SensorSource;
  bme680_gas_source?: SensorSource;
  bme680_heater_enabled?: boolean;
  bme680_heater_temperature_c?: number;
  bme680_heater_duration_ms?: number;
  bme680_recovery_reason?: 'none' | 'heated_conversion_failed';
  boot_id?: string;
  bme680_environment_valid?: boolean;
  bme680_gas_valid?: boolean;
  bme680_heater_stable?: boolean;
  mq3_adc_mv?: number;
  mq135_adc_mv?: number;
  mq3_average_raw?: number;
  mq135_average_raw?: number;
  mq3_average_mv?: number;
  mq135_average_mv?: number;
  sequence: number;
  uptime_ms: number;
  device_id: string;
  mq3_raw: number;
  mq135_raw: number;
  mq3_pin_voltage_v: number;
  mq3_sensor_voltage_v: number;
  mq135_pin_voltage_v: number;
  mq135_sensor_voltage_v: number;
  mq3_relative_index: number;
  mq135_relative_index: number;
  combined_gas_index: number;
  gas_status: 'GOOD' | 'NORMAL' | 'POOR' | 'CRITICAL';
  temperature_c: number | null;
  humidity_pct: number | null;
  pressure_hpa: number | null;
  gas_resistance_kohm: number | null;
  bme680_valid: boolean;
  bme680_simulated: boolean;
  received_at: number;
};

export type ChannelQuality = 'valid' | 'warming_up' | 'missing' | 'invalid' | 'stale' | 'uncalibrated';
export type SensorSource = ChannelQuality | 'measured' | 'simulated';
export type DeviceRecordCursor = { device: string; sequence: number; uptime: number; boot?: string };
export function isNewSession(previous: DeviceRecordCursor, next: Pick<LiveReading, 'device_id' | 'sequence' | 'uptime_ms' | 'boot_id'>) {
  return previous.device !== next.device_id || (previous.boot !== undefined && next.boot_id !== undefined
    ? previous.boot !== next.boot_id : next.uptime_ms < previous.uptime);
}
export function shouldAcceptRecord(previous: DeviceRecordCursor | null, next: Pick<LiveReading, 'device_id' | 'sequence' | 'uptime_ms' | 'boot_id'>) {
  return !previous || isNewSession(previous, next) || next.sequence > previous.sequence;
}

export function sensorSource(reading: LiveReading | null, sensor: 'mq3' | 'mq135' | 'bme680' | 'environment' | 'temperature' | 'humidity' | 'pressure', now = Date.now()): SensorSource {
  if (!reading) return 'missing';
  if (now - reading.received_at >= 30_000) return 'stale';
  if (sensor === 'bme680' || sensor === 'environment' || sensor === 'temperature' || sensor === 'humidity' || sensor === 'pressure') {
    if (reading.bme680_simulated) return 'simulated';
    const quality = sensor === 'bme680' ? reading.gas_resistance_quality
      : sensor === 'humidity' ? reading.humidity_quality : sensor === 'pressure' ? reading.pressure_quality : reading.temperature_quality;
    if (quality && quality !== 'valid') return quality;
    if (sensor === 'environment' && reading.bme680_environment_source) return reading.bme680_environment_source;
    if (sensor === 'bme680' && reading.bme680_gas_source) return reading.bme680_gas_source;
    return (sensor === 'environment' ? reading.bme680_environment_valid ?? reading.bme680_valid : reading.bme680_valid) ? 'measured' : 'invalid';
  }
  const raw = sensor === 'mq3' ? reading.mq3_raw : reading.mq135_raw;
  const quality = sensor === 'mq3' ? reading.mq3_quality : reading.mq135_quality;
  if (quality && quality !== 'valid') return quality;
  return Number.isInteger(raw) && raw >= 0 && raw <= 4095 ? 'measured' : 'invalid';
}

type SerialReader = ReadableStreamDefaultReader<Uint8Array>;
type SerialPortLike = {
  open(options: { baudRate: number }): Promise<void>;
  close(): Promise<void>;
  readable: ReadableStream<Uint8Array> | null;
};
type SerialApi = { requestPort(): Promise<SerialPortLike> };

declare global {
  interface Navigator { serial?: SerialApi }
}

const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);
const inRange = (value: unknown, low: number, high: number): value is number => finite(value) && value >= low && value <= high;

export function parseTelemetry(value: unknown): Omit<LiveReading, 'received_at'> | null {
  if (!value || typeof value !== 'object') return null;
  const data = value as Record<string, unknown>;
  const sensors = (data.sensors && typeof data.sensors === 'object' ? data.sensors : {}) as Record<string, any>;
  const quality = (data.quality && typeof data.quality === 'object' ? data.quality : {}) as Record<string, unknown>;
  const mq3Sensor = (sensors.mq3 && typeof sensors.mq3 === 'object' ? sensors.mq3 : {}) as Record<string, unknown>;
  const mq135Sensor = (sensors.mq135 && typeof sensors.mq135 === 'object' ? sensors.mq135 : {}) as Record<string, unknown>;
  const bmeSensor = (sensors.bme680 && typeof sensors.bme680 === 'object' ? sensors.bme680 : {}) as Record<string, any>;
  const channelQuality = (key: string, nested: unknown): ChannelQuality | undefined => {
    const candidate = typeof nested === 'string' ? nested : quality[key];
    return ['valid', 'warming_up', 'missing', 'invalid', 'stale', 'uncalibrated'].includes(String(candidate))
      ? candidate as ChannelQuality : undefined;
  };
  if (data.type !== 'telemetry' || data.schema_version !== 1) return null;
  if (!inRange(data.sequence, 0, Number.MAX_SAFE_INTEGER) || !inRange(data.uptime_ms, 0, Number.MAX_SAFE_INTEGER)) return null;
  if (!Number.isInteger(data.sequence) || !Number.isInteger(data.uptime_ms)) return null;
  if (typeof data.device_id !== 'string' || data.device_id.length < 1 || data.device_id.length > 64) return null;
  const mq3Value = data.mq3_raw ?? mq3Sensor.raw_adc;
  const mq135Value = data.mq135_raw ?? mq135Sensor.raw_adc;
  if (!inRange(mq3Value, 0, 4095) || !inRange(mq135Value, 0, 4095)) return null;
  if (!Number.isInteger(mq3Value) || !Number.isInteger(mq135Value)) return null;

  const mq3Raw = mq3Value;
  const mq135Raw = mq135Value;
  const mq3Pin = finite(data.mq3_pin_voltage_v) ? data.mq3_pin_voltage_v : (mq3Raw / 4095) * 3.3;
  const mq135Pin = finite(data.mq135_pin_voltage_v) ? data.mq135_pin_voltage_v : (mq135Raw / 4095) * 3.3;
  if (!inRange(mq3Pin, 0, 3.3) || !inRange(mq135Pin, 0, 3.3)) return null;

  if (data.boot_id !== undefined && (typeof data.boot_id !== 'string' || !/^[a-zA-Z0-9_-]{1,64}$/.test(data.boot_id))) return null;
  const simulated = data.bme680_simulated === true;
  const temperature = data.temperature_c ?? bmeSensor.temperature?.value;
  const humidity = data.humidity_pct ?? bmeSensor.humidity?.value;
  const pressurePaValue = data.pressure_pa ?? bmeSensor.pressure?.value;
  const pressureHpaValue = data.pressure_hpa ?? (finite(pressurePaValue) ? pressurePaValue / 100 : undefined);
  const gasOhmValue = data.gas_resistance_ohm ?? bmeSensor.gas_resistance?.value;
  const gasKohmValue = data.gas_resistance_kohm ?? (finite(gasOhmValue) ? gasOhmValue / 1000 : undefined);
  const bmeUnitsValid = (!bmeSensor.temperature || bmeSensor.temperature.unit === 'Cel')
    && (!bmeSensor.humidity || bmeSensor.humidity.unit === '%')
    && (!bmeSensor.pressure || bmeSensor.pressure.unit === 'Pa')
    && (!bmeSensor.gas_resistance || bmeSensor.gas_resistance.unit === 'ohm');
  const tempQuality = channelQuality('temperature', bmeSensor.temperature?.quality);
  const humidityQuality = channelQuality('humidity', bmeSensor.humidity?.quality);
  const pressureQuality = channelQuality('pressure', bmeSensor.pressure?.quality);
  const gasQuality = channelQuality('gas_resistance', bmeSensor.gas_resistance?.quality);
  const environmentValid = !simulated && (data.bme680_environment_valid === true || (tempQuality === 'valid' && humidityQuality === 'valid' && pressureQuality === 'valid') || data.bme680_valid === true)
    && inRange(temperature, -40, 85) && inRange(humidity, 0, 100)
    && inRange(pressureHpaValue, 300, 1200)
    && bmeUnitsValid && ![tempQuality, humidityQuality, pressureQuality].some((state) => state && state !== 'valid');
  const bmeValid = environmentValid && (data.bme680_valid === true || gasQuality === 'valid')
    && data.bme680_heater_enabled !== false && data.bme680_gas_valid !== false && data.bme680_heater_stable !== false
    && bmeUnitsValid && (!gasQuality || gasQuality === 'valid')
    && inRange(gasKohmValue, Number.MIN_VALUE, 100_000);
  const mq3Index = finite(data.mq3_relative_index) ? data.mq3_relative_index : (mq3Raw / 4095) * 100;
  const mq135Index = finite(data.mq135_relative_index) ? data.mq135_relative_index : (mq135Raw / 4095) * 100;
  const combined = finite(data.combined_gas_index) ? data.combined_gas_index : (mq3Index + mq135Index) / 2;
  if (![mq3Index, mq135Index, combined].every((item) => inRange(item, 0, 100))) return null;
  const gasStatus = data.gas_status;
  if (!['GOOD', 'NORMAL', 'POOR', 'CRITICAL'].includes(String(gasStatus))) return null;

  return {
    clock_status: data.clock_status === 'synchronized' || data.clock_status === 'unsynchronized' ? data.clock_status : 'unknown',
    firmware_version: typeof data.firmware_version === 'string' ? data.firmware_version.slice(0, 32) : undefined,
    mq3_quality: channelQuality('mq3', mq3Sensor.quality ?? data.mq3_quality) ?? (mq3Raw > 0 && mq3Raw < 4095 ? 'valid' : 'invalid'),
    mq135_quality: channelQuality('mq135', mq135Sensor.quality ?? data.mq135_quality) ?? (mq135Raw > 0 && mq135Raw < 4095 ? 'valid' : 'invalid'),
    mq3_calibration_status: typeof mq3Sensor.calibration === 'string' ? mq3Sensor.calibration : typeof data.mq3_calibration_status === 'string' ? data.mq3_calibration_status : undefined,
    mq135_calibration_status: typeof mq135Sensor.calibration === 'string' ? mq135Sensor.calibration : typeof data.mq135_calibration_status === 'string' ? data.mq135_calibration_status : undefined,
    temperature_quality: environmentValid ? tempQuality ?? 'valid' : tempQuality === 'missing' ? 'missing' : 'invalid',
    humidity_quality: environmentValid ? humidityQuality ?? 'valid' : humidityQuality === 'missing' ? 'missing' : 'invalid',
    pressure_quality: environmentValid ? pressureQuality ?? 'valid' : pressureQuality === 'missing' ? 'missing' : 'invalid',
    gas_resistance_quality: bmeValid ? 'valid' : gasQuality === 'missing' || gasQuality === 'warming_up' || gasQuality === 'uncalibrated' ? gasQuality : data.bme680_gas_valid === false || data.bme680_valid === false ? 'invalid' : 'missing',
    pressure_pa: environmentValid ? (finite(pressurePaValue) ? pressurePaValue : (pressureHpaValue as number) * 100) : null,
    gas_resistance_ohm: bmeValid ? (finite(gasOhmValue) ? gasOhmValue : (gasKohmValue as number) * 1000) : null,
    boot_id: data.boot_id as string | undefined,
    bme680_environment_source: environmentValid ? 'measured' : data.bme680_environment_valid === undefined && data.bme680_valid === undefined && data.temperature_c == null ? 'missing' : 'invalid',
    bme680_gas_source: bmeValid ? 'measured' : data.bme680_gas_valid === undefined && data.bme680_valid === undefined && data.gas_resistance_kohm == null ? 'missing' : 'invalid',
    bme680_environment_valid: environmentValid,
    bme680_heater_enabled: typeof data.bme680_heater_enabled === 'boolean' ? data.bme680_heater_enabled : undefined,
    bme680_heater_temperature_c: inRange(data.bme680_heater_temperature_c, 0, 400) ? data.bme680_heater_temperature_c : undefined,
    bme680_heater_duration_ms: inRange(data.bme680_heater_duration_ms, 0, 4032) ? data.bme680_heater_duration_ms : undefined,
    bme680_recovery_reason: data.bme680_recovery_reason === 'none' || data.bme680_recovery_reason === 'heated_conversion_failed' ? data.bme680_recovery_reason : undefined,
    bme680_gas_valid: bmeValid,
    bme680_heater_stable: data.bme680_heater_stable === true,
    ...Object.fromEntries(['mq3_adc_mv', 'mq135_adc_mv', 'mq3_average_raw', 'mq135_average_raw', 'mq3_average_mv', 'mq135_average_mv']
      .filter((key) => inRange(data[key], 0, key.endsWith('_raw') ? 4095 : 3300)).map((key) => [key, data[key]])),
    sequence: data.sequence,
    uptime_ms: data.uptime_ms,
    device_id: data.device_id,
    mq3_raw: mq3Raw,
    mq135_raw: mq135Raw,
    mq3_pin_voltage_v: mq3Pin,
    mq3_sensor_voltage_v: finite(data.mq3_sensor_voltage_v) ? data.mq3_sensor_voltage_v : mq3Pin * (28 / 18),
    mq135_pin_voltage_v: mq135Pin,
    mq135_sensor_voltage_v: finite(data.mq135_sensor_voltage_v) ? data.mq135_sensor_voltage_v : mq135Pin * (28 / 18),
    mq3_relative_index: mq3Index,
    mq135_relative_index: mq135Index,
    combined_gas_index: combined,
    gas_status: gasStatus as LiveReading['gas_status'],
    temperature_c: environmentValid ? temperature as number : null,
    humidity_pct: environmentValid ? humidity as number : null,
    pressure_hpa: environmentValid ? pressureHpaValue as number : null,
    gas_resistance_kohm: bmeValid ? gasKohmValue as number : null,
    bme680_valid: bmeValid,
    bme680_simulated: data.bme680_simulated === true,
  };
}

// Adapter for the USB validation sketch and the original Arduino monitor sketch.
// Each delimiter closes a sample; values are never carried across samples.
export function createMonitorParser() {
  let fields: Record<string, unknown> = {};
  let sensor: 'mq3' | 'mq135' | null = null;
  let sequence = 0;
  const startedAt = Date.now();
  const reset = () => { fields = {}; sensor = null; };
  const flush = () => {
    // A delimiter ends the cycle even when incomplete; never carry values forward.
    if (!finite(fields.mq3_raw) || !finite(fields.mq135_raw)) { reset(); return null; }
    const sample = fields;
    reset();
    const environmentValid = ['temperature_c', 'humidity_pct', 'pressure_hpa'].every((key) => finite(sample[key]));
    const bmeValid = ['temperature_c', 'humidity_pct', 'pressure_hpa', 'gas_resistance_kohm'].every((key) => finite(sample[key]));
    const combined = ((sample.mq3_raw as number) + (sample.mq135_raw as number)) / 4095 * 50;
    return parseTelemetry({
      ...sample, type: 'telemetry', schema_version: 1,
      device_id: 'ESP32-WASH-001', sequence: sequence++, uptime_ms: Date.now() - startedAt,
      bme680_valid: bmeValid, bme680_environment_valid: environmentValid, bme680_simulated: false,
      temperature_c: environmentValid ? sample.temperature_c : null,
      humidity_pct: environmentValid ? sample.humidity_pct : null,
      pressure_hpa: environmentValid ? sample.pressure_hpa : null,
      gas_resistance_kohm: bmeValid ? sample.gas_resistance_kohm : null,
      gas_status: combined < 25 ? 'GOOD' : combined < 50 ? 'NORMAL' : combined < 75 ? 'POOR' : 'CRITICAL',
    });
  };
  const push = (input: string) => {
    const line = input.replace(/^\s*\d{1,2}:\d{2}:\d{2}(?:\.\d+)?\s*->\s*/, '').trim();
    const number = line.match(/:\s*(-?\d+(?:\.\d+)?)/)?.[1];
    const namedRaw = line.match(/MQ-?(3|135)\b.*?Raw(?:\s*ADC)?\s*[:=]\s*(\d+)/i);
    if (namedRaw) fields[`${namedRaw[1] === '3' ? 'mq3' : 'mq135'}_raw`] = Number(namedRaw[2]);
    const inline = line.match(/MQ-(3|135).*?Raw\s*=\s*(\d+).*?Pin\s*=\s*([\d.]+)\s*V.*?Sensor\s*=\s*([\d.]+)\s*V/i);
    if (inline) {
      const key = inline[1] === '3' ? 'mq3' : 'mq135';
      fields[`${key}_raw`] = Number(inline[2]);
      fields[`${key}_pin_voltage_v`] = Number(inline[3]);
      fields[`${key}_sensor_voltage_v`] = Number(inline[4]);
    } else if (/^(?:-+\s*)?MQ-(3|135)\b/i.test(line)) {
      sensor = /^(?:-+\s*)?MQ-135\b/i.test(line) ? 'mq135' : 'mq3';
    } else if (sensor && number !== undefined) {
      if (/^Raw ADC\s*:/i.test(line)) fields[`${sensor}_raw`] = Number(number);
      if (/^(?:ADC )?voltage\s*:/i.test(line)) fields[`${sensor}_pin_voltage_v`] = Number(number);
      if (/^Sensor output.*?:/i.test(line)) fields[`${sensor}_sensor_voltage_v`] = Number(number);
      if (/^Relative(?:\/normalized)? index\s*:/i.test(line)) fields[`${sensor}_relative_index`] = Number(number);
    }
    if (number !== undefined) {
      if (/^Temperature\s*:/i.test(line)) fields.temperature_c = Number(number);
      if (/^Humidity\s*:/i.test(line)) fields.humidity_pct = Number(number);
      if (/^Pressure\s*:/i.test(line)) fields.pressure_hpa = Number(number);
      if (/^Gas\s*Resist(?:ance|\.)\s*:/i.test(line)) fields.gas_resistance_kohm = Number(number);
    }
    if (/BME680.*(?:offline|failed|error)|ERROR:.*BME680/i.test(line)) {
      for (const key of ['temperature_c', 'humidity_pct', 'pressure_hpa', 'gas_resistance_kohm']) delete fields[key];
    }
    if (/^[-=]{5,}$/.test(line)) return flush();
    return null;
  };
  return { push, reset, flush };
}

export const BME680_DEMO_INPUTS = {
  temperature_c: 30,
  humidity_pct: 68,
  pressure_hpa: 1014,
  gas_resistance_kohm: 55,
} as const;

export function withBmeSample(reading: LiveReading, enabled = false): LiveReading {
  if (!enabled || reading.bme680_valid) return reading;
  // Fixed demo-only inputs; MQ measurements are copied without alteration.
  return { ...reading, ...BME680_DEMO_INPUTS, pressure_pa: BME680_DEMO_INPUTS.pressure_hpa * 100,
    gas_resistance_ohm: BME680_DEMO_INPUTS.gas_resistance_kohm * 1000,
    temperature_quality: 'valid', humidity_quality: 'valid', pressure_quality: 'valid', gas_resistance_quality: 'valid',
    bme680_simulated: true, bme680_valid: false, bme680_environment_valid: false };
}

export function parseSensorRecord(value: Record<string, unknown>, sequence: number, uptime: number) {
  const strict = parseTelemetry(value);
  if (strict) return strict;
  if (value.schema_version !== undefined) return null; // Never repair a malformed canonical frame.
  if (value.type !== undefined && value.type !== 'telemetry') return null;
  const mq3 = value.mq3_raw ?? value.mq3Raw;
  const mq135 = value.mq135_raw ?? value.mq135Raw;
  if (!inRange(mq3, 0, 4095) || !inRange(mq135, 0, 4095)) return null;
  const bmeValid = value.bme680_simulated !== true && value.bme680_valid === true;
  const combined = (mq3 + mq135) / 4095 * 50;
  return parseTelemetry({
    ...value, type: 'telemetry', schema_version: 1,
    device_id: value.device_id ?? 'ESP32-WASH-001',
    sequence: value.sequence ?? sequence, uptime_ms: value.uptime_ms ?? uptime,
    mq3_raw: mq3, mq135_raw: mq135, bme680_valid: bmeValid, bme680_simulated: value.bme680_simulated === true,
    temperature_c: bmeValid ? value.temperature_c : null,
    humidity_pct: bmeValid ? value.humidity_pct : null,
    pressure_hpa: bmeValid ? value.pressure_hpa : null,
    gas_resistance_kohm: bmeValid ? value.gas_resistance_kohm : null,
    gas_status: value.gas_status ?? (combined < 25 ? 'GOOD' : combined < 50 ? 'NORMAL' : combined < 75 ? 'POOR' : 'CRITICAL'),
  });
}

export async function connectSerial(
  onReading: (reading: LiveReading) => void,
  onStatus: (message: string) => void,
  onConnected?: () => void,
  onLines?: (lines: string[]) => void,
) {
  if (!navigator.serial) throw new Error('Web Serial is unavailable. Open the site in Chrome or Edge on localhost/HTTPS.');
  onStatus('Choose the ESP32 serial port…');
  const port = await navigator.serial.requestPort();
  try {
    await port.open({ baudRate: 115200 });
  } catch (error) {
    const detail = error instanceof Error ? ` (${error.message})` : '';
    throw new Error(`Could not open the ESP32 serial port. Close Arduino Serial Monitor/Plotter and other apps using this COM port.${detail}`);
  }
  const reader: SerialReader | null = port.readable?.getReader() ?? null;
  if (!reader) {
    await port.close();
    throw new Error('The selected serial port did not provide a readable stream.');
  }

  let stopped = false;
  let receivedBytes = false;
  let receivedReading = false;

  const deliver = (parsed: Omit<LiveReading, 'received_at'>) => {
    receivedReading = true;
    onReading({ ...parsed, received_at: Date.now() });
    onStatus('ESP32 connected · receiving MQ readings');
  };
  const processor = createSerialProcessor(deliver, onStatus, onLines);
  onConnected?.();
  onStatus('ESP32 connected · waiting for first reading');
  const waitingTimer = setTimeout(() => {
    if (stopped || receivedReading) return;
    onStatus(receivedBytes
      ? 'Serial data received; waiting for MQ-135 and MQ-3 ADC values. Check the USB serial diagnostics below.'
      : 'Port open but no serial data. Press ESP32 EN/RESET, confirm the correct COM port and firmware baud rate of 115200.');
  }, 8000);
  const done = (async () => {
    try {
      while (!stopped) {
        const { value, done: streamDone } = await reader.read();
        if (streamDone) break;
        receivedBytes ||= Boolean(value?.length);
        if (value) processor.push(value);

      }
      if (!stopped) onStatus('ESP32 serial stream ended · reconnect to resume');
    } catch (error) {
      if (!stopped) onStatus(error instanceof Error ? `Serial connection lost · ${error.message}` : 'Serial connection lost');
    } finally {
      clearTimeout(waitingTimer);
      processor.reset();
      if (!stopped) {
        stopped = true;
        reader.releaseLock();
        await port.close().catch(() => undefined);
      }
    }
  })();

  return {
    closed: done,
    close: async () => {
      if (stopped) return;
      stopped = true;
      await reader.cancel().catch(() => undefined);
      await done.catch(() => undefined);
      reader.releaseLock();
      await port.close().catch(() => undefined);
    },
  };
}

// No time-based flush: an incomplete record cannot become complete just because
// USB delivery paused. Current dual-output firmware announces canonical JSON.
export function createSerialProcessor(onRecord: (record: Omit<LiveReading, 'received_at'>) => void,
  onStatus: (status: string) => void = () => {}, onLines?: (lines: string[]) => void) {
  let decoder = new TextDecoder();
  let line = '';
  let discarding = false;
  let canonical = false;
  let previous: DeviceRecordCursor | null = null;
  const retired = new Set<string>();
  const monitor = createMonitorParser();
  let sequence = 0;
  const started = Date.now();
  const accept = (record: Omit<LiveReading, 'received_at'>) => {
    const identity = `${record.device_id}:${record.boot_id}`;
    if (record.boot_id && retired.has(identity)) return;
    if (!shouldAcceptRecord(previous, record)) return;
    if (previous?.boot && isNewSession(previous, record)) {
      retired.add(`${previous.device}:${previous.boot}`);
      if (retired.size > 128) retired.delete(retired.values().next().value!);
    }
    previous = { device: record.device_id, boot: record.boot_id, sequence: record.sequence, uptime: record.uptime_ms };
    onRecord(record);
  };
  const consume = (input: string) => {
    onLines?.([input.slice(0, 2048)]);
    if (input.includes('IoTSense sensor readings') || input.includes('IOTSENSE_JSON_V1')) {
      canonical = true; monitor.reset(); return;
    }
    if (!input.trim()) return;
    if (input.trimStart().startsWith('{')) {
      canonical = true; monitor.reset();
      try {
        const value = JSON.parse(input);
        if (value?.type === 'startup_error') { onStatus(`ESP32 startup error � ${String(value.code)}`); return; }
        const parsed = parseSensorRecord(value, sequence++, Date.now() - started);
        if (parsed) accept(parsed); else onStatus('Connected � ignored an invalid telemetry record');
      } catch { onStatus('Connected � ignored malformed telemetry record'); }
    } else if (!canonical) {
      const sample = monitor.push(input);
      if (sample) accept(sample);
    }
  };
  return {
    push(bytes: Uint8Array) {
      for (const character of decoder.decode(bytes, { stream: true })) {
        if (character === '\r' || character === '\n') {
          if (!discarding && line) consume(line);
          line = ''; discarding = false;
        } else if (!discarding) {
          line += character;
          if (line.length > 16384) { line = ''; discarding = true; monitor.reset(); onStatus('Serial input reset � oversized record discarded'); }
        }
      }
    },
    reset() { decoder = new TextDecoder(); line = ''; discarding = false; canonical = false; previous = null; retired.clear(); monitor.reset(); },
  };
}
