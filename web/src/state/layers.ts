// The layer catalogue: what the layer panel lists and what the legend draws.
import { CHANGE_BREAKS, CHANGE_COLORS, GI_COLORS, SEASON_COLORS } from "../colors";

export type Mode = "live" | "replay" | "analysis" | "forecast" | "methods";

export const MODES: { id: Mode; label: string }[] = [
  { id: "live", label: "Live" },
  { id: "replay", label: "Replay" },
  { id: "analysis", label: "Analysis" },
  { id: "forecast", label: "Forecast" },
  { id: "methods", label: "Methods" },
];

export type LegendItem = { label: string; color: string; shape: "fill" | "line" | "dot" };

export type LayerDef = {
  id: string;
  label: string;
  group: string;
  file: string;
  modes: Mode[];
  defaultOn: boolean;
  legend: LegendItem[];
  opacity?: boolean; // offer an opacity slider
};

export const RING_COLORS: Record<number, string> = {
  50: "#b2182b",
  100: "#d6604d",
  200: "#f4a582",
  300: "#92a8c4",
};

const ALL: Mode[] = ["live", "replay", "analysis", "forecast", "methods"];

export const FRP_COLORS = ["#fed976", "#fd8d3c", "#e31a1c", "#800026"];
export const FRP_BREAKS = [10, 50, 200];
// Daily FRP per 0.1° cell: roughly the 50th, 90th and 99th percentiles over 2023-25.
export const CELL_BREAKS = [5, 20, 60];
export const TRIP_HIT = "#d7301f";
export const TRIP_MISS = "#8c96a3";
export const BACK_COLOR = "#2b8cbe";

const frpLegend = (breaks: number[], unit: string): LegendItem[] =>
  FRP_COLORS.map((color, i) => ({
    label: i === 0 ? `< ${breaks[0]} ${unit}` : i === FRP_COLORS.length - 1 ? `>= ${breaks[i - 1]} ${unit}` : `${breaks[i - 1]}-${breaks[i]} ${unit}`,
    color,
    shape: "fill" as const,
  }));

const REPLAY_LAYERS: LayerDef[] = [
  {
    id: "replayFires",
    label: "Fires, last 24 h",
    group: "Season replay",
    file: "replay/",
    modes: ["replay"],
    defaultOn: true,
    legend: frpLegend(FRP_BREAKS, "MW").map((i) => ({ ...i, shape: "dot" as const })),
  },
  {
    id: "replayGrid",
    label: "Fire grid, 0.1° daily FRP",
    group: "Season replay",
    file: "replay/",
    modes: ["replay"],
    defaultOn: false,
    legend: frpLegend(CELL_BREAKS, "MW per day"),
  },
  {
    id: "replayWind",
    label: "Wind at 100 m",
    group: "Season replay",
    file: "replay/",
    modes: ["replay"],
    defaultOn: true,
    legend: [{ label: "Particles move with the wind", color: "#5b6470", shape: "line" }],
  },
  {
    id: "replayTrips",
    label: "Smoke paths",
    group: "Season replay",
    file: "replay/",
    modes: ["replay"],
    defaultOn: true,
    legend: [
      { label: "Reaches 50 km of Delhi", color: TRIP_HIT, shape: "line" },
      { label: "Misses (largest seeds)", color: TRIP_MISS, shape: "line" },
    ],
  },
  {
    id: "replayBack",
    label: "Back trajectory from Delhi",
    group: "Season replay",
    file: "replay/",
    modes: ["replay"],
    defaultOn: false,
    legend: [{ label: "Air reaching Delhi, 48 h back", color: BACK_COLOR, shape: "line" }],
  },
];

// Live layers come from the API, not from exported files.
const LIVE_LAYERS: LayerDef[] = [
  {
    id: "liveSurface",
    label: "PM2.5 surface, kriged now",
    group: "Live",
    file: "api:/interp",
    modes: ["live"],
    defaultOn: true,
    legend: [],
    opacity: true,
  },
  {
    id: "liveStations",
    label: "Air quality stations",
    group: "Live",
    file: "api:/live/stations",
    modes: ["live"],
    defaultOn: true,
    legend: [],
  },
  {
    id: "liveFires",
    label: "Fires, last 24 h (NRT)",
    group: "Live",
    file: "api:/live/fires",
    modes: ["live"],
    defaultOn: true,
    legend: frpLegend(FRP_BREAKS, "MW").map((i) => ({ ...i, shape: "dot" as const })),
  },
  {
    id: "liveWind",
    label: "Wind at 100 m, now",
    group: "Live",
    file: "api:/live/wind",
    modes: ["live"],
    defaultOn: true,
    legend: [{ label: "Particles move with the forecast wind", color: "#5b6470", shape: "line" }],
  },
  {
    id: "liveSmoke",
    label: "Smoke paths, next 48 h",
    group: "Live",
    file: "api:/live/smoke",
    modes: ["live"],
    defaultOn: true,
    legend: [
      { label: "Reaches 50 km of Delhi", color: TRIP_HIT, shape: "line" },
      { label: "Misses Delhi", color: TRIP_MISS, shape: "line" },
    ],
  },
];

