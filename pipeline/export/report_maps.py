"""Print-quality report maps and charts (PNG, 200 dpi) drawn with matplotlib.

Every map is drawn in EPSG:32643 (UTM 43N) so the scale bar is true length in km.
Inputs are the files the earlier stages already wrote (data/processed, the geodatabase,
api/data/fire_mask.npz); nothing is recomputed except the pre-cropland fire points for
the filter figure, which come from the raw 2024 SNPP file through the same cleaning
functions the build stage uses.

Run from smoketrace/:  python -m pipeline.export.report_maps [name ...]
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import geopandas as gpd
import mapclassify
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle
from pyproj import Transformer
from rasterio import features
from shapely.geometry import Point

from pipeline import config
from pipeline.analysis import common

OUT_DIR = config.FIGURES_DIR / "maps"
AN = config.ANALYSIS_DIR
DPI = 200
UTM = config.CRS_ANALYSIS
CRS_NOTE = "CRS: WGS 84 / UTM zone 43N (EPSG:32643)"
SEASONS = (2023, 2024, 2025)
PEAK_DAY = "2024-11-18"  # most clustered fires in one 2024 day

# Okabe-Ito colours (colourblind safe)
ORANGE, SKY, GREEN, VERMILION, BLUE, PURPLE, BLACK = (
    "#E69F00", "#56B4E9", "#009E73", "#D55E00", "#0072B2", "#CC79A7", "#222222")
SEASON_COLOUR = {2023: VERMILION, 2024: BLUE, 2025: GREEN, 2026: ORANGE}
STATE_FILL = {"Punjab": "#f1ead2", "Haryana": "#dfe9d5", "Delhi": "#f4c9c0", "Chandigarh": "#dddddd"}

SRC_FIRMS = "NASA FIRMS VIIRS SNPP 375 m (cleaned: nominal/high confidence, cropland)"
SRC_BOUNDS = "boundaries: geoBoundaries ADM1/ADM2"

HALO = [pe.withStroke(linewidth=2.5, foreground="white")]
_to_utm = Transformer.from_crs(config.CRS_STORAGE, UTM, always_xy=True)
_to_ll = Transformer.from_crs(UTM, config.CRS_STORAGE, always_xy=True)


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------
def delhi_xy() -> tuple[float, float]:
    return _to_utm.transform(config.DELHI_LON, config.DELHI_LAT)


def nice_length_km(width_m: float) -> int:
    """Round scale bar length (1, 2 or 5 x 10^n km) of roughly a fifth of the map width."""
    target = width_m / 1000 / 5
    mag = 10 ** math.floor(math.log10(target))
    return int(max([m for m in (1, 2, 5, 10) if m * mag <= target] or [1]) * mag)


def states_utm() -> gpd.GeoDataFrame:
    return common.study_states().to_crs(UTM)


def districts_utm() -> gpd.GeoDataFrame:
    return common.study_districts().to_crs(UTM)


def study_extent(pad_m: float = 20_000) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = states_utm().total_bounds
    return x0 - pad_m, y0 - pad_m - 40_000, x1 + pad_m, y1 + pad_m  # extra room at the foot for legend and scale bar


def lonlat_to_utm_grid(arr: np.ndarray, west: float, north: float, step: float, extent, cell_m=1500):
    """Resample a lon/lat raster (north-up, nearest) onto a UTM grid covering extent."""
    x0, y0, x1, y1 = extent
    xs = np.arange(x0 + cell_m / 2, x1, cell_m)
    ys = np.arange(y1 - cell_m / 2, y0, -cell_m)
    gx, gy = np.meshgrid(xs, ys)
    lon, lat = _to_ll.transform(gx, gy)
    col = np.floor((lon - west) / step).astype(int)
    row = np.floor((north - lat) / step).astype(int)
    ok = (row >= 0) & (row < arr.shape[0]) & (col >= 0) & (col < arr.shape[1])
    out = np.zeros(gx.shape, dtype=arr.dtype)
    out[ok] = arr[row[ok], col[ok]]
    return out


def cropland_background(extent) -> np.ndarray:
    """True where a 0.005 degree cell is cropland inside a study state (the live mask)."""
    z = np.load(config.PROJECT_ROOT / "api" / "data" / "fire_mask.npz")
    rows, cols = (int(v) for v in z["shape"])
    mask = np.unpackbits(z["bits"])[: rows * cols].reshape(rows, cols).astype(bool)
    return lonlat_to_utm_grid(mask, float(z["west"]), float(z["north"]), float(z["step"]), extent)


# ---------------------------------------------------------------------------
# Map furniture
# ---------------------------------------------------------------------------
def new_map(extent, figsize=(8, 8.4)):
    fig, ax = plt.subplots(figsize=figsize)
    x0, y0, x1, y1 = extent
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    return fig, ax


def graticule(ax, step_deg: float = 1.0) -> None:
    """Lon/lat lines every step_deg, labelled where they meet the left and bottom edges."""
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    xs = np.linspace(x0, x1, 200)
    ys = np.linspace(y0, y1, 200)
    lon_bottom, _ = _to_ll.transform(xs, np.full_like(xs, y0))
    _, lat_left = _to_ll.transform(np.full_like(ys, x0), ys)
    xt, xl, yt, yl = [], [], [], []
    for lon in np.arange(math.ceil(lon_bottom.min() / step_deg) * step_deg, lon_bottom.max(), step_deg):
        xt.append(float(np.interp(lon, lon_bottom, xs)))
        xl.append(f"{lon:g}°E")
        la = np.linspace(config.BBOX[1] - 2, config.BBOX[3] + 2, 50)
        gx, gy = _to_utm.transform(np.full_like(la, lon), la)
        ax.plot(gx, gy, color="#999999", lw=0.4, alpha=0.6, zorder=1)
    for lat in np.arange(math.ceil(lat_left.min() / step_deg) * step_deg, lat_left.max(), step_deg):
        yt.append(float(np.interp(lat, lat_left, ys)))
        yl.append(f"{lat:g}°N")
        lo = np.linspace(config.BBOX[0] - 2, config.BBOX[2] + 2, 50)
        gx, gy = _to_utm.transform(lo, np.full_like(lo, lat))
        ax.plot(gx, gy, color="#999999", lw=0.4, alpha=0.6, zorder=1)
    ax.set_xticks(xt, xl, fontsize=7)
    ax.set_yticks(yt, yl, fontsize=7)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)


def scale_bar(ax, length_km: int | None = None, x_frac: float = 0.04) -> None:
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    km = length_km or nice_length_km(x1 - x0)
    bx, by, h = x0 + x_frac * (x1 - x0), y0 + 0.045 * (y1 - y0), 0.008 * (y1 - y0)
    ax.add_patch(Rectangle((bx - 0.012 * (x1 - x0), by - 0.02 * (y1 - y0)), km * 1000 + 0.05 * (x1 - x0),
                           0.075 * (y1 - y0), fc="white", ec="none", alpha=0.75, zorder=9))
    for i in range(2):
        ax.add_patch(Rectangle((bx + i * km * 500, by), km * 500, h, fc=BLACK if i == 0 else "white",
                               ec=BLACK, lw=0.7, zorder=10))
    for dx, lab in ((0, "0"), (km * 1000, f"{km} km")):
        ax.text(bx + dx, by + h + 0.006 * (y1 - y0), lab, ha="center", va="bottom", fontsize=7, zorder=10)


def north_arrow(ax) -> None:
    ax.annotate("", xy=(0.93, 0.955), xytext=(0.93, 0.89), xycoords="axes fraction",
                arrowprops=dict(arrowstyle="-|>", color=BLACK, lw=1.6, mutation_scale=14), zorder=10)
    ax.text(0.93, 0.965, "N", transform=ax.transAxes, ha="center", va="bottom", fontsize=10,
            fontweight="bold", zorder=10)


def draw_states(ax, label=True, lw=0.9, fill=None) -> None:
    st = states_utm()
    if fill:
        st.plot(ax=ax, color=[STATE_FILL.get(s, "#ddd") for s in st["state"]], zorder=0.5)
    st.boundary.plot(ax=ax, color="#333333", lw=lw, zorder=3)
    if label:
        for _, r in st.iterrows():
            if r["state"] in ("Punjab", "Haryana"):
                p = r.geometry.representative_point()
                ax.text(p.x, p.y, r["state"].upper(), fontsize=8, color="#555555", ha="center",
                        style="italic", zorder=4, path_effects=HALO)


def mark_delhi(ax, label=True) -> None:
    x, y = delhi_xy()
    ax.plot(x, y, marker="*", ms=15, mfc="white", mec=BLACK, mew=1.2, zorder=8)
    if label:
        ax.annotate("Delhi", (x, y), xytext=(-40, -16), textcoords="offset points", fontsize=9,
                    fontweight="bold", zorder=8,
                    bbox=dict(fc="white", ec="none", alpha=0.7, pad=1))


DELHI_HANDLE = Line2D([], [], marker="*", ls="", mfc="white", mec=BLACK, ms=12, label="Delhi (28.614 N, 77.209 E)")


def finish(fig, ax, title: str, source: str, handles=None, legend_loc="lower left", subtitle: str | None = None,
           frame: bool = True, legend_title: str | None = None) -> None:
    ax.set_title(title, fontsize=12, fontweight="bold", loc="left", pad=8 if not subtitle else 22)
    if subtitle:
        ax.text(0, 1.012, subtitle, transform=ax.transAxes, fontsize=8.5, color="#444444", va="bottom")
    if handles:
        leg = ax.legend(handles=handles, loc=legend_loc, fontsize=7.5, framealpha=0.92, title=legend_title,
                        title_fontsize=8, borderpad=0.6)
        leg.set_zorder(12)
    footer(fig, source)


def footer(fig, source: str, extra_crs: bool = True) -> None:
    note = (CRS_NOTE + ". " if extra_crs else "") + "Source: " + source
    fig.text(0.01, 0.008, note, fontsize=6.5, color="#444444", ha="left", va="bottom", wrap=True)


def save(fig, name: str) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / name
    for ax in fig.axes:
        if ax.get_aspect() == 1.0:  # map axes carry graticule labels, not UTM axis titles
            ax.set_xlabel("")
            ax.set_ylabel("")
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white", pad_inches=0.15)
    plt.close(fig)
    print(f"[maps] {path.name}")
    return path


def base_map(extent=None, fill=False, figsize=(8, 8.4), step=1.0):
    ext = extent or study_extent()
    fig, ax = new_map(ext, figsize)
    graticule(ax, step)
    draw_states(ax, fill=STATE_FILL if fill else None)
    return fig, ax


# ---------------------------------------------------------------------------
# Maps
# ---------------------------------------------------------------------------
def ring_polys(radii=(50, 100, 200, 300)):
    x, y = delhi_xy()
    return {r: Point(x, y).buffer(r * 1000, 128) for r in radii}


def study_area() -> Path:
    ext = (_to_utm.transform(config.BBOX[0], 27.0)[0] - 10_000, _to_utm.transform(77, config.BBOX[1])[1] - 10_000,
           _to_utm.transform(config.BBOX[2], 33.0)[0] + 10_000, _to_utm.transform(77, config.BBOX[3])[1] + 10_000)
    fig, ax = new_map(ext)
    graticule(ax)
    st = states_utm()
    st.plot(ax=ax, color=[STATE_FILL[s] for s in st["state"]], zorder=0.5)
    districts_utm().boundary.plot(ax=ax, color="#8c8c8c", lw=0.4, zorder=2)
    st.boundary.plot(ax=ax, color="#222222", lw=1.1, zorder=3)
    for r, poly in ring_polys().items():
        xs, ys = poly.exterior.xy
        ax.plot(xs, ys, color=BLUE, ls="--", lw=1.0, zorder=4)
        k = len(xs) * 5 // 8  # point on the ring north-west of Delhi
        ax.text(xs[k], ys[k], f"{r} km", color=BLUE, fontsize=8, fontweight="bold", ha="right", va="bottom", zorder=5, bbox=dict(fc="white", ec="none", alpha=0.7, pad=0.5))
    bx = [_to_utm.transform(lo, la) for lo, la in
          ((72, 27), (78, 27), (78, 33), (72, 33), (72, 27))]
    ax.plot([p[0] for p in bx], [p[1] for p in bx], color=VERMILION, lw=1.4, ls=":", zorder=6)
    for _, r in st.iterrows():
        if r["state"] in ("Punjab", "Haryana"):
            p = r.geometry.representative_point()
            dy = -30000 if r["state"] == "Haryana" else 0  # keep clear of the 100 km ring label
            ax.text(p.x, p.y + dy, r["state"].upper(), fontsize=9, color="#444444", ha="center", style="italic", zorder=5)
    mark_delhi(ax)
    handles = [Patch(fc=STATE_FILL["Punjab"], ec="#222", label="Punjab"), Patch(fc=STATE_FILL["Haryana"], ec="#222", label="Haryana"),
               Patch(fc=STATE_FILL["Delhi"], ec="#222", label="Delhi NCT"),
               Line2D([], [], color="#8c8c8c", lw=0.6, label="District boundary (55)"),
               Line2D([], [], color=BLUE, ls="--", label="Distance rings from Delhi"),
               Line2D([], [], color=VERMILION, ls=":", lw=1.4, label="Study bbox 72-78 E, 27-33 N"), DELHI_HANDLE]
    scale_bar(ax)
    north_arrow(ax)
    finish(fig, ax, "Study area: Punjab, Haryana and Delhi", f"{SRC_BOUNDS}; rings buffered in UTM 43N.", handles,
           "lower left" if False else "upper left", legend_title="Legend")
    return save(fig, "study_area.png")


def cropland_filter_2024() -> Path:
    from pipeline.fetch import worldcover
    from pipeline.process import clean, fire_rules

    states, districts = common.study_states(), common.study_districts()
    raw = clean.load_raw_fires(2024)
    raw = raw[raw["source"] == "snpp"]
    df = raw[fire_rules.confidence_ok(raw)]
    df = clean.attach_admin(fire_rules.add_utm(df), states, districts)
    df = fire_rules.drop_overpass_duplicates(df)
    tiles = [worldcover.tile_path(t) for t in config.WORLDCOVER_TILES]
    df = clean.cropland_fraction(df, tiles)
    keep = df["cropland_frac"] >= config.CROPLAND_MIN_FRACTION
    n, k = len(df), int(keep.sum())
    ext = study_extent()
    crop = cropland_background(ext)
    fig, axes = plt.subplots(1, 2, figsize=(11, 7.4))
    for ax, after in zip(axes, (False, True)):
        ax.set_xlim(ext[0], ext[2])
        ax.set_ylim(ext[1], ext[3])
        ax.set_aspect("equal")
        graticule(ax, 2.0)
        ax.imshow(crop, extent=(ext[0], ext[2], ext[1], ext[3]), origin="upper",
                  cmap=ListedColormap(["none", "#cfe3c4"]), interpolation="nearest", zorder=0.6)
        draw_states(ax, label=False, lw=0.8)
        pts = df[keep] if after else df
        ax.scatter(pts["x_utm"], pts["y_utm"], s=1.2, c=BLUE, lw=0, alpha=0.5, zorder=5)
        if not after:
            drop = df[~keep]
            ax.scatter(drop["x_utm"], drop["y_utm"], s=7, c=VERMILION, marker="x", lw=0.6, zorder=6)
        mark_delhi(ax, label=False)
        if after:
            scale_bar(ax, 100)
        ax.set_title(f"After the cropland filter: {k:,} fires" if after else f"Before: {n:,} fires in the study states",
                     fontsize=10.5, loc="left")
    north_arrow(axes[1])
    fig.suptitle(f"VIIRS SNPP fires, Oct-Nov 2024, before and after the WorldCover cropland filter ({k / n:.1%} kept)",
                 fontsize=12, fontweight="bold", x=0.01, ha="left", y=0.98)
    handles = [Line2D([], [], marker="o", ls="", color=BLUE, ms=4, label="Fire detection kept"),
               Line2D([], [], marker="x", ls="", color=VERMILION, ms=6, label=f"Removed: under 50% cropland ({n - k})"),
               Patch(fc="#cfe3c4", label="Cropland (WorldCover class 40, 0.005 deg cells)"), DELHI_HANDLE]
    fig.legend(handles=handles, loc="lower center", ncol=4, fontsize=8, frameon=False, bbox_to_anchor=(0.5, 0.035))
    footer(fig, f"{SRC_FIRMS}; ESA WorldCover 2021 v200 (cropland share within 375 m of each fire >= 50%); {SRC_BOUNDS}.")
    fig.tight_layout(rect=(0, 0.09, 1, 0.95))
    return save(fig, "cropland_filter_2024.png")


def state_mask_for(src) -> np.ndarray:
    return features.rasterize(((g, 1) for g in states_utm().geometry), out_shape=src.shape,
                              transform=src.transform, fill=0, dtype="uint8").astype(bool)


def raster_map(name, tif, title, cmap, vmin, vmax, unit, subtitle, out, extend="max", positive_only=False) -> Path:
    with rasterio.open(AN / f"{tif}.tif") as src:
        arr = src.read(1).astype(float)
        mask = state_mask_for(src)
        b = src.bounds
    arr = np.where(mask, arr, np.nan)
    if positive_only:
        arr = np.where(arr < 0.005 * vmax, np.nan, arr)
    fig, ax = base_map()
    im = ax.imshow(arr, extent=(b.left, b.right, b.bottom, b.top), origin="upper", cmap=cmap,
                   vmin=vmin, vmax=vmax, zorder=2, interpolation="nearest")
    draw_states(ax, label=False, lw=0.9)
    mark_delhi(ax)
    cb = fig.colorbar(im, ax=ax, shrink=0.55, pad=0.02, extend=extend)
    cb.set_label(unit, fontsize=8)
    cb.ax.tick_params(labelsize=7)
    scale_bar(ax, x_frac=0.62)
    north_arrow(ax)
    finish(fig, ax, title, f"{SRC_FIRMS}; Gaussian KDE, 1 km cells; {SRC_BOUNDS}.", [DELHI_HANDLE], "lower right",
           subtitle=subtitle)
    return save(fig, out)


def kde(year: int) -> Path:
    summary = json.loads((AN / "summary.json").read_text())
    peak = summary["kde"]["peak_fires_per_km2"][str(year)]
    bw = summary["kde"]["bandwidth_km"]
    n = summary["fires"][str(year)]
    return raster_map(f"kde_{year}", f"kde_{year}", f"Fire density, {year} season (1 Oct - 30 Nov)", "magma_r", 0, 1.2,
                      "Fires per km$^2$ (colour scale capped at 1.2; same for all years)",
                      f"{n:,} fires; Gaussian KDE bandwidth {bw:.1f} km (Silverman); peak {peak:.2f} fires/km$^2$",
                      f"kde_{year}.png", positive_only=True)


def kde_diff() -> Path:
    peak = json.loads((AN / "summary.json").read_text())["kde"]["peak_fires_per_km2"]
    return raster_map("kde_diff", "kde_diff_2025_2023", "Change in fire density, 2025 minus 2023", "RdBu_r", -1.0, 1.0,
                      "Change in fires per km$^2$ (blue = fewer fires in 2025; capped at +/-1.0)",
                      f"Difference of the two KDE rasters; the 2023 peak was {peak['2023']:.2f} fires/km$^2$, 2025 only {peak['2025']:.2f}",
                      "kde_diff_2025_2023.png", extend="both", positive_only=False)


GI_COLOURS = {-3: "#08519c", -2: "#4292c6", -1: "#9ecae1", 0: "#f2f2f2", 1: "#fdd49e", 2: "#fc8d59", 3: "#b30000"}
GI_LABELS = {3: "Hot spot, 99%", 2: "Hot spot, 95%", 1: "Hot spot, 90%", 0: "Not significant",
             -1: "Cold spot, 90%", -2: "Cold spot, 95%", -3: "Cold spot, 99%"}


def gistar(year: int) -> Path:
    hot = gpd.read_parquet(AN / "hotspots.parquet")
    hot = hot[hot["season"] == year].to_crs(UTM)
    moran = pd.read_csv(AN / "moran.csv").set_index("season").loc[year]
    fig, ax = base_map()
    colours = hot["gi_class"].map(GI_COLOURS)
    hot.plot(ax=ax, color=colours, edgecolor="#bbbbbb", linewidth=0.1, zorder=2)
    draw_states(ax, label=False)
    mark_delhi(ax)
    present = sorted(hot["gi_class"].unique(), reverse=True)
    handles = [Patch(fc=GI_COLOURS[c], ec="#777", label=GI_LABELS[c]) for c in present] + [DELHI_HANDLE]
    scale_bar(ax, x_frac=0.62)
    north_arrow(ax)
    finish(fig, ax, f"Getis-Ord Gi* fire hot and cold spots, {year}",
           f"{SRC_FIRMS}; 0.1 deg grid, queen weights, FDR 0.05; {SRC_BOUNDS}.", handles,
           subtitle=f"Moran's I = {moran['moran_i']:.2f} (p = {moran['p_sim']:.3f}); {int(moran['hot_cells'])} hot and "
                    f"{int(moran['cold_cells'])} cold cells of {int(moran['cells'])}", legend_title="Fire count class")
    return save(fig, f"gistar_{year}.png")


JENKS_COLOURS = ["#f2f2f2", "#ffffb2", "#fecc5c", "#fd8d3c", "#e31a1c", "#800026"]


def choropleth(year: int) -> Path:
    stats = pd.read_parquet(AN / "districts.parquet")
    summary = json.loads((AN / "summary.json").read_text())
    breaks = summary["zonal"]["jenks_breaks_per_1000km2_crop"]
    d = districts_utm().merge(stats[stats["season"] == year][["district", "state_iso", "fires", "fires_per_1000km2_crop",
                                                           "jenks_class"]], on=["district", "state_iso"], how="left")
    fig, ax = base_map()
    d.plot(ax=ax, color=d["jenks_class"].fillna(0).astype(int).map(dict(enumerate(JENKS_COLOURS))),
           edgecolor="#777777", linewidth=0.3, zorder=2)
    draw_states(ax, label=False, lw=1.0)
    mark_delhi(ax)
    labs = ["No fires"] + [f"{lo:.0f} - {hi:.0f}" if lo else f"up to {hi:.0f}" for lo, hi in zip([0] + breaks[:-1], breaks)]
    handles = [Patch(fc=c, ec="#777", label=lab) for c, lab in zip(JENKS_COLOURS, labs)] + [DELHI_HANDLE]
    scale_bar(ax, x_frac=0.62)
    north_arrow(ax)
    top = d.sort_values("fires", ascending=False).iloc[0]
    finish(fig, ax, f"Fires per 1000 km$^2$ of cropland by district, {year}",
           f"{SRC_FIRMS}; WorldCover cropland area; Jenks natural breaks (k=5, common to all years); {SRC_BOUNDS}.",
           handles, legend_title="Fires per 1000 km$^2$ cropland",
           subtitle=f"{int(d['fires'].sum()):,} fires in {len(d)} districts; most: {top['district']} ({int(top['fires']):,})")
    return save(fig, f"choropleth_{year}.png")


def choropleth_change() -> Path:
    ch = pd.read_csv(AN / "district_change.csv")
    d = districts_utm().merge(ch, on=["district", "state_iso"], how="left")
    vals = d["density_change"].fillna(0)
    nb = mapclassify.NaturalBreaks(vals.to_numpy(), k=6)
    cls = np.asarray(nb.yb)
    lows = [vals.min()] + [float(b) for b in nb.bins[:-1]]
    big = max(abs(vals.min()), abs(vals.max()))
    mids = [(lo + hi) / 2 for lo, hi in zip(lows, nb.bins)]
    cols = plt.get_cmap("RdBu_r")([0.5 + 0.5 * m / big for m in mids])  # white sits at zero change
    fig, ax = base_map()
    d.plot(ax=ax, color=[cols[i] for i in cls], edgecolor="#777777", linewidth=0.3, zorder=2)
    draw_states(ax, label=False, lw=1.0)
    mark_delhi(ax)
    labs = [f"{lo:.0f} to {hi:.0f}" for lo, hi in zip(lows, nb.bins)]
    handles = [Patch(fc=c, ec="#777", label=l) for c, l in zip(cols, labs)] + [DELHI_HANDLE]
    scale_bar(ax, x_frac=0.62)
    north_arrow(ax)
    finish(fig, ax, "Change in fire density by district, 2025 minus 2023",
           f"{SRC_FIRMS}; WorldCover cropland area; Jenks natural breaks (k=6); {SRC_BOUNDS}.", handles,
           legend_title="Change per 1000 km$^2$ cropland",
           subtitle=f"Fires fell from {int(d['fires_2023'].sum()):,} to {int(d['fires_2025'].sum()):,} "
                    f"({(d['fires_2025'].sum() / d['fires_2023'].sum() - 1) * 100:.0f}%); blue = decrease")
    return save(fig, "choropleth_change.png")


def bearing_label(deg: float) -> str:
    pts = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return f"{deg:.0f}° {pts[int((deg + 22.5) // 45) % 8]}"


def ellipses() -> Path:
    el = gpd.read_parquet(AN / "ellipses.parquet").to_crs(UTM)
    fig, axes = plt.subplots(1, 2, figsize=(12, 7.4), gridspec_kw={"width_ratios": [1, 1]})
    ax = axes[0]
    ext = study_extent()
    ax.set_xlim(ext[0], ext[2])
    ax.set_ylim(ext[1], ext[3])
    ax.set_aspect("equal")
    graticule(ax)
    draw_states(ax)
    for _, r in el.iterrows():
        c = SEASON_COLOUR[int(r["season"])]
        ls = "--" if r["season"] == 2026 else "-"
        x, y = r.geometry.exterior.xy
        ax.plot(x, y, color=c, lw=1.8, ls=ls, zorder=5)
        ax.plot(r["mean_x"], r["mean_y"], "o", color=c, mec="white", ms=7, zorder=6)
    mark_delhi(ax)
    scale_bar(ax, x_frac=0.62)
    north_arrow(ax)
    ax.set_title("Standard deviational ellipses (1 SD)", loc="left", fontsize=10.5)
    # zoomed panel on the mean centres
    z = axes[1]
    base = el[el["season"] == 2023].iloc[0]
    z.set_aspect("equal")
    half = 22_000
    cx, cy = el["mean_x"].mean(), el["mean_y"].mean()
    z.set_xlim(cx - half, cx + half)
    z.set_ylim(cy - half, cy + half)
    z.grid(color="#cccccc", lw=0.5)
    z.set_xticks([])
    z.set_yticks([])
    for _, r in el.iterrows():
        yr = int(r["season"])
        c = SEASON_COLOUR[yr]
        z.plot(r["mean_x"], r["mean_y"], "o", color=c, mec="white", ms=11, zorder=6)
        tag = f"{yr} (base)" if yr == 2023 else f"{yr}: {r['shift_km']:.1f} km, {bearing_label(r['shift_bearing_deg'])}"
        z.annotate(tag, (r["mean_x"], r["mean_y"]), xytext=(9, -3), textcoords="offset points", fontsize=9, color=c,
                   fontweight="bold", bbox=dict(fc="white", ec="none", alpha=0.8, pad=1), zorder=8)
        if yr != 2023:
            z.annotate("", xy=(r["mean_x"], r["mean_y"]), xytext=(base["mean_x"], base["mean_y"]),
                       arrowprops=dict(arrowstyle="-|>", color=c, lw=1.6), zorder=5)
    scale_bar(z, 10)
    north_arrow(z)
    z.set_title("Mean centres, shift from 2023 (arrow: km, bearing)", loc="left", fontsize=10.5)
    handles = [Line2D([], [], color=SEASON_COLOUR[s], lw=2, ls="--" if s == 2026 else "-", marker="o",
                      label=f"{s}" + (" (live, to date)" if s == 2026 else "")) for s in el["season"].astype(int)]
    handles.append(DELHI_HANDLE)
    ax.legend(handles=handles, loc="lower left", fontsize=7.5, framealpha=0.92, title="Season mean centre and ellipse",
              title_fontsize=8).set_zorder(12)
    rows = "; ".join(f"{int(r['season'])}: {r['major_km']:.0f} x {r['minor_km']:.0f} km, {r['rotation_deg']:.0f}°"
                     for _, r in el.iterrows())
    fig.suptitle("Where the fires are centred: mean centre and standard deviational ellipse per season",
                 fontsize=12, fontweight="bold", x=0.01, ha="left", y=0.98)
    fig.text(0.01, 0.925, "Ellipse axes (major x minor, rotation): " + rows, fontsize=8, color="#444")
    footer(fig, f"{SRC_FIRMS}; ellipses and centres computed in UTM 43N; {SRC_BOUNDS}.")
    fig.tight_layout(rect=(0, 0.03, 1, 0.91))
    return save(fig, "ellipses.png")


def zoom_inset(ax, fires, cl, cx) -> None:
    """Enlarged window on the densest group of clusters, outlined on the main map."""
    near = ((cx.x.values[:, None] - cx.x.values[None, :]) ** 2 + (cx.y.values[:, None] - cx.y.values[None, :]) ** 2) < 25_000**2
    i = int(near.sum(axis=1).argmax())
    x, y, half = cx.x.values[i], cx.y.values[i], 25_000
    ax.add_patch(Rectangle((x - half, y - half), 2 * half, 2 * half, fill=False, ec=BLACK, lw=1.0, zorder=9))
    ins = ax.inset_axes([0.02, 0.1, 0.36, 0.36], zorder=11)
    ins.set_xlim(x - half, x + half)
    ins.set_ylim(y - half, y + half)
    ins.set_aspect("equal")
    ins.scatter(fires["x_utm"], fires["y_utm"], s=16, c="#888888", lw=0, alpha=0.8)
    cl.plot(ax=ins, facecolor=ORANGE, edgecolor=VERMILION, alpha=0.8, lw=2.0)
    ins.scatter(cx.x, cx.y, s=np.clip(cl["frp_sum"] / 6, 20, 220), c=BLUE, edgecolor="white", lw=0.8, zorder=7)
    ins.set_xticks([])
    ins.set_yticks([])
    ins.set_xlabel("")
    ins.set_ylabel("")
    ins.set_title("Zoom, 50 km window", fontsize=7.5, pad=2)
    for sp in ins.spines.values():
        sp.set_linewidth(1.0)


def dbscan_peak_day() -> Path:
    cl = gpd.read_parquet(AN / "clusters.parquet")
    cl = cl[(cl["season"] == 2024) & (cl["date"].astype(str) == PEAK_DAY)].to_crs(UTM)
    fires = common.load_fires((2024,))
    fires = fires[fires["acq_date"].astype(str) == PEAK_DAY]
    cx = gpd.GeoSeries.from_xy(cl["lon"], cl["lat"], crs=config.CRS_STORAGE).to_crs(UTM)
    xs = list(fires["x_utm"]) + list(cx.x)
    ys = list(fires["y_utm"]) + list(cx.y)
    pad = 40_000
    ext = (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
    w, h = ext[2] - ext[0], ext[3] - ext[1]  # square window so the map is not a sliver
    side = max(w, h)
    mx, my = (ext[0] + ext[2]) / 2, (ext[1] + ext[3]) / 2
    ext = (mx - side / 2, my - side / 2 - 0.16 * side, mx + side / 2, my + side / 2)
    fig, ax = new_map(ext)
    graticule(ax, 1.0)
    districts_utm().boundary.plot(ax=ax, color="#bbbbbb", lw=0.4, zorder=1.5)
    draw_states(ax, label=False)
    ax.scatter(fires["x_utm"], fires["y_utm"], s=14, c="#888888", lw=0, alpha=0.7, zorder=4)
    cl.plot(ax=ax, facecolor=ORANGE, edgecolor=VERMILION, alpha=0.8, lw=2.0, zorder=5)
    ax.scatter(cx.x, cx.y, s=np.clip(cl["frp_sum"] / 6, 20, 220), c=BLUE, edgecolor="white", lw=0.8, zorder=7)
    if ext[0] < delhi_xy()[0] < ext[2] and ext[1] < delhi_xy()[1] < ext[3]:
        mark_delhi(ax)
    handles = [Line2D([], [], marker="o", ls="", color="#888888", ms=4, label=f"Fire detection ({len(fires)})"),
               Patch(fc=ORANGE, ec=VERMILION, alpha=0.6, label=f"DBSCAN cluster hull ({len(cl)})"),
               Line2D([], [], marker="o", ls="", color=BLUE, mec="white", ms=8, label="Cluster centroid (size = FRP sum)")]
    zoom_inset(ax, fires, cl, cx)
    scale_bar(ax, x_frac=0.42)
    north_arrow(ax)
    finish(fig, ax, f"DBSCAN fire clusters on the 2024 peak day, {PEAK_DAY}",
           f"{SRC_FIRMS}; DBSCAN in UTM 43N (eps 2 km, min 5 fires); {SRC_BOUNDS}.", handles, "lower right",
           subtitle=f"{int(cl['n_fires'].sum())} of {len(fires)} detections fall in {len(cl)} clusters; the rest are noise "
                    f"({1 - cl['n_fires'].sum() / len(fires):.0%})")
    return save(fig, "dbscan_peak_day.png")


def trajectories_peak_day() -> Path:
    seeds = pd.read_parquet(AN / "seed_hits.parquet")
    seeds = seeds[(seeds["season"] == 2024) & (seeds["release_utc"].dt.strftime("%Y-%m-%d") == PEAK_DAY)]
    traj = pd.read_parquet(AN / "traj_forward.parquet")
    traj = traj[(traj["season"] == 2024) & traj["traj_id"].isin(seeds["seed_id"])]
    hit = dict(zip(seeds["seed_id"], seeds["hit"]))
    ext = study_extent()
    fig, ax = base_map()
    buf = ring_polys((50,))[50]
    bx, by = buf.exterior.xy
    ax.fill(bx, by, color=SKY, alpha=0.35, zorder=2)
    ax.plot(bx, by, color="#003f6b", lw=2.2, zorder=8)
    n_hit = int(seeds["hit"].sum())
    for tid, g in traj.groupby("traj_id"):
        g = g.sort_values("step")
        x, y = _to_utm.transform(g["lon"].to_numpy(), g["lat"].to_numpy())
        if hit[tid]:
            continue
        ax.plot(x, y, color="#9a9a9a", lw=0.5, alpha=0.7, zorder=4)
    for tid, g in traj.groupby("traj_id"):
        if not hit[tid]:
            continue
        g = g.sort_values("step")
        x, y = _to_utm.transform(g["lon"].to_numpy(), g["lat"].to_numpy())
        ax.plot(x, y, color=VERMILION, lw=0.8, alpha=0.45, zorder=5)
    sx, sy = _to_utm.transform(seeds["lon"].to_numpy(), seeds["lat"].to_numpy())
    ax.scatter(sx[~seeds["hit"].to_numpy()], sy[~seeds["hit"].to_numpy()], s=5, c="#555555", zorder=6)
    ax.scatter(sx[seeds["hit"].to_numpy()], sy[seeds["hit"].to_numpy()], s=9, c=VERMILION, edgecolor="white", lw=0.3, zorder=7)
    draw_states(ax, label=False)
    mark_delhi(ax)
    med = seeds.loc[seeds["hit"], "hours_to_delhi"].median()
    handles = [Line2D([], [], color=VERMILION, lw=1.5, label=f"Trajectory entering the Delhi buffer ({n_hit})"),
               Line2D([], [], color="#9a9a9a", lw=1, label=f"Trajectory missing Delhi ({len(seeds) - n_hit})"),
               Line2D([], [], marker="o", ls="", color=VERMILION, ms=5, label="Release point (fire cell)"),
               Patch(fc=SKY, ec=BLUE, alpha=0.5, label="50 km Delhi buffer"), DELHI_HANDLE]
    scale_bar(ax, x_frac=0.62)
    north_arrow(ax)
    finish(fig, ax, f"Forward smoke trajectories released on {PEAK_DAY} (48 h)",
           f"{SRC_FIRMS}; ERA5-based wind via Open-Meteo, 0.5 deg grid, RK2 advection; {SRC_BOUNDS}.", handles,
           subtitle=f"{n_hit} of {len(seeds)} releases reach Delhi, median transit {med:.0f} h on this day; "
                    f"daily UFI {ufi_on(PEAK_DAY):,.0f} (sum of FRP of arriving seeds)")
    return save(fig, "trajectories_peak_day.png")


def ufi_on(day: str) -> float:
    u = pd.read_csv(AN / "ufi_daily.csv")
    return float(u[(u["season"] == 2024) & (u["date"] == day)]["ufi"].iloc[0])


def pm25_interpolation() -> Path:
    cv = pd.read_csv(AN / "interp_cv.csv")
    cv = cv[(cv["season"] == 2025) & (cv["target"] == "season mean")].set_index("method")
    stations = pd.read_csv(AN / "pm_stations.csv")
    stations = stations[(stations["season"] == 2025) & (stations["surface"] == "season")]
    sx, sy = _to_utm.transform(stations["lon"].to_numpy(), stations["lat"].to_numpy())
    layers = [("idw", "IDW (power 2)", f"LOOCV RMSE {cv.loc['idw', 'rmse']:.1f} ug/m$^3$"),
              ("kriging", "Ordinary kriging (exponential variogram)",
               f"LOOCV RMSE {cv.loc['ok_exponential', 'rmse']:.1f} ug/m$^3$")]
    fig = plt.figure(figsize=(13, 7.6))
    grid = fig.add_gridspec(1, 3, width_ratios=[1, 1, 0.04], wspace=0.12)
    axes = [fig.add_subplot(grid[0, 0]), fig.add_subplot(grid[0, 1])]
    dis = districts_utm()
    vmin, vmax = 130, 280
    for ax, (key, name, rmse) in zip(axes, layers):
        with rasterio.open(AN / f"pm_2025_season_{key}.tif") as src:
            a = src.read(1)
            b = src.bounds
        ax.set_xlim(b.left - 3000, b.right + 3000)
        ax.set_ylim(b.bottom - 3000, b.top + 3000)
        ax.set_aspect("equal")
        im = ax.imshow(a, extent=(b.left, b.right, b.bottom, b.top), origin="upper", cmap="YlOrRd", vmin=vmin, vmax=vmax,
                       zorder=1)
        dis.boundary.plot(ax=ax, color="#555555", lw=0.5, zorder=3)
        states_utm().boundary.plot(ax=ax, color="black", lw=1.2, zorder=4)
        ax.scatter(sx, sy, c=stations["pm25"], cmap="YlOrRd", vmin=vmin, vmax=vmax, edgecolor="black", s=30, lw=0.8,
                   zorder=6)
        mark_delhi(ax, label=False)
        graticule(ax, 0.25)
        ax.set_title(f"{name}\n{rmse}", fontsize=10.5, loc="left")
        scale_bar(ax, 10)
        north_arrow(ax)
    cb = fig.colorbar(im, cax=fig.add_subplot(grid[0, 2]), extend="both")
    cb.set_label("Mean PM2.5, 1 Oct - 30 Nov 2025 (ug/m$^3$)", fontsize=8)
    handles = [Line2D([], [], marker="o", ls="", mfc="#fd8d3c", mec="black", ms=6,
                      label=f"CPCB/DPCC station ({len(stations)}), fill = observed mean"),
               Line2D([], [], color="black", lw=1.2, label="State boundary (Delhi, Haryana)"),
               Line2D([], [], color="#555555", lw=0.6, label="District boundary"), DELHI_HANDLE]
    fig.legend(handles=handles, loc="lower center", ncol=4, fontsize=8, frameon=False, bbox_to_anchor=(0.5, 0.035))
    fig.suptitle("PM2.5 surface over Delhi-NCR, season mean 2025: IDW vs kriging", fontsize=12, fontweight="bold",
                 x=0.01, ha="left", y=0.98)
    footer(fig, "OpenAQ v3 API, CPCB/DPCC stations (hourly, >=75% coverage); leave-one-out cross-validation over "
                f"{int(cv.loc['idw', 'stations'])} stations; {SRC_BOUNDS}.")
    fig.subplots_adjust(top=0.84, bottom=0.14, left=0.05, right=0.95)
    return save(fig, "pm25_interpolation.png")


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def chart_footer(fig, source: str) -> None:
    fig.text(0.01, 0.005, "Source: " + source, fontsize=6.5, color="#444444", ha="left", va="bottom")


def rings_stacked_area() -> Path:
    r = pd.read_csv(AN / "ring_daily.csv", parse_dates=["acq_date"])
    cols = [("ring_50", "0-50 km", "#7f0000"), ("ring_100", "50-100 km", VERMILION), ("ring_200", "100-200 km", ORANGE),
            ("ring_300", "200-300 km", SKY)]
    fig, axes = plt.subplots(3, 1, figsize=(9, 9), sharex=False)
    for ax, yr in zip(axes, SEASONS):
        d = r[r["season"] == yr].set_index("acq_date")
        ax.stackplot(d.index, *[d[c] for c, _, _ in cols], labels=[l for _, l, _ in cols], colors=[c for _, _, c in cols],
                     linewidth=0)
        ax.set_ylabel("Fires per day (VIIRS detections)", fontsize=8)
        ax.set_title(f"{yr}: {int(d[[c for c, _, _ in cols]].sum().sum()):,} fires within 300 km; {int(d['ring_50'].sum() + d['ring_100'].sum()):,} within 100 km",
                     loc="left", fontsize=10)
        ax.grid(axis="y", color="#dddddd", lw=0.5)
        ax.margins(x=0)
        ax.tick_params(labelsize=8)
    axes[-1].set_xlabel("Date (UTC acquisition day)", fontsize=9)
    axes[0].legend(title="Distance from Delhi", fontsize=8, title_fontsize=8, loc="upper right", ncol=2)
    fig.suptitle("Daily fire counts by distance ring around Delhi", fontsize=12, fontweight="bold", x=0.01, ha="left")
    chart_footer(fig, f"{SRC_FIRMS}. Rings are non-overlapping bands buffered in UTM 43N; y-axes differ between panels.")
    fig.tight_layout(rect=(0, 0.02, 1, 0.97))
    return save(fig, "rings_stacked_area.png")


def lag_chart() -> Path:
    c = pd.read_csv(AN / "lag_curves.csv")
    s = pd.read_csv(AN / "lag_summary.csv")
    sel = lambda f, det: c[(c.fire == f) & (c.target == "pm25") & (c.stratum == "all") & (c.detrended == det)]
    peak = s[(s.fire == "ufi_arrival") & (s.target == "pm25") & (~s.detrended) & (s.stratum == "all")].iloc[0]
    fig, ax = plt.subplots(figsize=(9, 5.6))
    u = sel("ufi_arrival", False)
    ax.fill_between(u["lag_h"], u["lo"], u["hi"], color=BLUE, alpha=0.2, lw=0, label="UFI: 95% block-bootstrap interval")
    ax.plot(u["lag_h"], u["r"], color=BLUE, lw=2, label="UFI (timed by arrival)")
    d = sel("ufi_arrival", True)
    ax.plot(d["lag_h"], d["r"], color=BLUE, lw=1.3, ls="--", label="UFI, 15-day trend removed")
    b = sel("frp_bound", False)
    ax.plot(b["lag_h"], b["r"], color=VERMILION, lw=1.5, label="FRP of hitting seeds (timed by burning)")
    a = sel("frp_all", False)
    ax.plot(a["lag_h"], a["r"], color="#777777", lw=1.5, label="All FRP in study area")
    ax.axvspan(peak["peak_lag_lo"], peak["peak_lag_hi"], color=ORANGE, alpha=0.25, label="95% interval of UFI peak lag")
    ax.axvline(peak["peak_lag_h"], color=ORANGE, lw=1.2)
    ax.annotate(f"peak r = {peak['peak_r']:.2f} at {int(peak['peak_lag_h'])} h\n(interval {int(peak['peak_lag_lo'])}-{int(peak['peak_lag_hi'])} h)",
                (peak["peak_lag_h"], peak["peak_r"]), xytext=(16, 0.34), fontsize=9,
                arrowprops=dict(arrowstyle="->", color=BLACK))
    ax.axhline(0, color="black", lw=0.6)
    ax.set_xlim(0, 96)
    ax.set_xticks(range(0, 97, 12))
    ax.set_xlabel("Lag of PM2.5 behind the fire series (hours)", fontsize=9)
    ax.set_ylabel("Cross-correlation r with Delhi PM2.5 anomaly", fontsize=9)
    ax.grid(color="#dddddd", lw=0.5)
    ax.legend(fontsize=8, loc="upper right")
    ax.set_title(f"Upwind fire index vs Delhi PM2.5: lag cross-correlation, 2023-25 ({int(peak['n_pairs']):,} hourly pairs)",
                 loc="left", fontsize=11, fontweight="bold")
    chart_footer(fig, "UFI from NASA FIRMS VIIRS SNPP and Open-Meteo wind; PM2.5 from OpenAQ station 8118 (New Delhi); "
                      "diurnal cycle removed, 48 h block bootstrap (500 resamples).")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    return save(fig, "lag_chart.png")


def forecast_skill() -> Path:
    m = pd.read_csv(config.PROCESSED_DIR / "model" / "metrics.csv")
    models = [("persistence", "Persistence", "#999999"), ("xgb_met", "XGBoost\nmet only", SKY),
              ("xgb_met_fire", "XGBoost\nmet + fire", BLUE), ("lstm", "LSTM\nmet + fire", PURPLE),
              ("cams_raw", "CAMS raw", ORANGE), ("cams_corrected", "CAMS\nbias-corrected", VERMILION)]
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.6), sharey=True)
    for ax, h in zip(axes, (24, 48)):
        d = m[m["horizon_h"] == h].set_index("model")
        vals = [d.loc[k, "rmse"] for k, _, _ in models]
        bars = ax.bar(range(len(models)), vals, color=[c for _, _, c in models], edgecolor="white")
        for bar, k in zip(bars, models):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                    f"{bar.get_height():.1f}\nR$^2$ {d.loc[k[0], 'r2']:.2f}", ha="center", fontsize=7.5)
        bars[2].set_edgecolor(BLACK)
        bars[2].set_linewidth(1.5)
        ax.set_xticks(range(len(models)), [l for _, l, _ in models], fontsize=7.5)
        ax.set_title(f"{h} h ahead (n = {int(d['n'].iloc[0]):,} forecasts)", loc="left", fontsize=10.5)
        ax.set_xlabel("Model", fontsize=9)
        ax.grid(axis="y", color="#dddddd", lw=0.5)
        ax.set_axisbelow(True)
        ax.set_ylim(0, 112)
    axes[0].set_ylabel("RMSE of mean PM2.5 over the window (ug/m$^3$)", fontsize=9)
    fig.suptitle("Forecast skill on the 2025 test season (lower is better)", fontsize=12, fontweight="bold", x=0.01, ha="left")
    chart_footer(fig, "OpenAQ station 8118 (New Delhi); models trained on 2023-24, hourly issue times, 1 Oct - 30 Nov 2025; "
                      "CAMS from Open-Meteo; met features are reanalysis (perfect forecast).")
    fig.tight_layout(rect=(0, 0.02, 1, 0.95))
    return save(fig, "forecast_skill.png")


def confusion_matrix() -> Path:
    model_dir = config.PROCESSED_DIR / "model"
    cat = pd.read_csv(model_dir / "categories.csv").set_index(["model", "horizon_h"])
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 5.6))
    for ax, h in zip(axes, (24, 48)):
        m = pd.read_csv(model_dir / f"confusion_{h}.csv", index_col=0)
        share = m.div(m.sum(axis=1), axis=0).fillna(0).to_numpy()
        ax.imshow(share, cmap="Blues", vmin=0, vmax=1)
        for i in range(len(m)):
            for j in range(len(m)):
                ax.text(j, i, f"{m.iat[i, j]}\n{share[i, j]:.0%}", ha="center", va="center", fontsize=7.5,
                        color="white" if share[i, j] > 0.55 else BLACK)
        labels = [n.replace(" ", "\n").replace("Satisfactory", "Satis-\nfactory") for n in m.columns]
        ax.set_xticks(range(len(m)), labels, fontsize=7.5)
        ax.set_yticks(range(len(m)), labels, fontsize=7.5)
        ax.set_xlabel("Forecast AQI band", fontsize=9)
        ax.set_ylabel("Observed AQI band", fontsize=9)
        s = cat.loc[("xgb_met_fire", h)]
        p = cat.loc[("persistence", h)]
        ax.set_title(f"{h} h ahead: accuracy {s['accuracy']:.1%} (persistence {p['accuracy']:.1%})\n"
                     f"within one band {s['within_one']:.0%}", loc="left", fontsize=9.5)
    fig.suptitle("XGBoost met + fire on the 2025 test season: CPCB AQI band confusion matrix",
                 fontsize=12, fontweight="bold", x=0.01, ha="left")
    chart_footer(fig, "OpenAQ station 8118 (New Delhi); counts of hourly issue times, row share in %; "
                      "bands 0-30, 31-60, 61-90, 91-120, 121-250, >250 ug/m3 (CPCB, 24 h PM2.5).")
    fig.tight_layout(rect=(0, 0.02, 1, 0.95))
    return save(fig, "confusion_matrix.png")


def all_figures() -> dict:
    figs = {"study_area": study_area, "cropland_filter_2024": cropland_filter_2024}
    for y in SEASONS:
        figs[f"kde_{y}"] = lambda y=y: kde(y)
    figs["kde_diff_2025_2023"] = kde_diff
    for y in SEASONS:
        figs[f"gistar_{y}"] = lambda y=y: gistar(y)
    for y in SEASONS:
        figs[f"choropleth_{y}"] = lambda y=y: choropleth(y)
    figs.update({"choropleth_change": choropleth_change, "ellipses": ellipses, "dbscan_peak_day": dbscan_peak_day,
                 "trajectories_peak_day": trajectories_peak_day, "pm25_interpolation": pm25_interpolation,
                 "rings_stacked_area": rings_stacked_area, "lag_chart": lag_chart, "forecast_skill": forecast_skill,
                 "confusion_matrix": confusion_matrix})
    return figs


def main(names: list[str] | None = None) -> None:
    figs = all_figures()
    for name in names or figs:
        figs[name]()


def run(years=None) -> None:
    main()


if __name__ == "__main__":
    main(sys.argv[1:] or None)
