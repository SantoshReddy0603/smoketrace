// Methods view: the pipeline, the GIS operations and where each one shows in the app,
// the data sources with their licences, and the main limitations.

const STEPS = [
  { name: "Fetch", detail: "FIRMS VIIRS/MODIS, Open-Meteo ERA5 + forecast, CAMS, OpenAQ, geoBoundaries, WorldCover", crs: "as published" },
  { name: "Process", detail: "Clip to study states, confidence filter, cropland mask (class 40), sensor dedupe, 0.1° grid", crs: "EPSG:4326" },
  { name: "Geodatabase", detail: "DuckDB spatial (smog.duckdb) and a GeoPackage for QGIS", crs: "EPSG:4326" },
  { name: "Analyse", detail: "KDE, DBSCAN, Gi*, Moran's I, ellipses, zonal stats, rings, IDW/kriging, trajectories, lag", crs: "EPSG:32643" },
  { name: "Model", detail: "Persistence, XGBoost met-only and met + fire, LSTM, CAMS; SHAP", crs: "Delhi point" },
  { name: "Export", detail: "GeoJSON, PNG rasters warped to Web Mercator, compact replay files", crs: "EPSG:4326 / 3857" },
];

const OPS: [string, string, string][] = [
  ["Reprojection", "All distances, densities and clusters in UTM 43N (EPSG:32643); stored in WGS 84; drawn in Web Mercator", "Every view"],
  ["Clip and spatial join", "Fires clipped to Punjab, Haryana, Delhi and Chandigarh, then spatially joined to state and district for counts", "Analysis: fires by state, district choropleth"],
  ["Raster sampling / mask", "ESA WorldCover 2021 sampled at each fire; only cropland (class 40) kept", "All fire layers"],
  ["Gridding", "0.1° fishnet with daily and hourly fire counts and FRP", "Replay: fire grid"],
  ["Buffers", "50, 100, 200 and 300 km rings around Delhi; daily fires per ring", "Rings layer, Analysis ring chart"],
  ["Zonal statistics", "Fires per 1000 km² of cropland per district, Jenks classes, 2025 − 2023 change", "Analysis: districts, change"],
  ["Kernel density", "Gaussian KDE, Silverman bandwidth, 1 km cells, and the 2025 − 2023 difference", "Analysis: density layers"],
  ["Clustering", "DBSCAN per day, eps 2 km, 5 fires; hulls and FRP-weighted centroids", "Analysis: clusters; seeds for smoke paths"],
  ["Hot spots", "Getis-Ord Gi* on the 0.1° grid, queen contiguity, FDR at 90/95/99%", "Analysis: Gi* layer"],
  ["Spatial autocorrelation", "Global Moran's I per season, 999 permutations", "Analysis panel table"],
  ["Central tendency", "Mean centre and standard deviational ellipse; shift in km and bearing", "Analysis: ellipses and arrows"],
  ["Interpolation", "IDW (power 2) and ordinary kriging (spherical/exponential) with leave-one-out CV", "Analysis PM2.5 surface, Live surface"],
  ["Transport", "RK2 trajectories through hourly 100 m wind on a 0.5° grid, 48 h, 1 h step", "Replay and Live smoke paths"],
  ["Spatio-temporal", "Hourly replay of fires, wind and PM2.5; 0-96 h lag cross-correlation of the fire index and PM2.5", "Replay: UFI and PM2.5 series; Analysis: lag table"],
  ["Cartography", "Legends, scale bar, compass, cursor coordinates, popups with distance to Delhi", "Every map view"],
];

