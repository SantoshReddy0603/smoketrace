import { GeoJsonLayer } from "@deck.gl/layers";
import type { Layer, PickingInfo } from "@deck.gl/core";
import type { Theme } from "../map/basemap";
import { RING_COLORS } from "../state/layers";
import { hexToRgba, type RGBA } from "../colors";

export { hexToRgba };

export type BaseData = Record<string, GeoJSON.FeatureCollection | undefined>;

export function buildBaseLayers(data: BaseData, visible: Record<string, boolean>, theme: Theme): Layer[] {
  const line: RGBA = theme === "dark" ? [210, 214, 220, 230] : [60, 66, 78, 230];
  const faint: RGBA = theme === "dark" ? [160, 166, 176, 120] : [120, 126, 136, 140];
  const layers: Layer[] = [];

  if (data.districts && visible.districts) {
    layers.push(
      new GeoJsonLayer({
        id: "districts",
        data: data.districts,
        stroked: true,
        filled: true,
        getFillColor: [0, 0, 0, 0],
        getLineColor: faint,
        lineWidthUnits: "pixels",
        getLineWidth: 0.8,
        pickable: true,
        autoHighlight: true,
        highlightColor: [240, 140, 43, 60],
      }),
    );
  }
  if (data.states && visible.states) {
    layers.push(
      new GeoJsonLayer({
        id: "states",
        data: data.states,
        stroked: true,
        filled: false,
        getLineColor: line,
        lineWidthUnits: "pixels",
        getLineWidth: 1.8,
      }),
    );
  }
  if (data.rings && visible.rings) {
    layers.push(
      new GeoJsonLayer({
        id: "rings",
        data: data.rings,
        stroked: true,
        filled: false,
        getLineColor: (f: GeoJSON.Feature) => hexToRgba(RING_COLORS[f.properties?.ring_km as number] ?? "#888888", 220),
        lineWidthUnits: "pixels",
        getLineWidth: 1.5,
      }),
    );
  }
  return layers;
}

export function baseTooltip(info: PickingInfo): string | null {
  const props = (info.object as GeoJSON.Feature | undefined)?.properties;
  if (!props) return null;
  if (info.layer?.id === "districts") return `${props.district}, ${props.state}\n${props.area_km2} km²`;
  return null;
}
