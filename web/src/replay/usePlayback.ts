import { useEffect, useRef, useState } from "react";

// Replay clock in fractional hours. While playing it advances `speed` hours per second
// and stops at the end. The ref lets the particle canvas read the hour without re-rendering.
export function usePlayback(hours: number, start = 0) {
  const [hour, setHourState] = useState(start);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(12);
  const hourRef = useRef(start);

  const setHour = (h: number) => {
    const clamped = Math.min(Math.max(h, 0), Math.max(hours - 1, 0));
    hourRef.current = clamped;
    setHourState(clamped);
  };

  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let frame = requestAnimationFrame(function tick(now) {
      const next = hourRef.current + ((now - last) / 1000) * speed;
      last = now;
      if (next >= hours - 1) {
        setHour(hours - 1);
        setPlaying(false);
        return;
      }
      setHour(next);
      frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
    // setHour only depends on hours, which is listed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, speed, hours]);

  const toggle = () => {
    if (!playing && hourRef.current >= hours - 1) setHour(0);
    setPlaying((p) => !p);
  };

  return { hour, hourRef, setHour, playing, toggle, speed, setSpeed };
}