const giLegend: LegendItem[] = [3, 2, 1, -1, -2, -3].map((c) => ({
  label: `${c > 0 ? "Hot" : "Cold"} spot, ${{ 1: 90, 2: 95, 3: 99 }[Math.abs(c)]}%`,
  color: GI_COLORS[c],
  shape: "fill",
}));

const ANALYSIS_LAYERS: LayerDef[] = [
  {
    id: "anKde",
    label: "Kernel density of fires",
    group: "Fire patterns",
    file: "analysis/rasters.json",
    modes: ["analysis"],
    defaultOn: true,
    legend: [],
    opacity: true,
  },
  {
    id: "anHot",
    label: "Gi* hot and cold spots",
    group: "Fire patterns",
    file: "analysis/",
    modes: ["analysis"],
    defaultOn: false,
    legend: giLegend,
    opacity: true,
  },
  {
    id: "anClusters",
    label: "DBSCAN daily clusters",
    group: "Fire patterns",
    file: "analysis/",
    modes: ["analysis"],
    defaultOn: true,
    legend: [{ label: "Cluster hull (eps 2 km, 5 fires)", color: "#7b3294", shape: "fill" }],
  },
  {
    id: "anEllipses",
    label: "Mean centre and ellipse",
    group: "Fire patterns",
    file: "analysis/ellipses.geojson",
    modes: ["analysis"],
    defaultOn: true,
    legend: [
      ...Object.entries(SEASON_COLORS).map(([s, color]) => ({ label: `${s} ellipse (1 SD)`, color, shape: "line" as const })),
      { label: "Shift of the mean centre", color: "#1f2329", shape: "line" },
    ],
  },
  {
    id: "anDistricts",
    label: "Districts, fires per 1000 km² cropland",
    group: "Districts",
    file: "analysis/districts_fires.geojson",
    modes: ["analysis"],
    defaultOn: false,
    legend: [],
    opacity: true,
  },
  {
    id: "anChange",
    label: "District change, 2025 − 2023",
    group: "Change",
    file: "analysis/districts_fires.geojson",
    modes: ["analysis"],
    defaultOn: false,
    legend: CHANGE_COLORS.map((color, i) => ({
      label:
        i === 0 ? `< ${CHANGE_BREAKS[0]}` : i === CHANGE_COLORS.length - 1 ? `> +${CHANGE_BREAKS[i - 1]}` : `${CHANGE_BREAKS[i - 1]} to ${CHANGE_BREAKS[i]}`,
      color,
      shape: "fill" as const,
    })),
    opacity: true,
  },
  {
    id: "anKdeDiff",
    label: "Density change, 2025 − 2023",
    group: "Change",
    file: "analysis/kde_diff_2025_2023.png",
    modes: ["analysis"],
    defaultOn: false,
    legend: [],
    opacity: true,
  },
  {
    id: "anPm",
    label: "PM2.5 surface (IDW / kriging)",
    group: "Delhi PM2.5",
    file: "analysis/pm_stations.geojson",
    modes: ["analysis"],
    defaultOn: false,
    legend: [],
    opacity: true,
  },
  {
    id: "anStations",
    label: "Stations used",
    group: "Delhi PM2.5",
    file: "analysis/pm_stations.geojson",
    modes: ["analysis"],
    defaultOn: false,
    legend: [],
  },
];

export const LAYERS: LayerDef[] = [
  ...LIVE_LAYERS,
  ...REPLAY_LAYERS,
  ...ANALYSIS_LAYERS,
  {
    id: "rings",
    label: "Distance from Delhi",
    group: "Reference",
    file: "base/delhi_rings.geojson",
    modes: ALL,
    defaultOn: true,
    legend: Object.entries(RING_COLORS).map(([km, color], i, all) => ({
      label: `${i === 0 ? 0 : all[i - 1][0]}-${km} km`,
      color,
      shape: "line" as const,
    })),
  },
  {
    id: "districts",
    label: "Districts",
    group: "Boundaries",
    file: "base/districts.geojson",
    modes: ALL,
    defaultOn: false,
    legend: [{ label: "District boundary", color: "#8a8f98", shape: "line" }],
  },
  {
    id: "states",
    label: "Study states",
    group: "Boundaries",
    file: "base/states.geojson",
    modes: ALL,
    defaultOn: true,
    legend: [{ label: "Punjab, Haryana, Delhi, Chandigarh", color: "#4a5568", shape: "line" }],
  },
];

// A file ending in "/" names a folder: the layer is offered when anything under it was exported.
export function isExported(file: string, files: string[]): boolean {
  if (file.startsWith("api:")) return true;
  return file.endsWith("/") ? files.some((f) => f.startsWith(file)) : files.includes(file);
}

export function availableLayers(mode: Mode, files: string[]): LayerDef[] {
  return LAYERS.filter((layer) => layer.modes.includes(mode) && isExported(layer.file, files));
}

export function defaultVisibility(): Record<string, boolean> {
  return Object.fromEntries(LAYERS.map((layer) => [layer.id, layer.defaultOn]));
}
