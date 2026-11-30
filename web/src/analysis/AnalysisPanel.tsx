import { useMemo } from "react";
import { Area, AreaChart, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { RING_COLORS } from "../state/layers";
import { pmSeasons, type AnalysisData, type PmChoice } from "./load";

type Props = {
  data: AnalysisData;
  season: number;
  onSeason: (s: number) => void;
  compare: number | null;
  onCompare: (s: number | null) => void;
  pm: PmChoice;
  onPm: (pm: PmChoice) => void;
};

const RINGS = [50, 100, 200, 300] as const;
const METHOD_NAME: Record<string, string> = { idw: "IDW", ok_spherical: "Kriging, spherical", ok_exponential: "Kriging, exponential" };

function RingChart({ days }: { days: AnalysisData["rings"][string] }) {
  const rows = useMemo(() => days.map((d) => ({ ...d, day: d.acq_date.slice(5) })), [days]);
  return (
    <div className="side-chart" aria-label="Daily fires by distance ring">
      <ResponsiveContainer width="100%" height={180}>
        <AreaChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: -18 }}>
          <XAxis dataKey="day" tick={{ fontSize: 10 }} interval={13} />
          <YAxis tick={{ fontSize: 10 }} />
          <Tooltip isAnimationActive={false} />
          <Legend wrapperStyle={{ fontSize: 11 }} />
          {RINGS.map((km, i) => (
            <Area
              key={km}
              type="monotone"
              dataKey={`ring_${km}`}
              name={`${i === 0 ? 0 : RINGS[i - 1]}-${km} km`}
              stackId="rings"
              stroke={RING_COLORS[km]}
              fill={RING_COLORS[km]}
              fillOpacity={0.8}
              isAnimationActive={false}
            />
          ))}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export default function AnalysisPanel({ data, season, onSeason, compare, onCompare, pm, onPm }: Props) {
  const { summary } = data;
  const seasons = summary.seasons;
  const clusters = summary.clusters.find((c) => c.season === season);
  const pmYears = pmSeasons(data.rasters);
  const cv = summary.interpolation.cv.filter((r) => r.season === pm.season);
  const surface = summary.interpolation.surfaces[`${pm.season}_${pm.target}`];
  const funnel = summary.fire_funnel[season];
  const byState = summary.fires_by_state[season];
  const lag = summary.lag.table.filter((r) => r.fire === "ufi_arrival" && r.target === "pm25" && !r.detrended);
  const top = summary.zonal.top_districts.filter((d) => d.season === season);

  return (
    <div className="analysis-panel">
      <div className="control-grid">
        <label>
          Season
          <select value={season} onChange={(e) => onSeason(Number(e.target.value))}>
            {seasons.map((s) => (
              <option key={s} value={s}>
                {s}
                {s === seasons[seasons.length - 1] ? " (live, to date)" : ""}
              </option>
            ))}
          </select>
        </label>
        <label>
          Swipe compare with
          <select value={compare ?? ""} onChange={(e) => onCompare(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Off</option>
            {seasons
              .filter((s) => s !== season)
              .map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
          </select>
        </label>
      </div>
      {compare !== null && (
        <p className="muted small">
          Drag the handle on the map: {season} on the left, {compare} on the right. Applies to density, Gi*, clusters and districts.
        </p>
      )}

      <h3>Season {season}</h3>
      <dl className="readout compact">
        <dt>Fires kept (VIIRS SNPP, cropland)</dt>
        <dd>{summary.fires[season]?.toLocaleString("en-IN") ?? "n/a"}</dd>
        {funnel && (
          <>
            <dt>Raw detections, share kept</dt>
            <dd>
              {funnel.raw.toLocaleString("en-IN")}, {((funnel.kept / funnel.raw) * 100).toFixed(1)}%
            </dd>
          </>
        )}
        {byState && (
          <>
            <dt>Fires by state</dt>
            <dd>
              {Object.entries(byState)
                .map(([name, n]) => `${name} ${n.toLocaleString("en-IN")}`)
                .join(", ")}
            </dd>
          </>
        )}
        {clusters && (
          <>
            <dt>DBSCAN clusters (share of fires clustered)</dt>
            <dd>
              {clusters.clusters} ({((1 - clusters.noise_share) * 100).toFixed(1)}%)
            </dd>
          </>
        )}
        <dt>KDE bandwidth (Silverman), cell</dt>
        <dd>
          {summary.kde.bandwidth_km} km, {summary.kde.cell_km} km
        </dd>
        {top.length > 0 && (
          <>
            <dt>Top districts</dt>
            <dd>{top.map((d) => `${d.district} ${d.fires.toLocaleString("en-IN")}`).join(", ")}</dd>
          </>
        )}
      </dl>

      <h3>Global Moran's I, fire count per 0.1° cell</h3>
      <table className="data-table">
        <thead>
          <tr>
            <th>Season</th>
            <th>I</th>
            <th>z</th>
            <th>p (999 perm.)</th>
            <th>Hot / cold cells</th>
          </tr>
        </thead>
        <tbody>
          {summary.moran.map((m) => (
            <tr key={m.season} className={m.season === season ? "current" : ""}>
              <td>{m.season}</td>
              <td>{m.moran_i.toFixed(3)}</td>
              <td>{m.z.toFixed(1)}</td>
              <td>{m.p_sim.toFixed(3)}</td>
              <td>
                {m.hot_cells} / {m.cold_cells}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>Fire to PM2.5 lag</h3>
      <table className="data-table">
        <thead>
          <tr>
            <th>Hours</th>
            <th>Peak lag h</th>
            <th>95% CI</th>
            <th>r</th>
          </tr>
        </thead>
        <tbody>
          {lag.map((r) => (
            <tr key={`${r.stratum}${r.group}`}>
              <td>{r.stratum === "all" ? "All hours" : `${r.stratum === "blh" ? "BLH" : "Wind"} ${r.group}`}</td>
              <td>{r.peak_lag_h}</td>
              <td>
                {r.peak_lag_lo}-{r.peak_lag_hi}
              </td>
              <td>{r.peak_r.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">
        Upwind fire index against Delhi PM2.5 (OpenAQ 8118), 2023-25, 0-96 h lags, block bootstrap; terciles of wind speed and
        boundary layer height.
      </p>

      <h3>Mean centre and standard deviational ellipse</h3>
      <table className="data-table">
        <thead>
          <tr>
            <th>Season</th>
            <th>Axes km</th>
            <th>Area km²</th>
            <th>Shift</th>
          </tr>
        </thead>
        <tbody>
          {summary.ellipses.map((e) => (
            <tr key={e.season} className={e.season === season ? "current" : ""}>
              <td>{e.season}</td>
              <td>
                {e.major_km.toFixed(0)} × {e.minor_km.toFixed(0)}
              </td>
              <td>{e.area_km2.toLocaleString("en-IN")}</td>
              <td>{e.shift_km > 0 ? `${e.shift_km.toFixed(1)} km, ${e.shift_bearing_deg.toFixed(0)}°` : "base"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">Shift is from the 2023 mean centre, bearing clockwise from north.</p>

      {data.rings[season] && (
        <>
          <h3>Daily fires by distance from Delhi, {season}</h3>
          <RingChart days={data.rings[season]} />
        </>
      )}

      <h3>Delhi-NCR PM2.5 surface</h3>
      <div className="control-grid">
        <label>
          Season
          <select value={pm.season} onChange={(e) => onPm({ ...pm, season: Number(e.target.value) })}>
            {pmYears.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label>
          Target
          <select value={pm.target} onChange={(e) => onPm({ ...pm, target: e.target.value as PmChoice["target"] })}>
            <option value="season">Season mean</option>
            <option value="peak">Peak day</option>
          </select>
        </label>
        <label>
          Method
          <select value={pm.method} onChange={(e) => onPm({ ...pm, method: e.target.value as PmChoice["method"] })}>
            <option value="kriging">Ordinary kriging</option>
            <option value="idw">IDW, power 2</option>
            <option value="kriging_sd">Kriging standard error</option>
          </select>
        </label>
      </div>
      {surface && (
        <p className="muted small">
          {surface.date === "season mean" ? "Season mean" : `Peak day ${surface.date}`}, {surface.stations} stations, {surface.variogram} variogram
          (range {surface.range_km} km, nugget {surface.nugget.toFixed(0)}). Turn on the PM2.5 layers and zoom to Delhi.
          {surface.range_km < 1 &&
            ` The fitted range is shorter than the station spacing, so the variogram finds no spatial structure and the kriged surface is flat at the network mean (${surface.network_mean} µg/m³). IDW still shows the local pattern.`}
        </p>
      )}
      <h3>Leave-one-out cross-validation, {pm.season}</h3>
      <table className="data-table">
        <thead>
          <tr>
            <th>Target</th>
            <th>Method</th>
            <th>RMSE</th>
            <th>MAE</th>
            <th>Bias</th>
          </tr>
        </thead>
        <tbody>
          {cv.map((r) => {
            const best = Math.min(...cv.filter((o) => o.target === r.target).map((o) => o.rmse));
            return (
              <tr key={r.target + r.method}>
                <td>{r.target.replace(/\(.*\)/, "").trim()}</td>
                <td>{METHOD_NAME[r.method] ?? r.method}</td>
                <td className={r.rmse === best ? "best" : ""}>{r.rmse.toFixed(1)}</td>
                <td>{r.mae.toFixed(1)}</td>
                <td>{r.bias.toFixed(1)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="muted small">µg/m³. Each station is left out in turn and predicted from the others.</p>
    </div>
  );
}
