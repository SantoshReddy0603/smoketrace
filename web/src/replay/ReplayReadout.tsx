import { sampleWind, windFrom } from "./wind";
import type { ReplayData } from "./types";

// Current values shown in the side panel while the replay runs.
export default function ReplayReadout({ data, hour }: { data: ReplayData; hour: number }) {
  const h = Math.floor(hour);
  const { meta, series } = data;
  const uv = sampleWind(data.wind, meta.wind, meta.hours, meta.delhi[0], meta.delhi[1], hour);
  const wind = uv ? { speed: Math.hypot(uv[0], uv[1]), ...windFrom(uv[0], uv[1]) } : null;
  let fires = 0;
  let frp = 0;
  for (const f of data.fires) {
    if (f.hour <= h && f.hour > h - 24) {
      fires++;
      frp += f.frp;
    }
  }
  const pm = series.pm25[h];
  const value = (v: number | null | undefined, unit: string) => (v === null || v === undefined ? "no data" : `${v.toFixed(0)} ${unit}`);
  return (
    <dl className="readout">
      <dt>PM2.5 at station 8118</dt>
      <dd>{value(pm, "µg/m³")}</dd>
      <dt>CAMS PM2.5 at Delhi</dt>
      <dd>{value(series.cams_pm25[h], "µg/m³")}</dd>
      <dt>Upwind fire index arriving</dt>
      <dd>{value(series.ufi[h], "MW")}</dd>
      <dt>Fires in the last 24 h</dt>
      <dd>
        {fires.toLocaleString("en-IN")} ({frp.toFixed(0)} MW)
      </dd>
      <dt>Wind at Delhi, 100 m</dt>
      <dd>{wind ? `${wind.speed.toFixed(1)} m/s from ${wind.name}` : "no data"}</dd>
      <dt>Season totals</dt>
      <dd>
        {meta.fires.toLocaleString("en-IN")} fires, {meta.trajectories_hit.toLocaleString("en-IN")} seeds reach Delhi
      </dd>
    </dl>
  );
}