const SOURCES: [string, string, string][] = [
  ["Active fires (VIIRS SNPP, NOAA-20/21, MODIS)", "NASA FIRMS", "NASA open data, no restrictions; cite LANCE FIRMS"],
  ["Hourly wind, boundary layer, temperature, humidity", "Open-Meteo (ERA5 archive and forecast)", "CC BY 4.0; ERA5 contains Copernicus Climate Change Service information"],
  ["CAMS PM2.5 analysis and forecast", "Open-Meteo air-quality API (Copernicus CAMS)", "CC BY 4.0; Copernicus Atmosphere Monitoring Service licence"],
  ["Station PM2.5 (8118 and Delhi-NCR network)", "OpenAQ archive and v3 API (CPCB, DPCC, HSPCB, UPPCB stations)", "CC BY 4.0 for the OpenAQ platform; source agencies' terms apply"],
  ["Live CPCB stations", "data.gov.in real-time feed, with OpenAQ v3 as fallback", "Government Open Data License – India"],
  ["Cropland mask", "ESA WorldCover 10 m 2021 v200", "CC BY 4.0"],
  ["State and district boundaries", "geoBoundaries gbOpen, India ADM1 and ADM2", "ODbL (as listed for the India release)"],
  ["Basemap", "CARTO Positron and Dark Matter, OpenStreetMap data", "© OpenStreetMap contributors (ODbL), © CARTO"],
];

const LIMITS = [
  "Ground truth is one station (OpenAQ 8118, New Delhi). Other stations are used only for the interpolated surfaces.",
  "Satellites see a fire only at overpass time and not under thick cloud or smoke, so counts are a lower bound and burning between overpasses is missed.",
  "Smoke paths follow the 100 m wind on a 0.5° grid in two dimensions: no vertical mixing, deposition or chemistry.",
  "The test-season scores use reanalysis weather for the forecast window (a perfect weather forecast). The live forecast uses the Open-Meteo forecast and will be less accurate.",
  "Most fires are scattered, so DBSCAN leaves most of them as noise; those are seeded per 0.1° cell and overpass hour instead.",
  "CAMS underestimates station PM2.5 by about 60 µg/m³ in these seasons and does not reproduce the station timing.",
  "Station networks for the PM2.5 surfaces exist only for 2025 and 2026; the 2026 season is still in progress.",
  "The live fire filter uses a 0.005° raster that combines the state and cropland tests; it keeps within 1% of the build-stage count.",
];

export default function MethodsPage() {
  return (
    <div className="page-grid methods">
      <section className="card wide">
        <h2>Pipeline</h2>
        <ol className="pipeline" aria-label="Processing pipeline">
          {STEPS.map((s) => (
            <li key={s.name}>
              <strong>{s.name}</strong>
              <span>{s.detail}</span>
              <em>{s.crs}</em>
            </li>
          ))}
        </ol>
        <div className="pipeline-out">
          <div>
            <strong>Static site (Replay, Analysis, Forecast)</strong>
            <span>Reads web/public/data only, so it works with the API asleep</span>
          </div>
          <div>
            <strong>Live API (FastAPI)</strong>
            <span>FIRMS NRT every 15 min, Open-Meteo wind 3 h, CAMS 1 h, stations; kriging and the 24/48 h forecast on request</span>
          </div>
        </div>
        <p className="small muted">
          Coordinate systems: UTM zone 43N (EPSG:32643) for every distance, density and cluster; WGS 84 (EPSG:4326) for storage; Web Mercator (EPSG:3857) on this
          map. Study area 72-78° E, 27-33° N; season 1 Oct - 30 Nov; Delhi reference point 28.6139° N, 77.2090° E.
        </p>
      </section>

      <section className="card wide">
        <h2>GIS operations</h2>
        <div className="table-scroll">
          <table className="data-table text">
            <thead>
              <tr>
                <th>Operation</th>
                <th>How</th>
                <th>Where in the app</th>
              </tr>
            </thead>
            <tbody>
              {OPS.map(([op, how, where]) => (
                <tr key={op}>
                  <td>{op}</td>
                  <td>{how}</td>
                  <td>{where}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card wide">
        <h2>Data sources and licences</h2>
        <div className="table-scroll">
          <table className="data-table text">
            <thead>
              <tr>
                <th>Data</th>
                <th>Source</th>
                <th>Licence</th>
              </tr>
            </thead>
            <tbody>
              {SOURCES.map(([d, s, l]) => (
                <tr key={d}>
                  <td>{d}</td>
                  <td>{s}</td>
                  <td>{l}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card wide">
        <h2>Limitations</h2>
        <ul className="limits">
          {LIMITS.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </section>
    </div>
  );
}
