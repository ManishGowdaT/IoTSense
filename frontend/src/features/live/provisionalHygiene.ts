type Sample = {
  device_id?: string | null;
  source_mode: string;
  observed_at: string;
  received_at: string;
  readings: Array<{ sensor_key: string; metric: string; value: number | null; unit: string; quality: string }>;
};

export type RoomReference = { deviceId: string; index: number };

// Demonstration-only relative response indicator. The operational score is supplied by the backend.
export function provisionalHygiene(sample: Sample | null | undefined, reference: RoomReference, now = Date.now()) {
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
  const score = Math.round(100 * (1 - Math.max(0, reading.value - reference.index) / (100 - reference.index)));
  return { score, classification: score >= 80 ? 'Clean' : score >= 50 ? 'Moderate' : 'Dirty' };
}
