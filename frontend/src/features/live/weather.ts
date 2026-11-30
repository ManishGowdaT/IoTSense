import { useEffect, useState } from 'react';

export const WEATHER_URL = 'https://api.open-meteo.com/v1/forecast?latitude=12.9716&longitude=77.5946&current=temperature_2m,relative_humidity_2m,surface_pressure&timezone=UTC&timeformat=unixtime';
export type WeatherReading = { temperature: number; humidity: number; pressure: number; at: number };

export function parseWeather(value: unknown, now = Date.now()): WeatherReading {
  const current = (value as { current?: Record<string, unknown> } | null)?.current;
  if (!current) throw new Error('Weather provider returned no current conditions.');
  const temperature = current.temperature_2m;
  const humidity = current.relative_humidity_2m;
  const pressure = current.surface_pressure;
  const at = current.time;
  if (![temperature, humidity, pressure, at].every((v) => typeof v === 'number' && Number.isFinite(v))) throw new Error('Weather provider returned incomplete conditions.');
  if ((humidity as number) < 0 || (humidity as number) > 100 || (pressure as number) < 300 || (pressure as number) > 1200) throw new Error('Weather conditions are outside supported ranges.');
  if (Math.abs(now - (at as number) * 1000) > 3 * 60 * 60 * 1000) throw new Error('Current weather is out of date.');
  return { temperature: temperature as number, humidity: humidity as number, pressure: pressure as number, at: (at as number) * 1000 };
}

export function useExternalWeather(connected: boolean) {
  const [reading, setReading] = useState<WeatherReading | null>(null);
  const [status, setStatus] = useState('Connect ESP32 to start the external weather feed.');
  useEffect(() => {
    if (!connected) { setReading(null); setStatus('Connect ESP32 to start the external weather feed.'); return; }
    let cancelled = false;
    let controller: AbortController | null = null;
    const refresh = async () => {
      controller?.abort();
      controller = new AbortController();
      const timeout = setTimeout(() => controller?.abort(), 12_000);
      try {
        setStatus('Fetching current Bengaluru weather…');
        const response = await fetch(WEATHER_URL, { signal: controller.signal });
        if (!response.ok) throw new Error(`Weather service returned HTTP ${response.status}.`);
        const next = parseWeather(await response.json());
        if (!cancelled) { setReading(next); setStatus('External weather connected · refreshes every 5 minutes.'); }
      } catch (error) {
        if (!cancelled) { setReading(null); setStatus(`External weather unavailable · ${error instanceof Error ? error.message : 'connection failed'}`); }
      } finally { clearTimeout(timeout); }
    };
    void refresh();
    const interval = setInterval(() => void refresh(), 300_000);
    return () => { cancelled = true; clearInterval(interval); controller?.abort(); };
  }, [connected]);
  return { reading, status };
}
