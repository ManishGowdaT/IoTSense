import type { ScreenId } from '../../app/routes';
import type { LiveReading } from './serial';
import { calculateHygiene } from './hygiene';
import { useExternalWeather } from './weather';

type Props = { screen: ScreenId; title: string; reading: LiveReading | null; history: LiveReading[]; connected: boolean; status: string; lines: string[] };

function exportReadings(history: LiveReading[]) {
  const columns: (keyof LiveReading)[] = ['received_at', 'mq135_raw', 'mq3_raw', 'temperature_c', 'humidity_pct', 'pressure_hpa', 'gas_resistance_kohm', 'bme680_valid', 'bme680_environment_valid', 'bme680_simulated', 'bme680_environment_source', 'bme680_gas_source', 'boot_id', 'mq135_adc_mv', 'mq3_adc_mv', 'mq135_average_raw', 'mq3_average_raw', 'mq135_average_mv', 'mq3_average_mv'];
  const rows = [columns.join(','), ...history.map((r) => columns.map((key) => r[key] ?? '').join(','))];
  const url = URL.createObjectURL(new Blob([rows.join('\r\n')], { type: 'text/csv' }));
  const link = document.createElement('a'); link.href = url; link.download = 'north-wing-washroom-1-readings.csv'; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function LiveWorkspace({ screen, title, reading, history, connected, status, lines }: Props) {
  const weather = useExternalWeather(connected);
  const result = reading ? calculateHygiene(reading, history) : null;
  const physical = 'ESP32 · USB serial';
  const external = 'External weather · Bengaluru';
  const cards = [
    ['MQ-135 · raw ADC', reading?.mq135_raw, '', physical],
    ['MQ-3 · raw ADC', reading?.mq3_raw, '', physical],
    ['Temperature', weather.reading?.temperature, '°C', external],
    ['Humidity', weather.reading?.humidity, '%', external],
    ['Surface pressure', weather.reading?.pressure, 'hPa', external],
    ['BME680 gas resistance', reading?.gas_resistance_kohm, 'kΩ', physical],
  ] as const;
  const readingPages = ['dashboard', 'washrooms', 'washroom-detail', 'sensor', 'analysis', 'causes', 'analytics', 'devices', 'health'];
  const incidents = history.flatMap((r, i) => {
    const calculated = calculateHygiene(r, history.slice(Math.max(0, i - 2), i));
    const previous = i ? calculateHygiene(history[i - 1], history.slice(Math.max(0, i - 3), i - 1)) : null;
    return calculated.alert && !previous?.alert ? [{ at: r.received_at, score: calculated.score }] : [];
  });
  return <>
    <div className="page-heading"><div><div className="eyebrow">MAIN BUILDING · NORTH WING · WASHROOM 1</div><h1>{title}</h1><p>Connected hardware and current external weather, with each source identified.</p></div><button className="button button-secondary" disabled={!history.length} onClick={() => exportReadings(history)}>Export hardware readings</button></div>
    {readingPages.includes(screen) && <>
      <section className="panel room-electrical-panel"><h2>North Wing · Washroom 1</h2><div className="metrics-grid">
        <div><small>ESTIMATED HYGIENE SCORE</small><h2>{result?.available ? `${result.score} / 100 · ${result.status}` : 'Unavailable'}</h2><p>{result?.available ? 'Calculated from MQ-135 and BME680 gas inputs; see source labels.' : 'Waiting for valid physical BME680 gas/VOC readings. External weather does not supply this input.'}</p></div>
        <div><small>COMBINED MQ INDEX</small><h2>{reading ? `${reading.combined_gas_index.toFixed(1)} / 100` : 'Unavailable'}</h2><p>{reading ? `${reading.gas_status} · relative ADC response` : status}</p></div>
      </div><p>{result?.cause ?? 'Connect ESP32 to receive hardware measurements.'}</p></section>
      <h2>Current readings</h2><div className="metrics-grid">{cards.map(([label, value, unit, source]) => <div className="metric-card" key={label}><div className="metric-label">{label}</div><div className="metric-value">{value === null || value === undefined ? 'Unavailable' : `${value} ${unit}`}</div><p>{source}</p></div>)}</div>
      <section className="panel room-electrical-panel"><h2>External environment source</h2><p>{weather.status}</p><p>Bengaluru outdoor conditions from <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo</a> · weather model data.</p>{weather.reading && <p>Provider time: {new Date(weather.reading.at).toLocaleString()}</p>}<p>These conditions are outside the washroom. They are excluded from the hygiene score and cleaning detection.</p></section>
      {reading && <section className="panel room-electrical-panel"><h2>Hardware electrical readings</h2><p>MQ-135: {reading.mq135_raw} raw ADC · {reading.mq135_pin_voltage_v.toFixed(3)} V at GPIO34 · {reading.mq135_sensor_voltage_v.toFixed(3)} V sensor output</p><p>MQ-3: {reading.mq3_raw} raw ADC · {reading.mq3_pin_voltage_v.toFixed(3)} V at GPIO35 · {reading.mq3_sensor_voltage_v.toFixed(3)} V sensor output</p><p>Physical BME680: {reading.bme680_valid ? `${reading.temperature_c} °C · ${reading.humidity_pct}% RH · ${reading.pressure_hpa} hPa · ${reading.gas_resistance_kohm} kΩ` : 'No valid reading received.'}</p><p>Last hardware update: {new Date(reading.received_at).toLocaleString()}</p></section>}
      {screen === 'analytics' && <section className="panel room-electrical-panel"><h2>USB session history</h2>{history.length ? <div className="table-wrap"><table><thead><tr><th>Time</th><th>MQ-135 ADC</th><th>MQ-3 ADC</th><th>Gas index</th></tr></thead><tbody>{history.slice(-100).reverse().map((r) => <tr key={`${r.sequence}-${r.received_at}`}><td>{new Date(r.received_at).toLocaleTimeString()}</td><td>{r.mq135_raw}</td><td>{r.mq3_raw}</td><td>{r.combined_gas_index.toFixed(1)}</td></tr>)}</tbody></table></div> : <p>No readings collected in this session.</p>}</section>}
    </>}
    {screen === 'alerts' && <section className="panel room-electrical-panel"><h2>Hardware hygiene alerts</h2>{incidents.length ? incidents.map((r) => <p key={r.at}>{new Date(r.at).toLocaleString()} · Dirty hygiene score {r.score} · North Wing · Washroom 1</p>) : <p>No dirty-score alerts recorded in this USB session.</p>}</section>}
    {!readingPages.includes(screen) && screen !== 'alerts' && <section className="panel room-electrical-panel"><h2>{title}</h2><p>{screen === 'provision' ? 'Connect the ESP32 using the button above. Use firmware/esp32/IoTSenseLive.ino, 115200 baud, BME680 at 0x76, MQ-135 on GPIO34 and MQ-3 on GPIO35.' : screen === 'settings' ? 'External environment: Bengaluru · refresh every 5 minutes. Hardware freshness: 10 seconds. Hygiene score: 50% gas and 50% VOC, using physical measurements only.' : 'No records are available for this feature. Measurements are collected for North Wing · Washroom 1 in the current USB session.'}</p></section>}
    <details className="panel room-electrical-panel" open={connected && !reading}><summary>Incoming USB serial diagnostics</summary><p>{status}</p><p>This log shows the actual incoming device text. If readings are unavailable, copy these lines for troubleshooting.</p><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 280, overflow: 'auto', fontSize: 12 }}>{lines.length ? lines.join('\n') : 'No serial text received yet.'}</pre></details>
  </>;
}
