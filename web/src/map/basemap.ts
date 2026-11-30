// Free vector basemaps (no key): CARTO Positron for light, Dark Matter for dark.

export type Theme = "light" | "dark";

export const BASEMAP_STYLE: Record<Theme, string> = {
  light: "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
  dark: "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
};

export const DATA_ATTRIBUTION = [
  "Fires: NASA FIRMS",
  "Wind: Open-Meteo / ERA5",
  "PM2.5: OpenAQ, CAMS",
  "Land cover: ESA WorldCover 2021",
  "Boundaries: geoBoundaries",
].join(" · ");

export const INITIAL_VIEW = { center: [75.6, 30.0] as [number, number], zoom: 6.2 };
