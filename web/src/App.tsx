import { useEffect, useMemo, useState } from "react";
import MapView from "./map/MapView";
import type { Theme } from "./map/basemap";
import TopBar from "./panels/TopBar";
import LayerPanel from "./panels/LayerPanel";
import ModePanel from "./panels/ModePanel";
import { LAYERS, MODES, availableLayers, defaultVisibility, type LegendItem, type Mode } from "./state/layers";
import { loadJson, loadManifest, type Manifest } from "./data";
import { baseTooltip, buildBaseLayers, type BaseData } from "./layers/base";
import type * as maplibregl from "maplibre-gl";
import type { PickingInfo } from "@deck.gl/core";
import { loadSeason } from "./replay/load";
import { buildReplayLayers, replayTooltip } from "./replay/layers";
import { usePlayback } from "./replay/usePlayback";
import ReplayBar from "./replay/ReplayBar";
import ReplayReadout from "./replay/ReplayReadout";
import WindParticles from "./replay/WindParticles";
import { sampleWind } from "./replay/wind";
import type { ReplayData } from "./replay/types";
import { loadAnalysis, loadAnalysisSeason, type AnalysisData, type PmChoice, type SeasonData } from "./analysis/load";
import { analysisTooltip, buildAnalysisLayers, type AnalysisOptions } from "./analysis/layers";
import { analysisLegends } from "./analysis/legends";
import AnalysisPanel from "./analysis/AnalysisPanel";
import Swipe from "./analysis/Swipe";
import { useLive } from "./live/useLive";
import { LIVE_LEGENDS, buildLiveLayers, liveTooltip, surfaceImage, windGrid } from "./live/layers";
import LivePanel from "./live/LivePanel";
import ForecastPage from "./forecast/ForecastPage";
import MethodsPage from "./methods/MethodsPage";
import { popupHtml } from "./map/geo";

// The app opens on ?mode=analysis etc.; the replay on ?season=2024&day=30 (day 0 is 1 Oct).
const params = new URLSearchParams(window.location.search);
const startHour = Math.max(Number(params.get("day")) || 0, 0) * 24;
const startMode = (MODES.find((m) => m.id === params.get("mode"))?.id ?? "replay") as Mode;
const liveHour = { current: 0 }; // the live particles show the first forecast frame

function defaultSeason(seasons: number[]): number {
  const asked = Number(params.get("season"));
  if (seasons.includes(asked)) return asked;
  return seasons.length > 1 ? seasons[seasons.length - 2] : seasons[0];
}

