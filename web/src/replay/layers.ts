import { PathLayer, PolygonLayer, ScatterplotLayer } from "@deck.gl/layers";
import { TripsLayer } from "@deck.gl/geo-layers";
import { DataFilterExtension, type DataFilterExtensionProps } from "@deck.gl/extensions";
import type { Layer, PickingInfo } from "@deck.gl/core";
import { hexToRgba } from "../layers/base";
import { BACK_COLOR, CELL_BREAKS, FRP_BREAKS, FRP_COLORS, TRIP_HIT, TRIP_MISS } from "../state/layers";
import type { BackPath, Cell, Fire, ReplayData, Trip } from "./types";

const FIRE_WINDOW_H = 24;
const TRAIL_H = 12;
const filter = new DataFilterExtension({ filterSize: 1 });
const NONE: never[] = [];

export function frpColor(frp: number, alpha = 220, breaks = FRP_BREAKS): [number, number, number, number] {
  const i = breaks.findIndex((b) => frp < b);
  return hexToRgba(FRP_COLORS[i === -1 ? FRP_COLORS.length - 1 : i], alpha);
}

export function buildReplayLayers(d: ReplayData, hour: number, visible: Record<string, boolean>): Layer[] {
  const layers: Layer[] = [];
  const day = Math.floor(hour / 24);

  if (visible.replayGrid) {
    layers.push(
      new PolygonLayer<Cell>({
        id: "replay-grid",
        data: d.cellsByDay.get(day) ?? NONE,
        getPolygon: (c) => c.polygon,
        getFillColor: (c) => frpColor(c.frp, 170, CELL_BREAKS),
        stroked: false,
        pickable: true,
      }),
    );
  }
  if (visible.replayBack) {
    const release = Math.floor(hour / 3) * 3;
    layers.push(
      new PathLayer<BackPath>({
        id: "replay-back",
        data: d.backByRelease.get(release) ?? NONE,
        getPath: (b) => b.path,
        getColor: hexToRgba(BACK_COLOR, 230),
        getWidth: 3,
        widthUnits: "pixels",
      }),
    );
  }
  if (visible.replayTrips) {
    layers.push(
      new TripsLayer<Trip>({
        id: "replay-trips",
        data: d.trips,
        getPath: (t) => t.path,
        getTimestamps: (t) => t.timestamps,
        getColor: (t) => hexToRgba(t.hit ? TRIP_HIT : TRIP_MISS, t.hit ? 240 : 140),
        getWidth: (t) => (t.hit ? 2.5 : 1.2),
        widthUnits: "pixels",
        currentTime: hour,
        trailLength: TRAIL_H,
        fadeTrail: true,
        capRounded: true,
        jointRounded: true,
      }),
    );
  }
  if (visible.replayFires) {
    layers.push(
      new ScatterplotLayer<Fire, DataFilterExtensionProps<Fire>>({
        id: "replay-fires",
        data: d.fires,
        getPosition: (f) => [f.lon, f.lat],
        getFillColor: (f) => frpColor(f.frp),
        getRadius: (f) => 2 + Math.sqrt(f.frp) * 0.5,
        radiusUnits: "pixels",
        radiusMaxPixels: 9,
        pickable: true,
        // Fires stay on the map for a day after detection and fade over the last half of it.
        getFilterValue: (f) => f.hour,
        filterRange: [hour - FIRE_WINDOW_H, hour],
        filterSoftRange: [hour - FIRE_WINDOW_H / 2, hour],
        extensions: [filter],
      }),
    );
  }
  return layers;
}

export function replayTooltip(info: PickingInfo, t0: Date): string | null {
  const obj = info.object as Partial<Fire & Cell> | undefined;
  if (!obj) return null;
  if (info.layer?.id === "replay-fires" && obj.hour !== undefined) {
    return `Fire ${formatHour(t0, obj.hour)}\nFRP ${obj.frp} MW`;
  }
  if (info.layer?.id === "replay-grid") {
    return `0.1° cell ${obj.cellId}\n${obj.fires} fires, ${obj.frp} MW that day`;
  }
  return null;
}

export function hourDate(t0: Date, hour: number): Date {
  return new Date(t0.getTime() + Math.floor(hour) * 3600_000);
}

// Replay times are shown in Indian Standard Time, the clock the PM2.5 readings are reported in.
export function formatHour(t0: Date, hour: number): string {
  return hourDate(t0, hour).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false,
  });
}
