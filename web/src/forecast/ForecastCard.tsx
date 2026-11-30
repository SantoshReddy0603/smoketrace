import type { LiveForecast } from "../api";

type Props = { forecast?: LiveForecast; error?: string; status: string };

const v = (x: number | null | undefined) => (x === null || x === undefined ? "n/a" : x.toFixed(0));

const ist = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });

// The live 24 h and 48 h forecast at station 8118 from /forecast.
export default function ForecastCard({ forecast, error, status }: Props) {
  if (status === "offline") return <p className="empty">The live API is offline, so there is no live forecast right now.</p>;
  if (error) return <p className="empty">No live forecast: {error}</p>;
  if (!forecast) return <p className="empty loading">Loading the live forecast…</p>;
  return (
    <div className="forecast-card">
      <p className="small muted">
        Issued {ist(forecast.issue_utc)} IST from PM2.5 {forecast.pm_now.toFixed(0)} µg/m³ at New Delhi (station 8118)
        {forecast.stale && <strong className="warn"> · last reading over 12 h old</strong>}
      </p>
      <table className="data-table">
        <thead>
          <tr>
            <th>Mean PM2.5</th>
            {forecast.horizons.map((h) => (
              <th key={h.hours}>{h.hours === 24 ? "Next 24 h" : "24-48 h"}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>XGBoost, met + fire</td>
            {forecast.horizons.map((h) => (
              <td key={h.hours} className="best">
                {v(h.met_fire)}
              </td>
            ))}
          </tr>
          <tr>
            <td>XGBoost, met only</td>
            {forecast.horizons.map((h) => (
              <td key={h.hours}>{v(h.met)}</td>
            ))}
          </tr>
          <tr>
            <td>Persistence</td>
            {forecast.horizons.map((h) => (
              <td key={h.hours}>{v(h.persistence)}</td>
            ))}
          </tr>
          <tr>
            <td>CAMS</td>
            {forecast.horizons.map((h) => (
              <td key={h.hours}>{v(h.cams)}</td>
            ))}
          </tr>
          <tr>
            <td>Expected upwind fire index, MW</td>
            {forecast.horizons.map((h) => (
              <td key={h.hours}>{v(h.ufi_expected)}</td>
            ))}
          </tr>
        </tbody>
      </table>
      <p className="small muted">µg/m³. Windows are counted from the issue hour.</p>
    </div>
  );
}
