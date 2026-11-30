// Shapes of the season replay files written by pipeline/export/replay.py.
// Every time is a whole hour counted from the season start (1 Oct 00:00 UTC).

export type WindMeta = { lat0: number; lon0: number; step: number; nlat: number; nlon: number; scale: number };

export type ReplayMeta = {
  season: number;
  t0: string;
  hours: number;
  fires: number;
  trajectories_hit: number;
  wind: WindMeta;
  grid: { lat0: number; lon0: number; step: number; ncol: number };
  delhi: [number, number];
  hit_radius_km: number;
};

export type Fire = { hour: number; lon: number; lat: number; frp: number };
export type Cell = { day: number; cellId: number; fires: number; frp: number; polygon: [number, number][] };
export type Trip = { release: number; frp: number; hit: boolean; path: [number, number][]; timestamps: number[] };
export type BackPath = { release: number; path: [number, number][] };
export type Series = { pm25: (number | null)[]; cams_pm25: (number | null)[]; ufi: (number | null)[] };

export type ReplayData = {
  meta: ReplayMeta;
  fires: Fire[];
  cellsByDay: Map<number, Cell[]>;
  trips: Trip[];
  backByRelease: Map<number, BackPath[]>;
  series: Series;
  wind: Int8Array;
};
