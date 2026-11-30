import { describe, expect, it } from "vitest";
import { sampleWind, windFrom } from "./wind";
import { cellPolygon, pairs } from "./load";

const meta = { lat0: 27, lon0: 72, step: 0.5, nlat: 2, nlon: 2, scale: 0.25 };

function field(hours: number, u: (t: number) => number, v: number): Int8Array {
  const w = new Int8Array(hours * 2 * 2 * 2);
  for (let t = 0; t < hours; t++) for (let k = 0; k < 4; k++) {
    w[(t * 4 + k) * 2] = u(t) / meta.scale;
    w[(t * 4 + k) * 2 + 1] = v / meta.scale;
  }
  return w;
}

describe("sampleWind", () => {
  it("interpolates linearly in time", () => {
    const w = field(2, (t) => (t === 0 ? 2 : 6), -1);
    expect(sampleWind(w, meta, 2, 72.2, 27.3, 0.5)).toEqual([4, -1]);
  });
  it("returns null outside the grid", () => {
    expect(sampleWind(field(2, () => 1, 0), meta, 2, 71.9, 27.2, 0)).toBeNull();
  });
});

describe("windFrom", () => {
  it("names a north-westerly", () => {
    expect(windFrom(3, -3).name).toBe("NW");
  });
});

describe("grid helpers", () => {
  it("builds the cell square from its id", () => {
    expect(cellPolygon(61, { lat0: 27, lon0: 72, step: 0.1, ncol: 60 })[0]).toEqual([72.1, 27.1]);
  });
  it("pairs a flat coordinate list", () => {
    expect(pairs([1, 2, 3, 4])).toEqual([[1, 2], [3, 4]]);
  });
});

describe("frpColor", () => {
  it("uses the cell breaks for the daily grid", async () => {
    const { frpColor } = await import("./layers");
    const { CELL_BREAKS, FRP_BREAKS } = await import("../state/layers");
    expect(frpColor(30, 255, CELL_BREAKS)).toEqual(frpColor(100, 255, FRP_BREAKS));
  });
});
