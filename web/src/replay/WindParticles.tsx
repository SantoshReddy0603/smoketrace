// Wind particles drawn on a canvas above the map, written by hand rather than with a plugin.
// Each particle is a lon/lat point moved along the 100 m wind of the current replay hour;
// the canvas fades a little every frame so moving particles leave short trails.
import { useEffect, useRef } from "react";
import type * as maplibregl from "maplibre-gl";
import { sampleWind } from "./wind";
import type { WindMeta } from "./types";

const COUNT = 2500;
const MAX_AGE = 90; // frames before a particle is respawned
const DEG_PER_MS = 0.0009; // degrees moved per frame for 1 m/s, chosen for a readable speed
const FADE = 0.9; // share of the previous frame kept

type Particle = { lon: number; lat: number; age: number };

type Props = {
  map: maplibregl.Map | null;
  wind: Int8Array;
  meta: WindMeta;
  hours: number;
  hourRef: React.MutableRefObject<number>;
  color: string;
};

function spawn(m: WindMeta, p: Particle, randomAge: boolean) {
  p.lon = m.lon0 + Math.random() * m.step * (m.nlon - 1);
  p.lat = m.lat0 + Math.random() * m.step * (m.nlat - 1);
  p.age = randomAge ? Math.floor(Math.random() * MAX_AGE) : 0;
}

export default function WindParticles({ map, wind, meta, hours, hourRef, color }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const el = canvas.current;
    if (!map || !el) return;
    const ctx = el.getContext("2d");
    if (!ctx) return;
    const particles: Particle[] = Array.from({ length: COUNT }, () => {
      const p = { lon: 0, lat: 0, age: 0 };
      spawn(meta, p, true);
      return p;
    });
    let frame = 0;

    // Match the canvas to the map size; clear the trails whenever the view moves.
    const resize = () => {
      const ratio = window.devicePixelRatio || 1;
      const { clientWidth: w, clientHeight: h } = map.getContainer();
      el.width = w * ratio;
      el.height = h * ratio;
      el.style.width = `${w}px`;
      el.style.height = `${h}px`;
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    };
    const clear = () => ctx.clearRect(0, 0, el.width, el.height);
    resize();
    map.on("resize", resize);
    map.on("move", clear);

    const draw = () => {
      ctx.save();
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.globalCompositeOperation = "destination-in";
      ctx.fillStyle = `rgba(0, 0, 0, ${FADE})`;
      ctx.fillRect(0, 0, el.width, el.height);
      ctx.restore();

      ctx.globalCompositeOperation = "source-over";
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      const hour = hourRef.current;
      for (const p of particles) {
        const uv = sampleWind(wind, meta, hours, p.lon, p.lat, hour);
        if (!uv || p.age++ > MAX_AGE) {
          spawn(meta, p, false);
          continue;
        }
        const from = map.project([p.lon, p.lat]);
        // u and v are m/s east and north; a degree of longitude shrinks with cos(latitude).
        p.lon += (uv[0] * DEG_PER_MS) / Math.cos((p.lat * Math.PI) / 180);
        p.lat += uv[1] * DEG_PER_MS;
        const to = map.project([p.lon, p.lat]);
        ctx.moveTo(from.x, from.y);
        ctx.lineTo(to.x, to.y);
      }
      ctx.stroke();
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(frame);
      map.off("resize", resize);
      map.off("move", clear);
      clear();
    };
  }, [map, wind, meta, hours, hourRef, color]);

  return <canvas ref={canvas} className="wind-canvas" aria-hidden="true" />;
}
