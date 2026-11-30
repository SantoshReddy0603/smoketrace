import { loadBinary, loadJson } from "../data";
import type { BackPath, Cell, Fire, ReplayData, ReplayMeta, Series, Trip } from "./types";

type Flat = { cols: string[]; data: number[] };
type TrajFile = { step_h: number; trajectories: { r: number; f: number; hit: boolean; p: number[] }[] };
type BackFile = { every_h: number; trajectories: { r: number; p: number[] }[] };

export function pairs(flat: number[]): [number, number][] {
  const out: [number, number][] = [];
  for (let i = 0; i + 1 < flat.length; i += 2) out.push([flat[i], flat[i + 1]]);
  return out;
}

export function rows<T>(file: Flat, make: (r: number[]) => T): T[] {
  const n = file.cols.length;
  const out: T[] = [];
  for (let i = 0; i < file.data.length; i += n) out.push(make(file.data.slice(i, i + n)));
  return out;
}

// Square polygon of a 0.1 degree grid cell from its id (row * ncol + col, from the south-west).
export function cellPolygon(cellId: number, grid: ReplayMeta["grid"]): [number, number][] {
  const row = Math.floor(cellId / grid.ncol);
  const col = cellId % grid.ncol;
  const w = grid.lon0 + col * grid.step;
  const s = grid.lat0 + row * grid.step;
  return [[w, s], [w + grid.step, s], [w + grid.step, s + grid.step], [w, s + grid.step], [w, s]];
}

export async function loadSeason(season: number): Promise<ReplayData> {
  const dir = `replay/${season}`;
  const [meta, firesFile, gridFile, trajFile, backFile, series, wind] = await Promise.all([
    loadJson<ReplayMeta>(`${dir}/meta.json`),
    loadJson<Flat>(`${dir}/fires.json`),
    loadJson<Flat>(`${dir}/grid.json`),
    loadJson<TrajFile>(`${dir}/traj.json`),
    loadJson<BackFile>(`${dir}/back.json`),
    loadJson<Series>(`${dir}/series.json`),
    loadBinary(`${dir}/wind.bin`),
  ]);
  const fires = rows<Fire>(firesFile, ([hour, lon, lat, frp]) => ({ hour, lon, lat, frp }));
  const cellsByDay = new Map<number, Cell[]>();
  for (const c of rows(gridFile, ([day, cellId, n, frp]) => ({ day, cellId, fires: n, frp, polygon: cellPolygon(cellId, meta.grid) }))) {
    const list = cellsByDay.get(c.day) ?? [];
    list.push(c);
    cellsByDay.set(c.day, list);
  }
  const trips: Trip[] = trajFile.trajectories.map((t) => {
    const path = pairs(t.p);
    return { release: t.r, frp: t.f, hit: t.hit, path, timestamps: path.map((_, i) => t.r + i * trajFile.step_h) };
  });
  const backByRelease = new Map<number, BackPath[]>();
  for (const t of backFile.trajectories) backByRelease.set(t.r, [{ release: t.r, path: pairs(t.p) }]);
  return { meta, fires, cellsByDay, trips, backByRelease, series, wind: new Int8Array(wind) };
}
