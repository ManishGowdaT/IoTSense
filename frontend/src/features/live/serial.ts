export type LiveReading = {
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

export type SensorSource = 'measured' | 'simulated' | 'missing' | 'invalid' | 'stale';
export type DeviceRecordCursor = { device: string; sequence: number; uptime: number; boot?: string };
export function isNewSession(previous: DeviceRecordCursor, next: Pick<LiveReading, 'device_id' | 'sequence' | 'uptime_ms' | 'boot_id'>) {
  return previous.device !== next.device_id || (previous.boot !== undefined && next.boot_id !== undefined
    ? previous.boot !== next.boot_id : next.uptime_ms < previous.uptime);
}
export function shouldAcceptRecord(previous: DeviceRecordCursor | null, next: Pick<LiveReading, 'device_id' | 'sequence' | 'uptime_ms' | 'boot_id'>) {
  return !previous || isNewSession(previous, next) || next.sequence > previous.sequence;
}

export function sensorSource(reading: LiveReading | null, sensor: 'mq3' | 'mq135' | 'bme680' | 'environment', now = Date.now()): SensorSource {
  if (!reading) return 'missing';
  if (now - reading.received_at >= 10_000) return 'stale';
  if (sensor === 'bme680' || sensor === 'environment') {
    if (reading.bme680_simulated) return 'simulated';
    if (sensor === 'environment' && reading.bme680_environment_source) return reading.bme680_environment_source;
    if (sensor === 'bme680' && reading.bme680_gas_source) return reading.bme680_gas_source;
    return (sensor === 'environment' ? reading.bme680_environment_valid ?? reading.bme680_valid : reading.bme680_valid) ? 'measured' : 'invalid';
  }
  const raw = sensor === 'mq3' ? reading.mq3_raw : reading.mq135_raw;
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
  if (data.type !== 'telemetry' || data.schema_version !== 1) return null;
  if (!inRange(data.sequence, 0, Number.MAX_SAFE_INTEGER) || !inRange(data.uptime_ms, 0, Number.MAX_SAFE_INTEGER)) return null;
  if (!Number.isInteger(data.sequence) || !Number.isInteger(data.uptime_ms)) return null;
  if (typeof data.device_id !== 'string' || data.device_id.length < 1 || data.device_id.length > 64) return null;
  if (!inRange(data.mq3_raw, 0, 4095) || !inRange(data.mq135_raw, 0, 4095)) return null;
  if (!Number.isInteger(data.mq3_raw) || !Number.isInteger(data.mq135_raw)) return null;

  const mq3Raw = data.mq3_raw;
  const mq135Raw = data.mq135_raw;
  const mq3Pin = finite(data.mq3_pin_voltage_v) ? data.mq3_pin_voltage_v : (mq3Raw / 4095) * 3.3;
  const mq135Pin = finite(data.mq135_pin_voltage_v) ? data.mq135_pin_voltage_v : (mq135Raw / 4095) * 3.3;
  if (!inRange(mq3Pin, 0, 3.3) || !inRange(mq135Pin, 0, 3.3)) return null;

  if (data.boot_id !== undefined && (typeof data.boot_id !== 'string' || !/^[a-zA-Z0-9_-]{1,64}$/.test(data.boot_id))) return null;
  const simulated = data.bme680_simulated === true;
  const environmentValid = !simulated && (data.bme680_environment_valid === true || data.bme680_valid === true)
    && inRange(data.temperature_c, -40, 85) && inRange(data.humidity_pct, 0, 100)
    && inRange(data.pressure_hpa, 300, 1200);
  const bmeValid = environmentValid && data.bme680_valid === true
    && data.bme680_heater_enabled !== false && data.bme680_gas_valid !== false && data.bme680_heater_stable !== false
    && inRange(data.gas_resistance_kohm, Number.MIN_VALUE, 100_000);
  const mq3Index = finite(data.mq3_relative_index) ? data.mq3_relative_index : (mq3Raw / 4095) * 100;
  const mq135Index = finite(data.mq135_relative_index) ? data.mq135_relative_index : (mq135Raw / 4095) * 100;
  const combined = finite(data.combined_gas_index) ? data.combined_gas_index : (mq3Index + mq135Index) / 2;
  if (![mq3Index, mq135Index, combined].every((item) => inRange(item, 0, 100))) return null;
  const gasStatus = data.gas_status;
  if (!['GOOD', 'NORMAL', 'POOR', 'CRITICAL'].includes(String(gasStatus))) return null;

  return {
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
    temperature_c: environmentValid ? data.temperature_c as number : null,
    humidity_pct: environmentValid ? data.humidity_pct as number : null,
    pressure_hpa: environmentValid ? data.pressure_hpa as number : null,
    gas_resistance_kohm: bmeValid ? data.gas_resistance_kohm as number : null,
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
  return { ...reading, ...BME680_DEMO_INPUTS, bme680_simulated: true, bme680_valid: false, bme680_environment_valid: false };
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
  options: { simulateBme?: boolean } = {},
) {
  if (!navigator.serial) throw new Error('Web Serial is unavailable. Open the site in Chrome or Edge on localhost/HTTPS.');
  onStatus('Choose the ESP32 serial portâ€¦');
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
    onReading(withBmeSample({ ...parsed, received_at: Date.now() }, options.simulateBme === true));
    onStatus('ESP32 connected Â· receiving MQ readings');
  };
  const processor = createSerialProcessor(deliver, onStatus, onLines);
  onConnected?.();
  onStatus('ESP32 connected Â· waiting for first reading');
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
      if (!stopped) onStatus('ESP32 serial stream ended Â· reconnect to resume');
    } catch (error) {
      if (!stopped) onStatus(error instanceof Error ? `Serial connection lost Â· ${error.message}` : 'Serial connection lost');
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
        if (value?.type === 'startup_error') { onStatus(`ESP32 startup error · ${String(value.code)}`); return; }
        const parsed = parseSensorRecord(value, sequence++, Date.now() - started);
        if (parsed) accept(parsed); else onStatus('Connected · ignored an invalid telemetry record');
      } catch { onStatus('Connected · ignored malformed telemetry record'); }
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
          if (line.length > 16384) { line = ''; discarding = true; monitor.reset(); onStatus('Serial input reset · oversized record discarded'); }
        }
      }
    },
    reset() { decoder = new TextDecoder(); line = ''; discarding = false; canonical = false; previous = null; retired.clear(); monitor.reset(); },
  };
}
