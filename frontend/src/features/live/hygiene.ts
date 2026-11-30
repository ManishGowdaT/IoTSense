import type { LiveReading } from './serial';

// Prototype ranges only. Validate against room and sensor baselines before use.
export const HYGIENE_RANGES = {
  mq135Low: 300,
  mq135High: 1800,
  mq3Low: 300,
  mq3High: 1500,
  bmeGasCleanKohm: 150,
  bmeGasContaminatedKohm: 10,
  cleaningBonus: 10,
  humidityRisePct: 0.15,
  cleaningSignalHigh: 0.6,
};

export function normalize(value: number, low: number, high: number) {
  return Math.max(0, Math.min(1, (value - low) / (high - low)));
}

function signals(reading: LiveReading) {
  return {
    gas: normalize(reading.mq135_raw, HYGIENE_RANGES.mq135Low, HYGIENE_RANGES.mq135High),
    voc: reading.gas_resistance_kohm === null
      ? null
      : normalize(HYGIENE_RANGES.bmeGasCleanKohm - reading.gas_resistance_kohm, 0,
        HYGIENE_RANGES.bmeGasCleanKohm - HYGIENE_RANGES.bmeGasContaminatedKohm),
    cleaning: normalize(reading.mq3_raw, HYGIENE_RANGES.mq3Low, HYGIENE_RANGES.mq3High),
  };
}

export type HygieneResult = {
  available: boolean;
  gas: number;
  voc: number | null;
  cleaning: number;
  dirtyIndex: number | null;
  rawScore: number | null;
  cleaningBonus: number;
  score: number | null;
  status: 'Clean' | 'Moderate' | 'Dirty' | 'Unavailable';
  humidityRising: boolean;
  contaminationDecreasing: boolean;
  cleaningDetected: boolean;
  cause: string;
  alert: boolean;
};

