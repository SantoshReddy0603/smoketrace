import type { Mode } from "../state/layers";

const TEXT: Record<Mode, { title: string; body: string }> = {
  live: {
    title: "Live",
    body: "Fires detected by NOAA-20, NOAA-21 and MODIS in the last 24 hours, the current wind field and the latest station PM2.5 across Delhi-NCR.",
  },
  replay: {
    title: "Season replay",
    body: "Step through a burning season day by day: fires, the 0.1° fire grid, wind particles, smoke paths towards Delhi and the Delhi PM2.5 curve.",
  },
  analysis: {
    title: "Spatial analysis",
    body: "Kernel density, DBSCAN clusters, Getis-Ord Gi* hot spots, district choropleths, the shift of the burning centre between seasons and interpolated PM2.5 surfaces.",
  },
  forecast: {
    title: "Forecast",
    body: "24 and 48 hour PM2.5 forecasts for Delhi from meteorology plus the upwind fire index, compared with persistence, a meteorology-only model and CAMS.",
  },
  methods: {
    title: "Methods",
    body: "Distances, densities and clusters are computed in UTM zone 43N (EPSG:32643); data are stored in WGS 84 and drawn in Web Mercator. Fires are VIIRS detections kept at nominal or high confidence, inside the study states and on WorldCover cropland.",
  },
};

type Props = { mode: Mode; generated?: string; children?: React.ReactNode };

export default function ModePanel({ mode, generated, children }: Props) {
  const text = TEXT[mode];
  return (
    <aside className="panel mode-panel" aria-label={text.title}>
      <h2>{text.title}</h2>
      <p>{text.body}</p>
      {children}
      {generated && <p className="muted small">Data exported {generated}</p>}
    </aside>
  );
}
