import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { loadJson } from "../data";
import type { LiveForecast } from "../api";
import ForecastCard from "./ForecastCard";
import { featureGroup, featureLabel, MODEL_NAMES } from "./labels";

type Metric = { model: string; horizon_h: number; rmse: number; mae: number; r2: number; bias: number; n: number };
type Gain = { horizon_h: number; gain_pct: number; lo_pct: number; hi_pct: number; smoky_gain_pct: number; smoky_lo_pct: number; smoky_hi_pct: number };
type Scores = { train_seasons: number[]; test_season: number; metrics: Metric[]; skill_gain: Gain[] };
type Predictions = { season: number; t0: string; columns: string[]; rows: (number | null)[][] };
type Shap = Record<string, { feature: string; mean_abs_shap: number }[]>;
type Horizon = 24 | 48;

// Lines on the chart: column prefix in predictions_<season>.json, label, colour, shown at start.
const SERIES = [
  { key: "y", name: "Observed", color: "#1f2329", on: true },
  { key: "xgb_met_fire", name: "XGBoost met + fire", color: "#d95f02", on: true },
  { key: "xgb_met", name: "XGBoost met only", color: "#1b9e77", on: false },
  { key: "persistence", name: "Persistence", color: "#7570b3", on: true },
  { key: "lstm", name: "LSTM", color: "#e7298a", on: false },
  { key: "cams_corrected", name: "CAMS, bias-corrected", color: "#8c96a3", on: false },
];
const GROUP_COLORS: Record<string, string> = { fire: "#d95f02", met: "#1b9e77", pm: "#7570b3", time: "#8c96a3" };
const GROUP_NAMES: Record<string, string> = { fire: "Fire", met: "Meteorology", pm: "Past PM2.5", time: "Time" };

const column = (key: string, h: Horizon) => (key === "persistence" ? key : `${key}_${h}`);

type Props = { forecast?: LiveForecast; forecastError?: string; status: string };