export function calculateHygiene(reading: LiveReading, history: LiveReading[], now = reading.received_at): HygieneResult {
  const current = signals(reading);
  // Only compare with the immediately preceding sample. A failed BME sample
  // breaks the trend, so a later sample cannot bridge across that gap.
  const immediatelyPrevious = [...history].reverse().find((item) => item.received_at < reading.received_at);
  const previousReading = immediatelyPrevious?.bme680_valid
    && immediatelyPrevious.device_id === reading.device_id
    && immediatelyPrevious.boot_id === reading.boot_id
    && immediatelyPrevious.sequence + 1 === reading.sequence
    && immediatelyPrevious.uptime_ms < reading.uptime_ms
    && reading.received_at - immediatelyPrevious.received_at <= 30_000
    && immediatelyPrevious.gas_resistance_kohm !== null
    && immediatelyPrevious.humidity_pct !== null
    ? immediatelyPrevious
    : undefined;
  const previous = previousReading ? signals(previousReading) : null;
  const physicalCalibrated = reading.mq135_calibration_status === 'calibrated'
    && reading.mq3_calibration_status === 'calibrated';
  const channelsValid = reading.mq135_quality !== 'invalid' && reading.mq135_quality !== 'missing'
    && reading.mq135_quality !== 'stale' && reading.mq135_quality !== 'warming_up'
    && reading.mq3_quality !== 'invalid' && reading.mq3_quality !== 'missing'
    && reading.mq3_quality !== 'stale' && reading.mq3_quality !== 'warming_up'
    && reading.temperature_quality !== 'invalid' && reading.temperature_quality !== 'missing'
    && reading.temperature_quality !== 'stale' && reading.temperature_quality !== 'warming_up'
    && reading.humidity_quality !== 'invalid' && reading.humidity_quality !== 'missing'
    && reading.humidity_quality !== 'stale' && reading.humidity_quality !== 'warming_up'
    && reading.pressure_quality !== 'invalid' && reading.pressure_quality !== 'missing'
    && reading.pressure_quality !== 'stale' && reading.pressure_quality !== 'warming_up'
    && reading.gas_resistance_quality !== 'invalid' && reading.gas_resistance_quality !== 'missing'
    && reading.gas_resistance_quality !== 'stale' && reading.gas_resistance_quality !== 'warming_up';
  const available = now - reading.received_at >= 0 && now - reading.received_at < 30_000
    && channelsValid && (reading.bme680_simulated || physicalCalibrated)
    && Number.isInteger(reading.mq135_raw) && reading.mq135_raw >= 0 && reading.mq135_raw <= 4095
    && Number.isInteger(reading.mq3_raw) && reading.mq3_raw >= 0 && reading.mq3_raw <= 4095
    && Number.isFinite(reading.gas_resistance_kohm) && (reading.gas_resistance_kohm ?? 0) > 0
    && Number.isFinite(reading.humidity_pct) && (reading.humidity_pct ?? -1) >= 0 && (reading.humidity_pct ?? 101) <= 100
    && (reading.bme680_valid || reading.bme680_simulated) && current.voc !== null
    && reading.humidity_pct !== null;

  const dirtyIndex = available ? 0.5 * current.gas + 0.5 * current.voc! : null;
  const rawScore = dirtyIndex === null ? null : 100 - dirtyIndex * 100;
  const humidityRising = available && !reading.bme680_simulated && !previousReading?.bme680_simulated && previousReading !== undefined
    && reading.humidity_pct !== null
    && previousReading.humidity_pct !== null
    // Decimal humidity fields can have tiny binary rounding errors at 0.15.
    && reading.humidity_pct - previousReading.humidity_pct + 1e-9 >= HYGIENE_RANGES.humidityRisePct;
  const cleaningDetected = available
    && current.cleaning >= HYGIENE_RANGES.cleaningSignalHigh
    && humidityRising;
  const cleaningBonus = cleaningDetected ? HYGIENE_RANGES.cleaningBonus : 0;
  const score = rawScore === null ? null : Math.min(100, Math.max(0, Math.round(rawScore + cleaningBonus)));
  const status = score === null ? 'Unavailable' : score >= 80 ? 'Clean' : score >= 50 ? 'Moderate' : 'Dirty';
  const contaminationDecreasing = !reading.bme680_simulated && !previousReading?.bme680_simulated && previous?.voc !== null && previous?.voc !== undefined
    && dirtyIndex !== null && dirtyIndex < 0.5 * previous.gas + 0.5 * previous.voc - 0.01;

  let cause = available
    ? 'No strong cause signal; continue monitoring the sensor trend.'
    : reading.bme680_simulated ? 'Demo estimate unavailable because required sample inputs are incomplete or stale.'
      : !physicalCalibrated ? 'Score unavailable: physical MQ channels are uncalibrated; raw readings remain available.'
        : 'Score unavailable because required physical sensor inputs are missing, invalid, warming up or stale.';
  if (cleaningDetected && contaminationDecreasing) {
    cause = 'Possible cleaning in progress: MQ-3 signal is high, humidity is rising, and contamination index is decreasing.';
  } else if (available && current.gas >= 0.65 && current.cleaning < HYGIENE_RANGES.cleaningSignalHigh) {
    cause = 'Possible odor/gas response while the cleaning signal is low; check flushing and ventilation.';
  } else if (available && previous && current.voc !== null && previous.voc !== null
    && current.voc > previous.voc + 0.03 && current.cleaning < HYGIENE_RANGES.cleaningSignalHigh) {
    cause = 'VOC response is increasing while the cleaning signal is low; possible cleaning delay.';
  } else if (cleaningDetected) {
    cause = 'Possible cleaning activity detected; wait for the contamination index to decrease to confirm the trend.';
  }

  return {
    available,
    gas: current.gas,
    voc: current.voc,
    cleaning: current.cleaning,
    dirtyIndex,
    rawScore,
    cleaningBonus,
    score,
    status,
    humidityRising,
    contaminationDecreasing,
    cleaningDetected,
    cause,
    // Sample BME inputs may produce a demo score band, never an operational alert.
    alert: status === 'Dirty' && !reading.bme680_simulated,
  };
}
