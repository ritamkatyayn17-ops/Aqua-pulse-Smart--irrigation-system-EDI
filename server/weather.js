// Weather from Open-Meteo (https://open-meteo.com): free, no API key needed.

const HOURS_AHEAD = 6;

export async function getWeather(lat, lon) {
  const url = new URL('https://api.open-meteo.com/v1/forecast');
  url.search = new URLSearchParams({
    latitude: lat,
    longitude: lon,
    current: 'temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation',
    hourly: 'precipitation,precipitation_probability',
    forecast_hours: String(HOURS_AHEAD),
    wind_speed_unit: 'kmh',
    timezone: 'auto',
  }).toString();

  const response = await fetch(url, { signal: AbortSignal.timeout(5000) });
  if (!response.ok) throw new Error(`Open-Meteo returned ${response.status}`);
  const data = await response.json();

  const rain = data.hourly?.precipitation ?? [];
  const chance = data.hourly?.precipitation_probability ?? [];
  return {
    temperatureC: data.current?.temperature_2m ?? null,
    humidity: data.current?.relative_humidity_2m ?? null,
    windKmh: data.current?.wind_speed_10m ?? null,
    rainNowMm: data.current?.precipitation ?? 0,
    rainNext6hMm: Math.round(rain.reduce((a, b) => a + (b || 0), 0) * 10) / 10,
    rainChanceNext6h: chance.length ? Math.max(...chance.map(v => v || 0)) : 0,
  };
}
