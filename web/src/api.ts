// Calls to the live API. Only the Live view and the live forecast card use it;
// everything else reads static files, so the site still works when it is down.

export const API_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

// A sleeping free-tier server can take most of a minute to wake up.
const TIMEOUT_MS = 60_000;

export async function getApi<T>(path: string): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, { signal: AbortSignal.timeout(TIMEOUT_MS) });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail ?? `HTTP ${res.status}`);
  }
  return res.json();
}

export type LiveSummary = {
  as_of: string;
  fires_24h?: number;
  frp_24h?: number;
  smoke_toward_delhi?: boolean;
  frp_reaching_delhi_48h?: number;
  pm_now?: number;
  pm_time_utc?: string;
  fires_error?: string;
  smoke_error?: string;
  pm_error?: string;
};

export type LiveFires = {
  as_of: string;
  columns: string[];
  rows: [number, number, number, string, string][];
  count_24h: Record<string, number>;
  frp_24h: number;
  latest_utc: string | null;
};

export type LiveWind = {
  lats: number[]; // north to south
  lons: number[];
  frames: { time_utc: string; u: number[][]; v: number[][] }[];
};

export type SmokePath = {
  seed_id: string;
  release_utc: string;
  frp: number;
  hit: boolean;
  hours_to_delhi: number | null;
  path: [number, number][];
};

export type LiveSmoke = { step_h: number; radius_km: number; paths: SmokePath[] };

export type Station = { station: string; city: string; lat: number; lon: number; pm25: number; last_update_utc: string };

export type Interp = {
  method: string;
  bounds: [number, number, number, number];
  shape: [number, number];
  step_deg: number;
  loocv: Record<string, { rmse: number; mae: number; bias: number }>;
  stations: Station[];
  values: number[][]; // north to south rows
  sd?: number[][];
  variogram?: { psill: number; range_km: number; nugget: number };
};

export type Horizon = {
  hours: number;
  window_utc: [string, string];
  persistence: number | null;
  cams: number | null;
  ufi_expected: number | null;
  met: number | null;
  met_fire: number | null;
};

export type LiveForecast = {
  issue_utc: string;
  pm_now: number;
  last_pm_utc: string;
  stale: boolean;
  horizons: Horizon[];
};