function initialTheme(): Theme {
  try {
    return localStorage.getItem("theme") === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

export default function App() {
  const [mode, setMode] = useState<Mode>(startMode);
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const [visible, setVisible] = useState(defaultVisibility);
  const [opacity, setOpacity] = useState<Record<string, number>>({});
  const [manifest, setManifest] = useState<Manifest | null>(null);
  const [data, setData] = useState<BaseData>({});
  const [error, setError] = useState<string | null>(null);
  const [map, setMap] = useState<maplibregl.Map | null>(null);
  const [season, setSeason] = useState<number | null>(null);
  const [replay, setReplay] = useState<ReplayData | null>(null);
  const playback = usePlayback(replay?.meta.hours ?? 1, startHour);

  const [analysis, setAnalysis] = useState<AnalysisData | null>(null);
  const [anSeasons, setAnSeasons] = useState<Record<number, SeasonData>>({});
  const [anSeason, setAnSeason] = useState(2025);
  const [compare, setCompare] = useState<number | null>(null);
  const [swipePos, setSwipePos] = useState(0.5);
  const [swipeLng, setSwipeLng] = useState(75);
  const [pm, setPm] = useState<PmChoice>({ season: 2025, target: "season", method: "kriging" });

  const live = useLive(mode === "live" || mode === "forecast");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("theme", theme);
    } catch {
      // private windows may block storage; the theme then resets on reload
    }
  }, [theme]);

  useEffect(() => {
    loadManifest()
      .then(setManifest)
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    if (!manifest) return;
    // only the reference layers come from here; replay, analysis and live load their own files
    for (const layer of LAYERS) {
      if (!layer.file.startsWith("base/") || !manifest.files.includes(layer.file)) continue;
      loadJson<GeoJSON.FeatureCollection>(layer.file)
        .then((fc) => setData((d) => ({ ...d, [layer.id]: fc })))
        .catch((e: Error) => setError(e.message));
    }
  }, [manifest]);

  useEffect(() => {
    if (manifest && season === null && manifest.seasons.length) setSeason(defaultSeason(manifest.seasons));
  }, [manifest, season]);

  useEffect(() => {
    if (mode !== "replay" || season === null) return;
    let current = true;
    setReplay(null);
    loadSeason(season)
      .then((d) => current && setReplay(d))
      .catch((e: Error) => setError(e.message));
    return () => {
      current = false;
    };
  }, [mode, season]);

  // Analysis files load once, on first visit; per-season hot spots and clusters on demand.
  useEffect(() => {
    if (mode !== "analysis" || analysis) return;
    loadAnalysis()
      .then(setAnalysis)
      .catch((e: Error) => setError(e.message));
  }, [mode, analysis]);

  useEffect(() => {
    if (mode !== "analysis") return;
    for (const s of [anSeason, compare]) {
      if (s === null || anSeasons[s]) continue;
      loadAnalysisSeason(s)
        .then((d) => setAnSeasons((c) => ({ ...c, [s]: d })))
        .catch((e: Error) => setError(e.message));
    }
  }, [mode, anSeason, compare, anSeasons]);

  // The swipe handle sits at a share of the map width; the clip needs it as a longitude.
  useEffect(() => {
    if (!map || compare === null) return;
    const update = () => {
      const c = map.getContainer();
      setSwipeLng(map.unproject([swipePos * c.clientWidth, c.clientHeight / 2]).lng);
    };
    update();
    map.on("move", update);
    map.on("resize", update);
    return () => {
      map.off("move", update);
      map.off("resize", update);
    };
  }, [map, compare, swipePos]);

  const liveWind = useMemo(() => (live.wind ? windGrid(live.wind) : null), [live.wind]);
  const surface = useMemo(() => (live.interp ? surfaceImage(live.interp) : null), [live.interp]);

  const panelLayers = useMemo(() => availableLayers(mode, manifest?.files ?? []), [mode, manifest]);
  const baseLayers = useMemo(() => buildBaseLayers(data, visible, theme), [data, visible, theme]);
  const inReplay = mode === "replay" && replay !== null;
  const anOpt: AnalysisOptions = useMemo(
    () => ({ season: anSeason, compare, swipeLng, pm, opacity }),
    [anSeason, compare, swipeLng, pm, opacity],
  );

  const deckLayers = useMemo(() => {
    if (inReplay) return [...baseLayers, ...buildReplayLayers(replay, playback.hour, visible)];
    if (mode === "analysis" && analysis) return [...buildAnalysisLayers(analysis, anSeasons, visible, anOpt), ...baseLayers];
    if (mode === "live") return [...buildLiveLayers(live, surface, visible, opacity), ...baseLayers];
    return baseLayers;
  }, [inReplay, baseLayers, replay, playback.hour, visible, mode, analysis, anSeasons, anOpt, live, surface, opacity]);

  const t0 = useMemo(() => (replay ? new Date(replay.meta.t0) : null), [replay]);
  const tooltip = useMemo(
    () => (info: PickingInfo) => {
      if (mode === "replay" && t0) return replayTooltip(info, t0) || baseTooltip(info);
      if (mode === "analysis") return analysisTooltip(info, anOpt) || baseTooltip(info);
      if (mode === "live") return liveTooltip(info) || baseTooltip(info);
      return baseTooltip(info);
    },
    [mode, t0, anOpt],
  );

  // Click popup: attributes of the clicked object, distance to Delhi and travel time on the
  // replay wind at the current hour, or on the live forecast wind elsewhere.
  const popup = (lng: number, lat: number, info: PickingInfo | null) => {
    const attrs = info?.object ? tooltip(info) : null;
    let wind: [number, number] | null = null;
    let label = "Wind";
    if (inReplay) {
      wind = sampleWind(replay.wind, replay.meta.wind, replay.meta.hours, lng, lat, playback.hourRef.current);
      label = "Replay wind at this hour";
    } else if (liveWind) {
      wind = sampleWind(liveWind.wind, liveWind.meta, liveWind.hours, lng, lat, 0);
      label = "Forecast wind now";
    }
    return popupHtml(lng, lat, attrs, wind, label);
  };

  const legends: Record<string, LegendItem[]> = useMemo(
    () => (mode === "analysis" && analysis ? analysisLegends(analysis, anSeason, pm) : mode === "live" ? LIVE_LEGENDS : {}),
    [mode, analysis, anSeason, pm],
  );

  const particleColor = theme === "dark" ? "rgba(225, 230, 238, 0.55)" : "rgba(40, 48, 60, 0.45)";
  const page = mode === "forecast" || mode === "methods";

  return (
    <div className="app">
      <TopBar mode={mode} onMode={setMode} theme={theme} onTheme={setTheme} />
      <main className={page ? "body has-page" : "body"}>
        <LayerPanel
          layers={panelLayers}
          visible={visible}
          onToggle={(id) => setVisible((v) => ({ ...v, [id]: !v[id] }))}
          legends={legends}
          opacity={opacity}
          onOpacity={(id, value) => setOpacity((o) => ({ ...o, [id]: value }))}
        />
        <div className="centre">
          <MapView theme={theme} layers={deckLayers} getTooltip={tooltip} onMap={setMap} getPopup={popup}>
            {inReplay && visible.replayWind && (
              <WindParticles
                map={map}
                wind={replay.wind}
                meta={replay.meta.wind}
                hours={replay.meta.hours}
                hourRef={playback.hourRef}
                color={particleColor}
              />
            )}
            {mode === "live" && liveWind && visible.liveWind && (
              <WindParticles map={map} wind={liveWind.wind} meta={liveWind.meta} hours={liveWind.hours} hourRef={liveHour} color={particleColor} />
            )}
            {mode === "analysis" && compare !== null && <Swipe position={swipePos} onPosition={setSwipePos} left={anSeason} right={compare} />}
            {mode === "analysis" && !analysis && <div className="map-note">Loading the analysis layers…</div>}
          </MapView>
          {mode === "replay" && manifest && season !== null && (
            <ReplayBar seasons={manifest.seasons} season={season} onSeason={setSeason} data={replay} {...playback} />
          )}
          {page && (
            <div className="page">
              {mode === "forecast" ? (
                <ForecastPage forecast={live.forecast} forecastError={live.forecastError} status={live.status} />
              ) : (
                <MethodsPage />
              )}
            </div>
          )}
        </div>
        <ModePanel mode={mode} generated={manifest?.generated}>
          {inReplay && <ReplayReadout data={replay} hour={playback.hour} />}
          {mode === "analysis" &&
            (analysis ? (
              <AnalysisPanel
                data={analysis}
                season={anSeason}
                onSeason={setAnSeason}
                compare={compare}
                onCompare={setCompare}
                pm={pm}
                onPm={setPm}
              />
            ) : (
              <p className="empty loading">Loading…</p>
            ))}
          {mode === "live" && <LivePanel live={live} />}
        </ModePanel>
      </main>
      {error && (
        <div className="toast" role="alert">
          Could not load data: {error}
        </div>
      )}
    </div>
  );
}
