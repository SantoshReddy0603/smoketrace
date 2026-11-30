// Distance, bearing and wind travel time from a clicked point to Delhi.
// Great-circle formulas on a sphere of radius 6371 km; good to well under 1% at this scale.

const R_KM = 6371;
export const DELHI: [number, number] = [77.209, 28.6139]; // lon, lat as in pipeline/config.py
const rad = (d: number) => (d * Math.PI) / 180;
const deg = (r: number) => (r * 180) / Math.PI;

export function distanceKm(a: [number, number], b: [number, number]): number {
  const [lon1, lat1] = a.map(rad);
  const [lon2, lat2] = b.map(rad);
  const h = Math.sin((lat2 - lat1) / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin((lon2 - lon1) / 2) ** 2;
  return 2 * R_KM * Math.asin(Math.sqrt(h));
}

// Initial bearing from a to b, degrees clockwise from north.
export function bearingDeg(a: [number, number], b: [number, number]): number {
  const [lon1, lat1] = a.map(rad);
  const [lon2, lat2] = b.map(rad);
  const y = Math.sin(lon2 - lon1) * Math.cos(lat2);
  const x = Math.cos(lat1) * Math.sin(lat2) - Math.sin(lat1) * Math.cos(lat2) * Math.cos(lon2 - lon1);
  return (deg(Math.atan2(y, x)) + 360) % 360;
}

export function compassName(d: number): string {
  const names = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
  return names[Math.round(d / 22.5) % 16];
}

// Hours for smoke to cover the distance on the part of the wind (u east, v north, m/s)
// that blows along the bearing to Delhi. Null when that part is too weak or points away.
export function travelHours(km: number, bearing: number, u: number, v: number, minSpeed = 0.5): number | null {
  const along = u * Math.sin(rad(bearing)) + v * Math.cos(rad(bearing));
  if (along < minSpeed) return null;
  return (km * 1000) / along / 3600;
}

const escape = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c] as string);

// Popup body for a map click: the attributes of what was clicked, then distance and
// bearing to Delhi and the travel time on the wind at that point, if a wind field is loaded.
export function popupHtml(lng: number, lat: number, attrs: string | null, wind: [number, number] | null, windLabel: string): string {
  const km = distanceKm([lng, lat], DELHI);
  const b = bearingDeg([lng, lat], DELHI);
  const lines = attrs ? [`<p class="popup-attrs">${escape(attrs).replace(/\n/g, "<br>")}</p>`] : [];
  lines.push(`<p><strong>${lat.toFixed(3)}° N, ${lng.toFixed(3)}° E</strong></p>`);
  lines.push(`<p>Delhi is ${km.toFixed(0)} km away, bearing ${b.toFixed(0)}° (${compassName(b)}).</p>`);
  if (!wind) {
    lines.push(`<p class="muted">No wind field loaded here; open Replay or Live for travel time.</p>`);
  } else {
    const speed = Math.hypot(wind[0], wind[1]);
    const h = travelHours(km, b, wind[0], wind[1]);
    lines.push(
      h === null
        ? `<p>${escape(windLabel)}: ${speed.toFixed(1)} m/s, not blowing towards Delhi.</p>`
        : `<p>${escape(windLabel)}: ${speed.toFixed(1)} m/s, smoke would reach Delhi in about ${h < 1 ? "<1" : h.toFixed(0)} h.</p>`,
    );
  }
  return lines.join("");
}
