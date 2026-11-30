// Files written by pipeline/export/web.py for the Analysis view.
import { loadJson } from "../data";

export type RasterEntry = {
  file: string;
  bounds: [number, number, number, number];
  unit: string;
  vmax: number;
  legend: { value: number; color: string }[];
};

export type MoranRow = { season: number; cells: number; moran_i: number; expected_i: number; z: number; p_sim: number; hot_cells: number; cold_cells: number };
export type EllipseRow = { season: number; fires: number; major_km: number; minor_km: number; rotation_deg: number; area_km2: number; shift_km: number; shift_bearing_deg: number };
export type ClusterRow = { season: number; fires: number; clustered: number; noise_share: number; clusters: number };
export type CvRow = { season: number; target: string; method: string; stations: number; rmse: number; mae: number; bias: number };
export type Surface = { date: string; stations: number; variogram: string; psill: number; range_km: number; nugget: number; network_mean: number };

export type AnalysisSummary = {
  seasons: number[];
  fires: Record<string, number>;
  fires_by_state: Record<string, Record<string, number>>;
  fire_funnel: Record<string, { raw: number; kept: number }>;
  kde: { bandwidth_km: number; cell_km: number };
  clusters: ClusterRow[];
  moran: MoranRow[];
  ellipses: EllipseRow[];
  zonal: { jenks_breaks_per_1000km2_crop: number[]; top_districts: { season: number; district: string; fires: number }[] };
  interpolation: { cv: CvRow[]; surfaces: Record<string, Surface> };
  lag: { table: LagRow[] };
};

export type LagRow = { fire: string; target: string; detrended: boolean; stratum: string; group: string; peak_lag_h: number; peak_r: number; peak_lag_lo: number; peak_lag_hi: number; n_pairs: number };

export type RingDay = { acq_date: string; ring_50: number; ring_100: number; ring_200: number; ring_300: number };

export type AnalysisData = {
  summary: AnalysisSummary;
  rasters: Record<string, RasterEntry>;
  rings: Record<string, RingDay[]>;
  districts: GeoJSON.FeatureCollection;
  ellipses: GeoJSON.FeatureCollection;
  centres: GeoJSON.FeatureCollection;
  path: GeoJSON.FeatureCollection;
  stations: GeoJSON.FeatureCollection;
};

export type SeasonData = { hot: GeoJSON.FeatureCollection; clusters: GeoJSON.FeatureCollection };

const fc = (path: string) => loadJson<GeoJSON.FeatureCollection>(`analysis/${path}`);

export async function loadAnalysis(): Promise<AnalysisData> {
  const [summary, rasters, rings, districts, ellipses, centres, path, stations] = await Promise.all([
    loadJson<AnalysisSummary>("analysis/summary.json"),
    loadJson<Record<string, RasterEntry>>("analysis/rasters.json"),
    loadJson<Record<string, RingDay[]>>("analysis/ring_daily.json"),
    fc("districts_fires.geojson"),
    fc("ellipses.geojson"),
    fc("centres.geojson"),
    fc("centre_path.geojson"),
    fc("pm_stations.geojson"),
  ]);
  return { summary, rasters, rings, districts, ellipses, centres, path, stations };
}

export async function loadAnalysisSeason(season: number): Promise<SeasonData> {
  const [hot, clusters] = await Promise.all([fc(`hotspots_${season}.geojson`), fc(`clusters_${season}.geojson`)]);
  return { hot, clusters };
}

// PM2.5 surfaces exist only for seasons with a station network (2025 and the live 2026).
export type PmChoice = { season: number; target: "season" | "peak"; method: "idw" | "kriging" | "kriging_sd" };

export const pmKey = (c: PmChoice) => `pm_${c.season}_${c.target}_${c.method}`;

export function pmSeasons(rasters: Record<string, RasterEntry>): number[] {
  return [...new Set(Object.keys(rasters).filter((k) => k.startsWith("pm_")).map((k) => Number(k.split("_")[1])))].sort();
}
