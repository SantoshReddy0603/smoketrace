import { useCallback, useEffect, useState } from "react";
import { getApi, type Interp, type LiveFires, type LiveForecast, type LiveSmoke, type LiveSummary, type LiveWind } from "../api";

export type LiveState = {
  status: "idle" | "loading" | "ok" | "offline";
  error?: string;
  summary?: LiveSummary;
  fires?: LiveFires;
  wind?: LiveWind;
  smoke?: LiveSmoke;
  interp?: Interp;
  interpError?: string;
  forecast?: LiveForecast;
  forecastError?: string;
  loadedAt?: Date;
};

const REFRESH_MS = 15 * 60_000; // the API caches fires for 15 min, so polling faster gains nothing

// Fetches every live endpoint while `active`. /health decides online or offline; after that
// each part loads on its own, so one failing upstream feed only blanks its own layer.
export function useLive(active: boolean): LiveState & { reload: () => void } {
  const [state, setState] = useState<LiveState>({ status: "idle" });
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    if (!active) return;
    let current = true;
    const set = (part: Partial<LiveState>) => current && setState((s) => ({ ...s, ...part }));
    setState((s) => ({ ...s, status: s.status === "ok" ? "ok" : "loading", error: undefined }));
    getApi("/health")
      .then(() => {
        set({ status: "ok", loadedAt: new Date() });
        getApi<LiveSummary>("/live/summary").then((summary) => set({ summary })).catch(() => undefined);
        getApi<LiveFires>("/live/fires?hours=24").then((fires) => set({ fires })).catch(() => undefined);
        getApi<LiveWind>("/live/wind").then((wind) => set({ wind })).catch(() => undefined);
        getApi<LiveSmoke>("/live/smoke").then((smoke) => set({ smoke })).catch(() => undefined);
        getApi<Interp>("/interp?method=kriging")
          .then((interp) => set({ interp, interpError: undefined }))
          .catch((e: Error) => set({ interpError: e.message }));
        getApi<LiveForecast>("/forecast")
          .then((forecast) => set({ forecast, forecastError: undefined }))
          .catch((e: Error) => set({ forecastError: e.message }));
      })
      .catch((e: Error) => set({ status: "offline", error: e.message }));
    const timer = setInterval(reload, REFRESH_MS);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [active, tick, reload]);

  return { ...state, reload };
}
