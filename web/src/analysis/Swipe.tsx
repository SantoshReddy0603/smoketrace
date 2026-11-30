import { useEffect, useRef } from "react";

type Props = { position: number; onPosition: (p: number) => void; left: number; right: number };

// Vertical handle over the map. Its position is a share of the map width; App turns it
// into a longitude so that the two seasons' layers can be clipped either side of it.
export default function Swipe({ position, onPosition, left, right }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);

  useEffect(() => {
    const move = (e: PointerEvent) => {
      if (!dragging.current || !box.current) return;
      const r = box.current.getBoundingClientRect();
      onPosition(Math.min(Math.max((e.clientX - r.left) / r.width, 0.02), 0.98));
    };
    const up = () => (dragging.current = false);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
  }, [onPosition]);

  return (
    <div ref={box} className="swipe" aria-hidden="false">
      <div className="swipe-line" style={{ left: `${position * 100}%` }}>
        <button
          type="button"
          className="swipe-handle"
          aria-label="Drag to compare seasons"
          onPointerDown={(e) => {
            dragging.current = true;
            e.preventDefault();
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowLeft") onPosition(Math.max(position - 0.05, 0.02));
            if (e.key === "ArrowRight") onPosition(Math.min(position + 0.05, 0.98));
          }}
        >
          ‹ ›
        </button>
        <span className="swipe-label left">{left}</span>
        <span className="swipe-label right">{right}</span>
      </div>
    </div>
  );
}
