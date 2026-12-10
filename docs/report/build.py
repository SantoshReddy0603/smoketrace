"""Build the report: draw the methods flowchart, convert report.md to HTML and print it to PDF.

Run from the repository root:  python docs/report/build.py [path-to-chrome]
The Markdown subset is what report.md uses: headings, paragraphs, pipe tables, bullet and
numbered lists, images (figure + caption), **bold**, *italic*, `code` and raw HTML lines.
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def flowchart(path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch

    fig, ax = plt.subplots(figsize=(8.0, 7.6), dpi=200)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    colours = {"data": "#e8eef7", "prep": "#eef5e9", "db": "#f6efe2", "ana": "#f3e8f1", "out": "#e9f1f4"}

    def box(x, y, w, h, text, kind, bold=False):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.2",
                                    fc=colours[kind], ec="#4a4a4a", lw=0.8))
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=7.2,
                family="DejaVu Sans", weight="bold" if bold else "normal", linespacing=1.35)

    def arrow(x1, y1, x2, y2):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="-|>", color="#4a4a4a", lw=0.9, shrinkA=0, shrinkB=0))

    # inputs
    inputs = [
        "NASA FIRMS\nVIIRS SNPP 2023-25\nNOAA-20/21, MODIS",
        "Open-Meteo ERA5\nwind 10/100 m, BLH,\nT, RH; CAMS PM2.5",
        "OpenAQ station 8118\n+ NCR stations\n(PM2.5, hourly)",
        "ESA WorldCover 2021\ngeoBoundaries\nADM1 / ADM2",
    ]
    for i, t in enumerate(inputs):
        box(2 + i * 24.5, 88, 21, 9, t, "data")
        arrow(12.5 + i * 24.5, 87.4, 12.5 + i * 24.5, 80.6)

    box(2, 69, 94.5, 11,
        "Pre-processing (EPSG:4326 storage, EPSG:32643 for every distance)\n"
        "confidence filter  >  clip to study states (spatial join)  >  375 m same-overpass dedupe\n"
        ">  cropland test (>= 50% WorldCover class 40 within 375 m)  >  0.1° grid, hourly and daily",
        "prep")
    arrow(49, 68.4, 49, 63.6)
    box(22, 55, 54, 8, "Spatial geodatabase: DuckDB + spatial extension (smog.duckdb)\nGeoPackage export for QGIS; QA report",
        "db", bold=False)
    for x in (17, 49, 81):
        arrow(49 if x == 49 else (30 if x == 17 else 68), 54.4, x, 47.6)

    box(2, 20, 29, 27,
        "RQ1  Spatial analysis (UTM 43N)\n\nKDE (Silverman, 1 km)\nDBSCAN (2 km, 5 fires, daily)\n"
        "Getis-Ord Gi* (0.1°, queen, FDR)\nGlobal Moran's I (999 perm.)\nMean centre + SD ellipse\n"
        "District zonal stats (Jenks)\nDelhi rings 50-300 km\nIDW + ordinary kriging (LOOCV)", "ana")
    box(34.5, 20, 29, 27,
        "RQ2  Transport and lag\n\nSeeds: DBSCAN centroids\n+ noise fires by cell/overpass\n"
        "RK2 forward trajectories\n100 m wind, 0.5° grid, 48 h, 1 h\nHit = within 50 km of Delhi\n"
        "UFI(t) = FRP arriving in hour t\nCross-correlation 0-96 h,\nblock bootstrap, wind/BLH terciles", "ana")
    box(67, 20, 29.5, 27,
        "RQ3  Forecast\n\nTargets: mean PM2.5 next 24 h,\nhours 24-48 (station 8118)\n"
        "Persistence, XGBoost met-only,\nXGBoost met + fire, LSTM, CAMS\nTrain 2023-24, test 2025\n"
        "time-ordered CV, leakage test\nSHAP importance", "ana")
    arrow(64, 33.5, 66.6, 33.5)
    ax.text(65.3, 35, "UFI", fontsize=6.5, ha="center", color="#4a4a4a")

    for x in (16.5, 49, 81.75):
        arrow(x, 19.4, x, 13.6)
    box(2, 3, 94.5, 10.5,
        "Outputs\nstatic season layers (GeoJSON, PNG rasters warped to EPSG:3857) + FastAPI live feeds and forecast\n"
        "Web GIS: Live · Replay · Analysis · Forecast · Methods          report maps (EPSG:32643, legend, scale bar, north arrow)",
        "out")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def inline(text: str) -> str:
    # \* is a literal asterisk (Gi*); hold it aside so the emphasis rules skip it
    text = html.escape(text.replace("\\*", "\x00"), quote=False)
    text = re.sub(r"&lt;(/?su[bp])&gt;", r"<\1>", text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*]+)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return text.replace("\x00", "*")


def to_html(md: str) -> str:
    out, para, lines = [], [], md.splitlines()

    def flush():
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s:
            flush()
        elif s.startswith("<"):
            flush()
            out.append(line)
        elif m := re.match(r"(#{1,4}) (.*)", s):
            flush()
            n = len(m.group(1))
            out.append(f"<h{n}>{inline(m.group(2))}</h{n}>")
        elif m := re.match(r"!\[(.*)\]\((.+)\)", s):
            flush()
            out.append(f'<figure><img src="{m.group(2)}" alt=""><figcaption>{inline(m.group(1))}</figcaption></figure>')
        elif s.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = rows[0], [r for r in rows[2:]]
            t = ["<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"]
            t += ["<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body]
            out.append("".join(t) + "</tbody></table>")
            continue
        elif re.match(r"(- |\d+\. )", s):
            flush()
            tag = "ul" if s.startswith("- ") else "ol"
            items = []
            while i < len(lines) and re.match(r"\s*(- |\d+\. )", lines[i]):
                items.append(re.sub(r"\s*(- |\d+\. )", "", lines[i], count=1))
                i += 1
                while i < len(lines) and lines[i].startswith("  ") and lines[i].strip() and not re.match(r"\s*(- |\d+\. )", lines[i]):
                    items[-1] += " " + lines[i].strip()
                    i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
            continue
        else:
            para.append(s)
        i += 1
    flush()
    return "\n".join(out)


def main() -> None:
    flowchart(HERE / "flowchart.png")
    body = to_html((HERE / "report.md").read_text(encoding="utf-8"))
    css = (HERE / "report.css").read_text(encoding="utf-8")
    page = f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>SmokeTrace report</title>' \
           f"<style>{css}</style></head><body>{body}</body></html>"
    out_html = HERE / "report.html"
    out_html.write_text(page, encoding="utf-8")
    chrome = sys.argv[1] if len(sys.argv) > 1 else shutil.which("chromium") or shutil.which("google-chrome")
    subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                    "--allow-file-access-from-files", f"--print-to-pdf={HERE / 'report.pdf'}",
                    out_html.as_uri()], check=True, capture_output=True)
    out_html.unlink()
    print("wrote", HERE / "report.pdf")


if __name__ == "__main__":
    main()
