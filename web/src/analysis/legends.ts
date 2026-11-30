// Legends that depend on the exported data (raster stops, natural breaks) or on the chosen season.
import type { LegendItem } from "../state/layers";
import { JENKS_COLORS } from "../colors";
import { pmKey, type AnalysisData, type PmChoice, type RasterEntry } from "./load";

const fmt = (v: number) => (Math.abs(v) >= 10 ? v.toFixed(0) : v.toFixed(2));

export function rasterLegend(r: RasterEntry | undefined, unit = r?.unit ?? ""): LegendItem[] {
  if (!r) return [{ label: "Not exported", color: "#cccccc", shape: "fill" }];
  return r.legend.map((s, i) => ({ label: `${fmt(s.value)}${i === r.legend.length - 1 ? ` ${unit}` : ""}`, color: s.color, shape: "fill" }));
}

export function jenksLegend(breaks: number[]): LegendItem[] {
  const items: LegendItem[] = breaks.map((b, i) => ({
    label: `${i === 0 ? 0 : breaks[i - 1].toFixed(0)}-${b.toFixed(0)}`,
    color: JENKS_COLORS[i],
    shape: "fill",
  }));
  return [...items, { label: "No fires", color: "#c8c8c8", shape: "fill" }];
}

const PM_LABEL = { idw: "IDW (p = 2)", kriging: "ordinary kriging", kriging_sd: "kriging standard error" };

export function analysisLegends(data: AnalysisData, season: number, pm: PmChoice): Record<string, LegendItem[]> {
  const value = data.rasters[pmKey({ ...pm, method: "kriging" })];
  return {
    anKde: rasterLegend(data.rasters[`kde_${season}`], "fires/km²"),
    anKdeDiff: rasterLegend(data.rasters.kde_diff_2025_2023, "fires/km²"),
    anDistricts: jenksLegend(data.summary.zonal.jenks_breaks_per_1000km2_crop),
    anPm: [
      { label: `${pm.season} ${pm.target === "peak" ? "peak day" : "season mean"}, ${PM_LABEL[pm.method]}`, color: "transparent", shape: "fill" },
      ...rasterLegend(data.rasters[pmKey(pm)], "µg/m³"),
    ],
    anStations: [{ label: "Station value, same colours as the surface", color: value?.legend[2]?.color ?? "#ba3655", shape: "dot" }],
  };
}
