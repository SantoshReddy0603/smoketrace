import { BitmapLayer, PathLayer, ScatterplotLayer } from "@deck.gl/layers";
import { COORDINATE_SYSTEM, type Layer, type PickingInfo } from "@deck.gl/core";
import type { Interp, LiveFires, LiveWind, SmokePath, Station } from "../api";
import { hexToRgba, rampColor } from "../colors";
import { frpColor } from "../replay/layers";
import { TRIP_HIT, TRIP_MISS, type LegendItem } from "../state/layers";
import type { WindMeta } from "../replay/types";
import type { LiveState } from "./useLive";

type FireRow = LiveFires["rows"][number];

// Fixed top of the PM2.5 colour ramp, so colours mean the same from day to day.
export const LIVE_PM_MAX = 300;
const WIND_SCALE = 0.25; // m/s per int8 step, as in the replay files

// Turn the API wind frames (rows north to south) into the int8 layout the replay
// particles read: hour, then latitude from the south, then longitude, then u and v.
export function windGrid(w: LiveWind): { wind: Int8Array; meta: WindMeta; hours: number } {
  const nlat = w.lats.length;
  const nlon = w.lons.length;
  const hours = Math.max(w.frames.length, 1);
  const wind = new Int8Array(hours * nlat * nlon * 2);
  const q = (x: number) => Math.max(-127, Math.min(127, Math.round(x / WIND_SCALE)));
  w.frames.forEach((f, t) => {
    for (let r = 0; r < nlat; r++) {
      const y = nlat - 1 - r;
      for (let x = 0; x < nlon; x++) {
        const k = ((t * nlat + y) * nlon + x) * 2;
        wind[k] = q(f.u[r][x]);
        wind[k + 1] = q(f.v[r][x]);
      }
    }
  });
  const step = nlon > 1 ? w.lons[1] - w.lons[0] : 0.5;
  return { wind, meta: { lat0: Math.min(...w.lats), lon0: w.lons[0], step, nlat, nlon, scale: WIND_SCALE }, hours };
}

// Paint the kriged grid into a small canvas, one pixel per 0.01° cell.
export function surfaceImage(interp: Interp, vmax = LIVE_PM_MAX): HTMLCanvasElement {
  const [rows, cols] = interp.shape;
  const canvas = document.createElement("canvas");
  canvas.width = cols;
  canvas.height = rows;
  const ctx = canvas.getContext("2d")!;
  const img = ctx.createImageData(cols, rows);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const color = rampColor(interp.values[r][c], vmax, 190);
      img.data.set(color, (r * cols + c) * 4);
    }
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

export function buildLiveLayers(
  live: LiveState,
  surface: HTMLCanvasElement | null,
  visible: Record<string, boolean>,
  opacity: Record<string, number>,
): Layer[] {
  const layers: Layer[] = [];
  if (visible.liveSurface && live.interp && surface) {
    layers.push(
      new BitmapLayer({
        id: "live-surface",
        image: surface,
        bounds: live.interp.bounds,
        // the grid is regular in lon/lat, not in Web Mercator
        _imageCoordinateSystem: COORDINATE_SYSTEM.LNGLAT,
        opacity: opacity.liveSurface ?? 1,
      }),
    );
  }
  if (visible.liveSmoke && live.smoke) {
    // misses first, so the paths that reach Delhi are drawn on top
    const paths = [...live.smoke.paths].sort((a, b) => Number(a.hit) - Number(b.hit));
    layers.push(
      new PathLayer<SmokePath>({
        id: "live-smoke",
        data: paths,
        getPath: (p) => p.path,
        getColor: (p) => hexToRgba(p.hit ? TRIP_HIT : TRIP_MISS, p.hit ? 230 : 110),
        getWidth: (p) => (p.hit ? 2.5 : 1.2),
        widthUnits: "pixels",
        capRounded: true,
        jointRounded: true,
        pickable: true,
      }),
    );
  }
  if (visible.liveFires && live.fires) {
    layers.push(
      new ScatterplotLayer<FireRow>({
        id: "live-fires",
        data: live.fires.rows,
        getPosition: (r) => [r[0], r[1]],
        getFillColor: (r) => frpColor(r[2]),
        getRadius: (r) => 2 + Math.sqrt(r[2]) * 0.6,
        radiusUnits: "pixels",
        radiusMaxPixels: 12,
        pickable: true,
      }),
    );
  }
  if (visible.liveStations && live.interp) {
    layers.push(
      new ScatterplotLayer<Station>({
        id: "live-stations",
        data: live.interp.stations,
        getPosition: (s) => [s.lon, s.lat],
        getFillColor: (s) => rampColor(s.pm25, LIVE_PM_MAX, 255),
        getLineColor: [30, 30, 30, 255],
        stroked: true,
        lineWidthUnits: "pixels",
        getLineWidth: 1,
        getRadius: 5,
        radiusUnits: "pixels",
        pickable: true,
      }),
    );
  }
  return layers;
}

const ist = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });

export function liveTooltip(info: PickingInfo): string | null {
  const id = info.layer?.id;
  if (!info.object) return null;
  if (id === "live-fires") {
    const r = info.object as FireRow;
    return `Fire ${ist(r[4])} IST\nFRP ${r[2]} MW, ${r[3].toUpperCase()}`;
  }
  if (id === "live-stations") {
    const s = info.object as Station;
    return `${s.station}\nPM2.5 ${s.pm25.toFixed(0)} µg/m³\nUpdated ${ist(s.last_update_utc.replace(" ", "T"))} IST`;
  }
  if (id === "live-smoke") {
    const p = info.object as SmokePath;
    const reach = p.hit && p.hours_to_delhi !== null ? `reaches 50 km of Delhi in ${p.hours_to_delhi} h` : "does not reach Delhi in 48 h";
    return `Smoke released ${ist(p.release_utc)} IST\n${p.frp.toFixed(0)} MW, ${reach}`;
  }
  return null;
}

// Five stops of the PM2.5 ramp, shared by the surface and the station dots.
const pmStops = [0, 75, 150, 225, LIVE_PM_MAX].map((v, i, all) => {
  const [r, g, b] = rampColor(v, LIVE_PM_MAX, 255);
  return { label: `${v}${i === all.length - 1 ? "+ µg/m³" : ""}`, color: `rgb(${r}, ${g}, ${b})`, shape: "fill" as const };
});

export const LIVE_LEGENDS: Record<string, LegendItem[]> = {
  liveSurface: pmStops,
  liveStations: [{ label: "Latest PM2.5 at the station, same colours", color: pmStops[3].color, shape: "dot" }],
};
