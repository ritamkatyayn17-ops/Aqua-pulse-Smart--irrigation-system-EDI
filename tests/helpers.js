// Fake request/response objects that behave like Vercel's, for testing api/ files.
export function fakeReq({ method = 'POST', body, headers = {}, ip = '1.2.3.4', query = {} } = {}) {
  return { method, body, query, headers: { 'x-forwarded-for': ip, ...headers }, socket: { remoteAddress: ip } };
}
export function fakeRes() {
  const res = { statusCode: 200, headers: {}, body: undefined };
  res.status = c => { res.statusCode = c; return res; };
  res.json = o => { res.body = o; return res; };
  res.setHeader = (k, v) => { res.headers[k.toLowerCase()] = v; };
  res.end = b => { res.body = b; return res; };
  return res;
}
export const WEATHER_DRY = { temperatureC: 30, humidity: 55, windKmh: 6, rainNowMm: 0, rainNext6hMm: 0, rainChanceNext6h: 5 };
export const WEATHER_RAIN = { temperatureC: 26, humidity: 80, windKmh: 9, rainNowMm: 0.4, rainNext6hMm: 12, rainChanceNext6h: 90 };
