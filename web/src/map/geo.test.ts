import { describe, expect, it } from "vitest";
import { DELHI, bearingDeg, compassName, distanceKm, popupHtml, travelHours } from "./geo";

describe("distance and bearing", () => {
  it("measures one degree of latitude as about 111 km", () => {
    expect(distanceKm([77, 28], [77, 29])).toBeCloseTo(111.2, 0);
  });
  it("points south-south-east from Ludhiana to Delhi", () => {
    const b = bearingDeg([75.857, 30.901], DELHI);
    expect(b).toBeCloseTo(152.5, 0);
    expect(compassName(b)).toBe("SSE");
    expect(distanceKm([75.857, 30.901], DELHI)).toBeGreaterThan(280);
  });
});

describe("travelHours", () => {
  it("uses the wind component along the bearing", () => {
    // 36 km due east with a 10 m/s westerly takes one hour
    expect(travelHours(36, 90, 10, 0)).toBeCloseTo(1, 5);
    // a crosswind gives no estimate
    expect(travelHours(36, 90, 0, 10)).toBeNull();
  });
});

describe("popupHtml", () => {
  it("escapes attributes and gives a travel time with a north-westerly wind", () => {
    const html = popupHtml(75.857, 30.901, "<b>Ludhiana</b>", [5, -5], "Wind");
    expect(html).toContain("&lt;b&gt;Ludhiana");
    expect(html).toMatch(/reach Delhi in about \d+ h/);
  });
  it("says when no wind is loaded", () => {
    expect(popupHtml(75.857, 30.901, null, null, "Wind")).toContain("No wind field");
  });
});