export default function ForecastPage({ forecast, forecastError, status }: Props) {
  const [scores, setScores] = useState<Scores | null>(null);
  const [pred, setPred] = useState<Predictions | null>(null);
  const [shap, setShap] = useState<Shap | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [horizon, setHorizon] = useState<Horizon>(24);
  const [shown, setShown] = useState(() => Object.fromEntries(SERIES.map((s) => [s.key, s.on])));

  useEffect(() => {
    loadJson<Scores>("forecast/metrics.json")
      .then((s) => {
        setScores(s);
        return loadJson<Predictions>(`forecast/predictions_${s.test_season}.json`).then(setPred);
      })
      .catch((e: Error) => setError(e.message));
    loadJson<Shap>("forecast/shap.json").then(setShap).catch((e: Error) => setError(e.message));
  }, []);

  const rows = useMemo(() => {
    if (!pred) return [];
    const idx = Object.fromEntries(pred.columns.map((c, i) => [c, i]));
    return pred.rows.map((r) => {
      const out: Record<string, number | null> = { h: r[0] };
      for (const s of SERIES) out[s.key] = r[idx[column(s.key, horizon)]] ?? null;
      return out;
    });
  }, [pred, horizon]);

  const t0 = pred ? new Date(pred.t0) : null;
  const dateLabel = (h: number) =>
    t0 ? new Date(t0.getTime() + h * 3600_000).toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" }) : "";
  const weekTicks = rows.length ? Array.from({ length: Math.floor(rows.length / 168) + 1 }, (_, w) => w * 168) : [];

  const metrics = scores?.metrics ?? [];
  const models = [...new Set(metrics.map((m) => m.model))];
  const best = (h: number) => Math.min(...metrics.filter((m) => m.horizon_h === h).map((m) => m.rmse));
  const shapRows = (shap?.[String(horizon)] ?? []).map((s) => ({ ...s, label: featureLabel(s.feature), group: featureGroup(s.feature) }));

  if (error) return <p className="empty">Could not load the forecast files: {error}. Run the pipeline export stage.</p>;

  return (
    <div className="page-grid">
      <section className="card">
        <h2>Live forecast</h2>
        <ForecastCard forecast={forecast} error={forecastError} status={status} />
      </section>

      <section className="card wide">
        <div className="card-head">
          <h2>Predicted vs observed, {scores?.test_season ?? ""} test season</h2>
          <div className="seg" role="radiogroup" aria-label="Horizon">
            {([24, 48] as Horizon[]).map((h) => (
              <button key={h} type="button" role="radio" aria-checked={horizon === h} className={horizon === h ? "active" : ""} onClick={() => setHorizon(h)}>
                {h === 24 ? "Next 24 h" : "24-48 h"}
              </button>
            ))}
          </div>
        </div>
        <div className="series-toggles">
          {SERIES.map((s) => (
            <label key={s.key}>
              <input type="checkbox" checked={shown[s.key]} onChange={() => setShown((v) => ({ ...v, [s.key]: !v[s.key] }))} />
              <span className="swatch swatch-line" style={{ "--c": s.color } as React.CSSProperties} />
              {s.name}
            </label>
          ))}
        </div>
        {!pred ? (
          <p className="empty loading">Loading predictions…</p>
        ) : (
          <div className="chart-box">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
                <CartesianGrid stroke="var(--border)" vertical={false} />
                <XAxis dataKey="h" type="number" domain={[0, rows.length - 1]} ticks={weekTicks} tickFormatter={dateLabel} tick={{ fontSize: 11 }} />
                <YAxis width={44} tick={{ fontSize: 11 }} label={{ value: "µg/m³", angle: -90, position: "insideLeft", fontSize: 11 }} />
                <Tooltip
                  isAnimationActive={false}
                  labelFormatter={(h) => `Issued ${dateLabel(Number(h))}, ${new Date((t0?.getTime() ?? 0) + Number(h) * 3600_000).toISOString().slice(11, 16)} UTC`}
                  formatter={(v, name) => [v === null || v === undefined ? "n/a" : Number(v).toFixed(0), String(name)]}
                />
                {SERIES.filter((s) => shown[s.key]).map((s) => (
                  <Line
                    key={s.key}
                    dataKey={s.key}
                    name={s.name}
                    stroke={s.color}
                    strokeWidth={s.key === "y" ? 1.8 : 1.2}
                    dot={false}
                    isAnimationActive={false}
                    connectNulls={false}
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
        <p className="small muted">
          Mean PM2.5 at New Delhi (station 8118) over the {horizon === 24 ? "next 24 h" : "24-48 h window"}, plotted at the issue hour. Models trained on{" "}
          {scores?.train_seasons.join(" and ")}; {scores?.test_season} was never seen in training or tuning.
        </p>
      </section>

      <section className="card wide">
        <h2>Scores on the {scores?.test_season} test season</h2>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th rowSpan={2}>Model</th>
                <th colSpan={4}>Next 24 h</th>
                <th colSpan={4}>24-48 h</th>
              </tr>
              <tr>
                {[24, 48].flatMap((h) => ["RMSE", "MAE", "R²", "Bias"].map((k) => <th key={k + h}>{k}</th>))}
              </tr>
            </thead>
            <tbody>
              {models.map((model) => (
                <tr key={model}>
                  <td>{MODEL_NAMES[model] ?? model}</td>
                  {[24, 48].flatMap((h) => {
                    const m = metrics.find((x) => x.model === model && x.horizon_h === h);
                    if (!m) return [<td key={`na${h}`} colSpan={4}>n/a</td>];
                    return [
                      <td key={`rmse${h}`} className={m.rmse === best(h) ? "best" : ""}>
                        {m.rmse.toFixed(1)}
                      </td>,
                      <td key={`mae${h}`}>{m.mae.toFixed(1)}</td>,
                      <td key={`r2${h}`}>{m.r2.toFixed(2)}</td>,
                      <td key={`bias${h}`}>{m.bias.toFixed(1)}</td>,
                    ];
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {scores?.skill_gain.map((g) => (
          <p key={g.horizon_h} className="small">
            {g.horizon_h === 24 ? "Next 24 h" : "24-48 h"}: fire features lower RMSE by <strong>{g.gain_pct}%</strong> (95% interval {g.lo_pct} to {g.hi_pct}%)
            and by <strong>{g.smoky_gain_pct}%</strong> ({g.smoky_lo_pct} to {g.smoky_hi_pct}%) in the smoky third of hours.
          </p>
        ))}
        <p className="small muted">µg/m³ except R². Bias is mean predicted minus observed. Interval from a 48 h moving-block bootstrap.</p>
      </section>

      <section className="card wide">
        <div className="card-head">
          <h2>What drives the met + fire model (SHAP)</h2>
          <span className="small muted">{horizon === 24 ? "Next 24 h" : "24-48 h"} model, switch above</span>
        </div>
        {!shap ? (
          <p className="empty loading">Loading…</p>
        ) : (
          <div className="chart-box shap">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={shapRows} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 8 }}>
                <CartesianGrid stroke="var(--border)" horizontal={false} />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="label" width={190} tick={{ fontSize: 11 }} interval={0} />
                <Tooltip isAnimationActive={false} formatter={(v) => [Number(v).toFixed(3), "mean |SHAP|"]} />
                <Bar dataKey="mean_abs_shap" isAnimationActive={false}>
                  {shapRows.map((r) => (
                    <Cell key={r.feature} fill={GROUP_COLORS[r.group]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
        <div className="series-toggles">
          {Object.entries(GROUP_COLORS).map(([g, color]) => (
            <span key={g}>
              <span className="swatch swatch-fill" style={{ "--c": color } as React.CSSProperties} />
              {GROUP_NAMES[g]}
            </span>
          ))}
        </div>
        <p className="small muted">Mean absolute SHAP value on the test season, in units of the log ratio of future to recent PM2.5.</p>
      </section>
    </div>
  );
}
