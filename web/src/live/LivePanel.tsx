import { API_URL } from "../api";
import ForecastCard from "../forecast/ForecastCard";
import { LIVE_PM_MAX } from "./layers";
import type { LiveState } from "./useLive";

type Props = { live: LiveState & { reload: () => void } };

const ist = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });

function Kpi({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="kpi">
      <span className="kpi-label">{label}</span>
      <strong className="kpi-value">{value}</strong>
      {note && <span className="kpi-note">{note}</span>}
    </div>
  );
}

export default function LivePanel({ live }: Props) {
  if (live.status === "offline") {
    return (
      <div className="offline" role="status">
        <strong>Live service offline</strong>
        <p>
          The API at {API_URL} did not answer ({live.error}). Replay, Analysis, Forecast and Methods use static files and still work.
        </p>
        <button type="button" onClick={live.reload}>
          Try again
        </button>
      </div>
    );
  }
  if (live.status !== "ok") {
    return <p className="empty loading">Connecting to the live API… a sleeping server can take up to a minute to wake.</p>;
  }
  const s = live.summary;
  const h24 = live.forecast?.horizons.find((h) => h.hours === 24);
  const h48 = live.forecast?.horizons.find((h) => h.hours === 48);
  const toward = s?.smoke_toward_delhi;
  return (
    <>
      <div className="kpis">
        <Kpi
          label="Fires, last 24 h"
          value={s?.fires_24h !== undefined ? s.fires_24h.toLocaleString("en-IN") : "…"}
          note={s?.frp_24h !== undefined ? `${s.frp_24h.toFixed(0)} MW total FRP` : s?.fires_error}
        />
        <Kpi
          label="PM2.5 now, New Delhi"
          value={s?.pm_now !== undefined ? `${s.pm_now.toFixed(0)} µg/m³` : "…"}
          note={s?.pm_time_utc ? `${ist(s.pm_time_utc)} IST` : s?.pm_error}
        />
        <Kpi
          label="Smoke heading for Delhi"
          value={toward === undefined ? "…" : toward ? "Yes" : "No"}
          note={toward ? `${s?.frp_reaching_delhi_48h?.toFixed(0)} MW of the last day's fires reach 50 km` : s?.smoke_error ?? "no recent fire path reaches 50 km"}
        />
        <Kpi
          label="Forecast 24 h / 48 h"
          value={h24 && h48 ? `${h24.met_fire?.toFixed(0)} / ${h48.met_fire?.toFixed(0)}` : "…"}
          note={live.forecastError ?? "µg/m³, XGBoost met + fire"}
        />
      </div>
      {live.interpError && <p className="small muted">PM2.5 surface unavailable: {live.interpError}</p>}
      {live.interp && (
        <p className="small muted">
          Surface: {live.interp.method.replace("ok_", "ordinary kriging, ")} variogram from {live.interp.stations.length} stations, LOOCV RMSE{" "}
          {live.interp.loocv[live.interp.method]?.rmse.toFixed(1)} µg/m³. Colours run from 0 to {LIVE_PM_MAX} µg/m³.
        </p>
      )}
      {live.fires && (
        <p className="small muted">
          Detections by sensor (24 h):{" "}
          {Object.entries(live.fires.count_24h)
            .map(([k, n]) => `${k.toUpperCase()} ${n}`)
            .join(", ") || "none"}
          {live.fires.latest_utc && `. Latest overpass ${ist(live.fires.latest_utc)} IST.`}
        </p>
      )}
      <h3>Live forecast</h3>
      <ForecastCard forecast={live.forecast} error={live.forecastError} status={live.status} />
      {live.loadedAt && <p className="muted small">Refreshed {live.loadedAt.toLocaleTimeString("en-IN")}, every 15 min.</p>}
    </>
  );
}
