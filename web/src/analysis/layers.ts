import { BitmapLayer, GeoJsonLayer, PathLayer, PolygonLayer, ScatterplotLayer } from "@deck.gl/layers";
import { ClipExtension } from "@deck.gl/extensions";
import type { Layer, PickingInfo } from "@deck.gl/core";
import { dataUrl } from "../data";
import { GI_COLORS, JENKS_COLORS, SEASON_COLORS, changeColor, hexToRgba, rampColor } from "../colors";
import { pmKey, type AnalysisData, type PmChoice, type SeasonData } from "./load";

export type AnalysisOptions = {
  season: number;
  compare: number | null; // second season for the swipe, drawn east of swipeLng
  swipeLng: number;
  pm: PmChoice;
  opacity: Record<string, number>;
};

type Props = GeoJSON.GeoJsonProperties & Record<string, number | string | null>;

const clip = new ClipExtension();
const WORLD_W = -180;
const WORLD_E = 180;

function bitmap(id: string, data: AnalysisData, key: string, opacity: number, extra: object = {}): Layer[] {
  const r = data.rasters[key];
  if (!r) return [];
  return [new BitmapLayer({ id, image: dataUrl(`analysis/${r.file}`), bounds: r.bounds, opacity, pickable: false, ...extra })];
}

// The layers that change with the season. With the swipe on, they are drawn twice and each
// copy is clipped to one side of the swipe line.
function seasonLayers(
  data: AnalysisData,
  season: number,
  sd: SeasonData | undefined,
  visible: Record<string, boolean>,
  opt: AnalysisOptions,
  side: "a" | "b",
  clipBounds: [number, number, number, number] | null,
): Layer[] {
  const extra = clipBounds ? { extensions: [clip], clipBounds, clipByInstance: false } : {};
  const op = (id: string) => opt.opacity[id] ?? 1;
  const layers: Layer[] = [];

  if (visible.anDistricts) {
    layers.push(
      new GeoJsonLayer({
        id: `an-districts-${side}`,
        data: data.districts,
        filled: true,
        stroked: true,
        getFillColor: (f: GeoJSON.Feature) => {
          const c = Number((f.properties as Props)[`jenks_class_${season}`]);
          return c > 0 ? hexToRgba(JENKS_COLORS[c - 1], 200) : [200, 200, 200, 60];
        },
        getLineColor: [90, 90, 90, 160],
        lineWidthUnits: "pixels",
        getLineWidth: 0.7,
        opacity: op("anDistricts"),
        pickable: true,
        updateTriggers: { getFillColor: season },
        ...extra,
      }),
    );
  }
  if (visible.anKde) layers.push(...bitmap(`an-kde-${side}`, data, `kde_${season}`, op("anKde"), extra));
  if (visible.anHot && sd) {
    layers.push(
      new GeoJsonLayer({
        id: `an-hot-${side}`,
        data: sd.hot,
        filled: true,
        stroked: false,
        getFillColor: (f: GeoJSON.Feature) => {
          const c = Number((f.properties as Props).gi_class);
          return c === 0 ? [0, 0, 0, 0] : hexToRgba(GI_COLORS[c], 200);
        },
        opacity: op("anHot"),
        pickable: true,
        ...extra,
      }),
    );
  }
  if (visible.anClusters && sd) {
    layers.push(
      new GeoJsonLayer({
        id: `an-clusters-${side}`,
        data: sd.clusters,
        filled: true,
        stroked: true,
        getFillColor: [123, 50, 148, 110],
        getLineColor: [123, 50, 148, 255],
        lineWidthUnits: "pixels",
        getLineWidth: 1.2,
        // hulls are a few km across: keep them visible when zoomed out
        lineWidthMinPixels: 1,
        pickable: true,
        ...extra,
      }),
    );
  }
  return layers;
}

// Arrowhead at the end of each centre-shift line, sized in degrees (about 4 km).
export function arrowHead(path: [number, number][], size = 0.04): [number, number][] {
  const [x1, y1] = path[path.length - 2];
  const [x2, y2] = path[path.length - 1];
  const a = Math.atan2(y2 - y1, x2 - x1);
  const side = (da: number): [number, number] => [x2 - size * Math.cos(a + da), y2 - size * Math.sin(a + da)];
  return [[x2, y2], side(0.45), side(-0.45), [x2, y2]];
}

