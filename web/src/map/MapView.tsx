import { useEffect, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { MapboxOverlay } from "@deck.gl/mapbox";
import type { Layer, PickingInfo } from "@deck.gl/core";
import { BASEMAP_STYLE, DATA_ATTRIBUTION, INITIAL_VIEW, type Theme } from "./basemap";

// Let Vite bundle MapLibre's module worker so its URL is valid in dev and in the build.
maplibregl.setWorkerUrl(workerUrl);

type Props = {
  theme: Theme;
  layers: Layer[];
  getTooltip?: (info: PickingInfo) => string | null;
  onMap?: (map: maplibregl.Map | null) => void;
  // HTML for the popup at a clicked point, given whatever deck.gl layer object lies under it
  getPopup?: (lng: number, lat: number, info: PickingInfo | null) => string;
  children?: React.ReactNode;
};

// MapLibre draws the basemap, scale bar, compass and attribution; deck.gl draws
// the data layers on top through MapboxOverlay, which MapLibre accepts as a control.
export default function MapView({ theme, layers, getTooltip, onMap, getPopup, children }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const overlay = useRef<MapboxOverlay | null>(null);
  const popupFn = useRef(getPopup);
  popupFn.current = getPopup;
  const [cursor, setCursor] = useState<{ lng: number; lat: number } | null>(null);

  useEffect(() => {
    if (!container.current) return;
    const m = new maplibregl.Map({
      container: container.current,
      style: BASEMAP_STYLE[theme],
      center: INITIAL_VIEW.center,
      zoom: INITIAL_VIEW.zoom,
      attributionControl: false,
    });
    m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    m.addControl(new maplibregl.ScaleControl({ maxWidth: 140, unit: "metric" }), "bottom-right");
    m.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: DATA_ATTRIBUTION }), "bottom-right");
    m.on("mousemove", (e: maplibregl.MapMouseEvent) => setCursor({ lng: e.lngLat.lng, lat: e.lngLat.lat }));
    m.on("mouseout", () => setCursor(null));
    const o = new MapboxOverlay({ interleaved: false, layers: [] });
    m.addControl(o);
    const popup = new maplibregl.Popup({ maxWidth: "280px", className: "map-popup" });
    m.on("click", (e: maplibregl.MapMouseEvent) => {
      if (!popupFn.current) return;
      const info = o.pickObject({ x: e.point.x, y: e.point.y, radius: 4 });
      popup.setLngLat(e.lngLat).setHTML(popupFn.current(e.lngLat.lng, e.lngLat.lat, info)).addTo(m);
    });
    map.current = m;
    overlay.current = o;
    onMap?.(m);
    return () => {
      onMap?.(null);
      m.remove();
      map.current = null;
      overlay.current = null;
    };
    // The map is created once; theme changes swap the style below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    map.current?.setStyle(BASEMAP_STYLE[theme]);
  }, [theme]);

  useEffect(() => {
    overlay.current?.setProps({ layers, getTooltip: getTooltip ?? undefined });
  }, [layers, getTooltip]);

  return (
    <div className="map-wrap">
      <div ref={container} className="map" aria-label="Map of Punjab, Haryana and Delhi" />
      {children}
      <div className="coords" aria-live="off">
        {cursor ? `${cursor.lat.toFixed(4)}° N, ${cursor.lng.toFixed(4)}° E` : "WGS 84 · Web Mercator"}
      </div>
    </div>
  );
}
