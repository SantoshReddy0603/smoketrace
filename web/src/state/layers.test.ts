import { describe, expect, it } from "vitest";
import { LAYERS, MODES, availableLayers, defaultVisibility } from "./layers";

describe("layer catalogue", () => {
  it("has unique ids and files under data/", () => {
    const ids = LAYERS.map((l) => l.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const layer of LAYERS) expect(layer.file).not.toMatch(/^\//);
  });

  it("lists only layers whose file was exported", () => {
    const shown = availableLayers("replay", ["base/states.geojson"]);
    expect(shown.map((l) => l.id)).toEqual(["states"]);
  });

  it("offers replay layers when a season folder was exported", () => {
    const shown = availableLayers("replay", ["replay/2025/meta.json"]).map((l) => l.id);
    expect(shown).toContain("replayTrips");
    expect(availableLayers("analysis", ["replay/2025/meta.json"])).toEqual([]);
  });

  it("starts with boundaries and rings on", () => {
    const vis = defaultVisibility();
    expect(vis.states && vis.rings).toBe(true);
  });

  it("offers the five modes in order", () => {
    expect(MODES.map((m) => m.label)).toEqual(["Live", "Replay", "Analysis", "Forecast", "Methods"]);
  });

  it("labels rings as annuli", () => {
    const rings = LAYERS.find((l) => l.id === "rings")!;
    expect(rings.legend.map((i) => i.label)).toEqual(["0-50 km", "50-100 km", "100-200 km", "200-300 km"]);
  });
});