export function buildAnalysisLayers(
  data: AnalysisData,
  seasons: Record<number, SeasonData>,
  visible: Record<string, boolean>,
  opt: AnalysisOptions,
): Layer[] {
  const layers: Layer[] = [];
  const op = (id: string) => opt.opacity[id] ?? 1;

  if (visible.anChange) {
    layers.push(
      new GeoJsonLayer({
        id: "an-change",
        data: data.districts,
        filled: true,
        stroked: true,
        getFillColor: (f: GeoJSON.Feature) => hexToRgba(changeColor(Number((f.properties as Props).density_change)), 210),
        getLineColor: [90, 90, 90, 160],
        lineWidthUnits: "pixels",
        getLineWidth: 0.7,
        opacity: op("anChange"),
        pickable: true,
      }),
    );
  }
  if (visible.anKdeDiff) layers.push(...bitmap("an-kdediff", data, "kde_diff_2025_2023", op("anKdeDiff")));

  if (opt.compare !== null) {
    layers.push(...seasonLayers(data, opt.season, seasons[opt.season], visible, opt, "a", [WORLD_W, -90, opt.swipeLng, 90]));
    layers.push(...seasonLayers(data, opt.compare, seasons[opt.compare], visible, opt, "b", [opt.swipeLng, -90, WORLD_E, 90]));
  } else {
    layers.push(...seasonLayers(data, opt.season, seasons[opt.season], visible, opt, "a", null));
  }

  if (visible.anPm) layers.push(...bitmap("an-pm", data, pmKey(opt.pm), op("anPm")));
  if (visible.anStations) {
    const value = data.rasters[pmKey({ ...opt.pm, method: "kriging" })] ?? data.rasters[pmKey({ ...opt.pm, method: "idw" })];
    const vmax = value?.vmax ?? 300;
    layers.push(
      new ScatterplotLayer<GeoJSON.Feature>({
        id: "an-stations",
        data: data.stations.features.filter((f) => f.properties?.season === opt.pm.season && f.properties?.surface === opt.pm.target),
        getPosition: (f) => (f.geometry as GeoJSON.Point).coordinates as [number, number],
        getFillColor: (f) => rampColor(Number(f.properties?.pm25), vmax, 255),
        getLineColor: [30, 30, 30, 255],
        stroked: true,
        lineWidthUnits: "pixels",
        getLineWidth: 1,
        getRadius: 5,
        radiusUnits: "pixels",
        pickable: true,
        updateTriggers: { getFillColor: vmax },
      }),
    );
  }

  if (visible.anEllipses) {
    const color = (f: GeoJSON.Feature) => hexToRgba(SEASON_COLORS[Number(f.properties?.season)] ?? "#888888", 255);
    layers.push(
      new GeoJsonLayer({
        id: "an-ellipses",
        data: data.ellipses,
        filled: true,
        stroked: true,
        getFillColor: [0, 0, 0, 0],
        getLineColor: color,
        lineWidthUnits: "pixels",
        getLineWidth: (f: GeoJSON.Feature) => (f.properties?.season === opt.season ? 3 : 1.5),
        pickable: true,
        updateTriggers: { getLineWidth: opt.season },
      }),
      new ScatterplotLayer<GeoJSON.Feature>({
        id: "an-centres",
        data: data.centres.features,
        getPosition: (f) => (f.geometry as GeoJSON.Point).coordinates as [number, number],
        getFillColor: color,
        getLineColor: [20, 20, 20, 255],
        stroked: true,
        lineWidthUnits: "pixels",
        getLineWidth: 1,
        getRadius: 5,
        radiusUnits: "pixels",
        pickable: true,
      }),
    );
    const paths = data.path.features.map((f) => (f.geometry as GeoJSON.LineString).coordinates as [number, number][]);
    layers.push(
      new PathLayer<[number, number][]>({
        id: "an-shift",
        data: paths,
        getPath: (p) => p,
        getColor: [31, 35, 41, 255],
        getWidth: 2,
        widthUnits: "pixels",
      }),
      new PolygonLayer<[number, number][]>({
        id: "an-shift-head",
        data: paths.filter((p) => p.length > 1),
        getPolygon: (p) => arrowHead(p),
        getFillColor: [31, 35, 41, 255],
        stroked: false,
      }),
    );
  }
  return layers;
}

const n = (v: unknown, digits = 0) => (v === null || v === undefined ? "n/a" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: digits }));

// Attribute lines for the hover tooltip and the click popup.
export function analysisTooltip(info: PickingInfo, opt: AnalysisOptions): string | null {
  const p = (info.object as GeoJSON.Feature | undefined)?.properties as Props | undefined;
  const id = info.layer?.id ?? "";
  if (!p) return null;
  const side = id.endsWith("-b") && opt.compare !== null ? opt.compare : opt.season;
  if (id.startsWith("an-districts")) {
    return `${p.district}, ${p.state}\n${side}: ${n(p[`fires_${side}`])} fires, ${n(p[`fires_per_1000km2_crop_${side}`], 1)} per 1000 km² cropland\nNatural-breaks class ${p[`jenks_class_${side}`]}`;
  }
  if (id === "an-change") {
    const pct = p.fires_change_pct === null ? "" : ` (${n(p.fires_change_pct, 1)}%)`;
    return `${p.district}, ${p.state}\nFires 2025 − 2023: ${n(p.fires_change)}${pct}\nPer 1000 km² cropland: ${n(p.density_change, 1)}`;
  }
  if (id.startsWith("an-hot")) {
    const c = Number(p.gi_class);
    const label = c === 0 ? "Not significant" : `${c > 0 ? "Hot" : "Cold"} spot, ${{ 1: 90, 2: 95, 3: 99 }[Math.abs(c)]}% confidence`;
    return `0.1° cell ${p.cell_id}, ${side}\n${label}\nGi* z = ${n(p.gi_z, 2)}, p = ${n(p.gi_p, 4)}\n${n(p.fires)} fires`;
  }
  if (id.startsWith("an-clusters")) {
    return `DBSCAN cluster, ${p.date}\n${p.n_fires} fires, ${n(p.frp_sum, 1)} MW\nHull ${n(p.area_km2, 1)} km²`;
  }
  if (id === "an-ellipses" || id === "an-centres") {
    const shift = Number(p.shift_km) > 0 ? `\nCentre moved ${n(p.shift_km, 1)} km towards ${n(p.shift_bearing_deg)}°` : "";
    const axes = p.major_km ? `\nSD ellipse ${n(p.major_km, 1)} × ${n(p.minor_km, 1)} km, ${n(p.area_km2)} km²` : "";
    return `Season ${p.season}: ${n(p.fires)} fires${axes}${shift}`;
  }
  if (id === "an-stations") {
    return `${p.name}\nPM2.5 ${n(p.pm25, 1)} µg/m³ (${p.surface === "peak" ? "peak day" : "season mean"}, ${p.hours} h)`;
  }
  return null;
}
