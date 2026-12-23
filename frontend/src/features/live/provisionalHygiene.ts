type Sample = {
  device_id?: string | null;
  source_mode: string;
  observed_at: string;
  received_at: string;
  readings: Array<{ sensor_key: string; metric: string; value: number | null; unit: string; quality: string; metadata?: Record<string,unknown> }>;
};

export type RoomReference = { deviceId: string; index: number };

// Demonstration-only relative response indicator. The operational score is supplied by the backend.
function liveIndex(sample: Sample | null | undefined, reference: RoomReference, now = Date.now()) {
  if (!sample || sample.source_mode !== 'live_hardware') return null;
  if (!reference.deviceId || sample.device_id !== reference.deviceId
    || !Number.isFinite(reference.index) || reference.index < 0 || reference.index >= 100) return null;
  const ages = [sample.observed_at, sample.received_at].map((time) => now - Date.parse(time));
  if (ages.some((age) => !Number.isFinite(age) || age < 0 || age > 30000)) return null;
  const indices = sample.readings.filter((reading) =>
    reading.sensor_key === 'mq135' && reading.metric === 'relative_index');
  if (indices.length !== 1) return null;
  const reading = indices[0];
  if (reading.unit !== '1' || !['uncalibrated', 'valid'].includes(reading.quality)
    || typeof reading.value !== 'number' || !Number.isFinite(reading.value)
    || reading.value < 0 || reading.value > 100) return null;
  const raw = sample.readings.filter(r => r.sensor_key === 'mq135' && r.metric === 'analog_raw');
  if (raw.length) {
    const adc = raw[0];
    if (raw.length !== 1 || adc.unit !== 'count' || !['valid','uncalibrated'].includes(adc.quality)
      || adc.value == null || !Number.isInteger(adc.value) || adc.value <= 0 || adc.value >= 4095
      || Math.abs(adc.value * 100 / 4095 - reading.value) > 0.0051) return null;
  }
  return reading.value;
}

export type ReferencePoint = { at: number; value: number; boot?: string; sequence?: number };

export function collectReference(previous: ReferencePoint[], sample: Sample | null | undefined, reference: RoomReference, now = Date.now()) {
  const value = liveIndex(sample, reference, now);
  if (value == null || !sample || value === 0 || value === 100) return [];
  const at = Date.parse(sample.observed_at);
  const meta = sample.readings.find(r => r.sensor_key === 'mq135' && r.metric === 'relative_index')?.metadata;
  const boot = typeof meta?.boot_id === 'string' ? meta.boot_id : undefined;
  const sequence = typeof meta?.device_sequence === 'number' ? meta.device_sequence : undefined;
  const last = previous.at(-1);
  const point = {at, value, boot, sequence};
  if (last && last.boot !== boot) return [point];
  if (last?.at === at) return previous;
  if (last?.sequence != null && sequence !== last.sequence + 1) return [point];
  const gap = last ? at - last.at : 0;
  const window = gap >= 8000 && gap <= 15000 ? previous : [];
  return [...window, point].slice(-12);
}

function median(points: ReferencePoint[]) {
  const values = points.map(p => p.value).sort((a,b) => a-b);
  const mid = Math.floor(values.length / 2);
  return values.length % 2 ? values[mid] : (values[mid-1] + values[mid]) / 2;
}

// UI stability limits in index points, not gas or hygiene thresholds.
export function stableReference(points: ReferencePoint[]) {
  if (points.length !== 12) return null;
  const center = median(points);
  const outside = (p: ReferencePoint) => Math.abs(p.value - center) > 1;
  if (points.filter(outside).length > 2 || points.slice(-2).some(outside)
    || Math.abs(median(points.slice(0,6)) - median(points.slice(6))) > 1) return null;
  return Number(center.toFixed(2));
}

export function comparisonIndex(sample: Sample | null | undefined, reference: RoomReference, now: number, points: ReferencePoint[]) {
  const current = liveIndex(sample, reference, now);
  if (current == null || !sample) return null;
  const recent = points.slice(-3);
  if (recent.length < 3 || recent[2].at !== Date.parse(sample.observed_at)
    || recent[2].value !== current || now - recent[0].at > 40000) return current;
  return median(recent);
}

export function provisionalHygiene(sample: Sample | null | undefined, reference: RoomReference, now = Date.now(), points: ReferencePoint[] = []) {
  const value = comparisonIndex(sample, reference, now, points);
  if (value == null) return null;
  // Similarity only. Each side spans the distance to its own ADC endpoint.
  // A decrease can reflect drift, airflow or power changes as well as a new environment.
  const delta = value - reference.index;
  const span = delta < 0 ? reference.index : 100 - reference.index;
  const score = Math.round(100 * (1 - Math.abs(delta) / span));
  return {
    score,
    classification: score >= 80 ? 'Near reference' : score >= 50 ? 'Changed' : 'Large change',
  };
}
