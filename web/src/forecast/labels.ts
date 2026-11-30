// Readable names for the model codes and feature columns of pipeline/model.

export const MODEL_NAMES: Record<string, string> = {
  persistence: "Persistence (last 24 h mean)",
  xgb_met: "XGBoost, meteorology only",
  xgb_met_fire: "XGBoost, meteorology + fire",
  lstm: "LSTM, meteorology + fire",
  cams_raw: "CAMS forecast, raw",
  cams_corrected: "CAMS forecast, bias-corrected",
};

const MET: Record<string, string> = {
  u100: "East-west wind, 100 m",
  v100: "North-south wind, 100 m",
  ws10: "Wind speed, 10 m",
  blh: "Boundary layer height",
  blh_min: "Lowest boundary layer",
  t2m: "Temperature, 2 m",
  rh: "Relative humidity",
};

export function featureLabel(f: string): string {
  let m: RegExpMatchArray | null;
  if (f === "pm_now") return "PM2.5 now";
  if (f === "pm_mean24") return "PM2.5, last 24 h mean";
  if (f === "pm_change24") return "PM2.5 change over 24 h";
  if ((m = f.match(/^pm_lag(\d+)$/))) return `PM2.5 ${m[1]} h ago`;
  if ((m = f.match(/^ufi_next(\d+)$/))) return `Expected UFI, ${m[1] === "24" ? "next 24 h" : "24-48 h"}`;
  if ((m = f.match(/^ufi_past(\d+)$/))) return `UFI arrived, last ${m[1]} h`;
  if ((m = f.match(/^frp_ring(\d+)_24$/))) return `FRP within ${m[1]} km ring, 24 h`;
  if (f === "frp_all_24") return "FRP, whole study area, 24 h";
  if (f === "doy") return "Day of year";
  if (f === "hour_sin" || f === "hour_cos") return `Hour of day (${f.slice(5)})`;
  if ((m = f.match(/^(.+)_fc(\d+)$/))) return `${MET[m[1]] ?? m[1]}, ${m[2] === "24" ? "next 24 h" : "24-48 h"}`;
  if ((m = f.match(/^(.+)_mean24$/))) return `${MET[m[1]] ?? m[1]}, last 24 h`;
  return MET[f] ? `${MET[f]} now` : f;
}

export function featureGroup(f: string): "fire" | "met" | "pm" | "time" {
  if (f.startsWith("ufi") || f.startsWith("frp")) return "fire";
  if (f.startsWith("pm_")) return "pm";
  if (f === "doy" || f.startsWith("hour")) return "time";
  return "met";
}
