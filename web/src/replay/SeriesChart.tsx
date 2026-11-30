import { memo, useMemo } from "react";
import { Area, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Series } from "./types";
import { formatHour } from "./layers";

const AXIS_W = 44;

type Props = { series: Series; t0: Date; hours: number; hour: number; onSeek: (hour: number) => void };

// The chart is drawn once per season; the current-time marker is a plain div moved on top,
// so playing does not redraw 1,464 points every frame.
const Chart = memo(function Chart({ series, t0, hours }: Omit<Props, "hour" | "onSeek">) {
  const rows = useMemo(
    () => Array.from({ length: hours }, (_, h) => ({ h, pm25: series.pm25[h], cams: series.cams_pm25[h], ufi: series.ufi[h] })),
    [series, hours],
  );
  const ticks = useMemo(() => Array.from({ length: Math.floor(hours / 24 / 7) + 1 }, (_, w) => w * 7 * 24), [hours]);
  return (
    <ResponsiveContainer width="100%" height="100%">
      <ComposedChart data={rows} margin={{ top: 6, right: 0, bottom: 0, left: 0 }}>
        <XAxis dataKey="h" type="number" domain={[0, hours - 1]} ticks={ticks} tickFormatter={(h) => formatHour(t0, h).split(",")[0]} tick={{ fontSize: 11 }} />
        <YAxis yAxisId="pm" width={AXIS_W} tick={{ fontSize: 11 }} label={{ value: "µg/m³", angle: -90, position: "insideLeft", fontSize: 11 }} />
        <YAxis yAxisId="ufi" orientation="right" width={AXIS_W} tick={{ fontSize: 11 }} label={{ value: "UFI MW", angle: 90, position: "insideRight", fontSize: 11 }} />
        <Tooltip
          labelFormatter={(h) => formatHour(t0, Number(h))}
          formatter={(v, name) => [v === null || v === undefined ? "no data" : Number(v).toFixed(0), String(name)]}
          isAnimationActive={false}
        />
        <Area yAxisId="ufi" dataKey="ufi" name="UFI arriving" stroke="#e08214" fill="#fdb863" fillOpacity={0.35} strokeWidth={1} dot={false} isAnimationActive={false} />
        <Line yAxisId="pm" dataKey="cams" name="CAMS PM2.5" stroke="#8c96a3" strokeWidth={1} dot={false} isAnimationActive={false} connectNulls={false} />
        <Line yAxisId="pm" dataKey="pm25" name="PM2.5, station 8118" stroke="#7b3294" strokeWidth={1.4} dot={false} isAnimationActive={false} connectNulls={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
});

export default function SeriesChart({ series, t0, hours, hour, onSeek }: Props) {
  const seek = (e: React.MouseEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const frac = (e.clientX - box.left - AXIS_W) / (box.width - 2 * AXIS_W);
    if (frac >= 0 && frac <= 1) onSeek(frac * (hours - 1));
  };
  return (
    <div className="series-chart" onClick={seek} title="Click to jump to a time">
      <Chart series={series} t0={t0} hours={hours} />
      <div className="time-marker" style={{ left: `calc(${AXIS_W}px + (100% - ${2 * AXIS_W}px) * ${hour / (hours - 1)})` }} />
    </div>
  );
}
