// Colour ramps shared by the map layers and their legends. All are colour-blind safe:
// inferno for amounts, ColorBrewer RdBu for signed values and Okabe-Ito for seasons.

export type RGBA = [number, number, number, number];

export function hexToRgba(hex: string, alpha = 255): RGBA {
  const n = parseInt(hex.replace("#", ""), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255, alpha];
}

// inferno reversed (light = low), the same stops the pipeline uses for its PNG rasters.
export const INFERNO = ["#fcffa4", "#f98c0a", "#ba3655", "#550f6d", "#000004"];

export function rampColor(value: number, vmax: number, alpha = 220, stops = INFERNO): RGBA {
  const t = Math.min(Math.max(value / vmax, 0), 1) * (stops.length - 1);
  const i = Math.min(Math.floor(t), stops.length - 2);
  const a = hexToRgba(stops[i]);
  const b = hexToRgba(stops[i + 1]);
  const f = t - i;
  return [0, 1, 2].map((k) => Math.round(a[k] + (b[k] - a[k]) * f)).concat(alpha) as RGBA;
}

// Gi* classes -3..3: cold or hot at 99, 95 and 90% confidence.
export const GI_COLORS: Record<number, string> = {
  3: "#b2182b",
  2: "#ef8a62",
  1: "#fddbc7",
  [-1]: "#d1e5f0",
  [-2]: "#67a9cf",
  [-3]: "#2166ac",
};

// District natural-breaks classes 1-5 (class 0 = no fires).
export const JENKS_COLORS = ["#ffffb2", "#fecc5c", "#fd8d3c", "#f03b20", "#bd0026"];

// Change in fires per 1000 km² of cropland, later season minus earlier.
export const CHANGE_BREAKS = [-800, -300, -50, 50];
export const CHANGE_COLORS = ["#2166ac", "#67a9cf", "#d1e5f0", "#f7f7f7", "#ef8a62"];

export function changeColor(value: number): string {
  const i = CHANGE_BREAKS.findIndex((b) => value < b);
  return CHANGE_COLORS[i === -1 ? CHANGE_COLORS.length - 1 : i];
}

export const SEASON_COLORS: Record<number, string> = {
  2023: "#e69f00",
  2024: "#56b4e9",
  2025: "#009e73",
  2026: "#cc79a7",
};
