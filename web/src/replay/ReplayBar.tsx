import { useMemo } from "react";
import SeriesChart from "./SeriesChart";
import { formatHour } from "./layers";
import type { ReplayData } from "./types";

const SPEEDS = [6, 12, 24, 48];

type Props = {
  seasons: number[];
  season: number;
  onSeason: (s: number) => void;
  data: ReplayData | null;
  hour: number;
  setHour: (h: number) => void;
  playing: boolean;
  toggle: () => void;
  speed: number;
  setSpeed: (s: number) => void;
};

export default function ReplayBar({ seasons, season, onSeason, data, hour, setHour, playing, toggle, speed, setSpeed }: Props) {
  const hours = data?.meta.hours ?? 1;
  const t0 = useMemo(() => (data ? new Date(data.meta.t0) : null), [data]);
  return (
    <section className="replay-bar" aria-label="Replay controls">
      <div className="replay-controls">
        <label>
          Season{" "}
          <select value={season} onChange={(e) => onSeason(Number(e.target.value))}>
            {seasons.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="play" onClick={toggle} disabled={!data} aria-label={playing ? "Pause" : "Play"}>
          {playing ? "❚❚" : "▶"}
        </button>
        <input
          type="range"
          min={0}
          max={hours - 1}
          step={1}
          value={Math.floor(hour)}
          onChange={(e) => setHour(Number(e.target.value))}
          disabled={!data}
          aria-label="Replay time"
        />
        <output className="replay-time">{t0 ? `${formatHour(t0, hour)} IST` : "Loading…"}</output>
        <label>
          Speed{" "}
          <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
            {SPEEDS.map((s) => (
              <option key={s} value={s}>
                {s} h/s
              </option>
            ))}
          </select>
        </label>
      </div>
      {data && t0 && <SeriesChart series={data.series} t0={t0} hours={hours} hour={hour} onSeek={setHour} />}
    </section>
  );
}
