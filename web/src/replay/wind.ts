// Wind at any point and time from the hourly 13 x 13 grid of the replay file.
// Bilinear between grid nodes and linear between hours, like the Python trajectories.
import type { WindMeta } from "./types";

export function sampleWind(wind: Int8Array, m: WindMeta, hours: number, lon: number, lat: number, hour: number): [number, number] | null {
  const fx = (lon - m.lon0) / m.step;
  const fy = (lat - m.lat0) / m.step;
  if (fx < 0 || fy < 0 || fx > m.nlon - 1 || fy > m.nlat - 1) return null;
  const ft = Math.min(Math.max(hour, 0), hours - 1);
  const ix = Math.min(Math.floor(fx), m.nlon - 2);
  const iy = Math.min(Math.floor(fy), m.nlat - 2);
  const it = Math.min(Math.floor(ft), hours - 2);
  const ax = fx - ix;
  const ay = fy - iy;
  const at = ft - it;
  const at0 = (t: number, y: number, x: number, c: number) => wind[((t * m.nlat + y) * m.nlon + x) * 2 + c];
  const out: [number, number] = [0, 0];
  for (let c = 0; c < 2; c++) {
    let v = 0;
    for (const [dt, wt] of [[0, 1 - at], [1, at]] as const) {
      const t = it + dt;
      const south = (1 - ax) * at0(t, iy, ix, c) + ax * at0(t, iy, ix + 1, c);
      const north = (1 - ax) * at0(t, iy + 1, ix, c) + ax * at0(t, iy + 1, ix + 1, c);
      v += wt * ((1 - ay) * south + ay * north);
    }
    out[c] = v * m.scale;
  }
  return out;
}

// Direction the wind blows from, in degrees clockwise from north, and its 16-point name.
export function windFrom(u: number, v: number): { deg: number; name: string } {
  const deg = (Math.atan2(-u, -v) * 180) / Math.PI;
  const d = (deg + 360) % 360;
  const names = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
  return { deg: d, name: names[Math.round(d / 22.5) % 16] };
}
