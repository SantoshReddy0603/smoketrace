"""Build qgis/smoketrace.qgz and its print layout from data/processed/smog.gpkg.

Run with the Python that ships with QGIS (python-qgis-ltr.bat on Windows):
    python-qgis-ltr.bat qgis/build_project.py
"""
import os
import sys

from qgis.core import (
    QgsApplication, QgsProject, QgsVectorLayer, QgsCoordinateReferenceSystem,
    QgsCategorizedSymbolRenderer, QgsRendererCategory, QgsFillSymbol, QgsMarkerSymbol,
    QgsPrintLayout, QgsLayoutItemMap, QgsLayoutItemLegend, QgsLayoutItemScaleBar,
    QgsLayoutItemLabel, QgsLayoutItemPicture, QgsLayoutPoint, QgsLayoutSize, QgsUnitTypes,
    QgsLayoutExporter,
    QgsLegendStyle, QgsCoordinateTransform, QgsSettings,
)
from qgis.PyQt.QtGui import QFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GPKG = os.path.join(ROOT, "data", "processed", "smog.gpkg")
OUT_DIR = os.path.join(ROOT, "docs", "figures", "qgis")
UTM = QgsCoordinateReferenceSystem("EPSG:32643")

app = QgsApplication([], False)
app.initQgis()
# no WAL side files next to the GeoPackage (fails on synced folders)
QgsSettings().setValue("qgis/walForSqlite3", False)
project = QgsProject.instance()
project.setCrs(UTM)
project.setTitle("SmokeTrace")


def gpkg_layer(table, name, subset=None):
    layer = QgsVectorLayer(f"{GPKG}|layername={table}", name, "ogr")
    if not layer.isValid():
        sys.exit(f"cannot open layer {table} in {GPKG}")
    if subset:
        layer.setSubsetString(subset)
    return layer


def outline(layer, colour, width):
    layer.setRenderer(layer.renderer().clone())
    layer.renderer().setSymbol(QgsFillSymbol.createSimple(
        {"style": "no", "outline_color": colour, "outline_width": str(width)}))


def hotspot_style(layer):
    classes = [
        (3, "Hot spot, 99%", "#b30000"),
        (2, "Hot spot, 95%", "#e34a33"),
        (1, "Hot spot, 90%", "#fc8d59"),
        (-1, "Cold spot", "#4575b4"),
    ]
    cats = [QgsRendererCategory(v, QgsFillSymbol.createSimple(
        {"color": c, "outline_style": "no"}), label) for v, label, c in classes]
    layer.setRenderer(QgsCategorizedSymbolRenderer("gi_class", cats))


# layers
states = gpkg_layer("states", "States")
outline(states, "#222222", 0.5)
districts = gpkg_layer("districts", "Districts")
outline(districts, "#9a9a9a", 0.15)
hot = {}
for season in (2023, 2025):
    lyr = gpkg_layer("hotspots", f"Gi* hot spots {season}", f"season = {season} AND gi_class <> 0")
    hotspot_style(lyr)
    hot[season] = lyr
ellipses = gpkg_layer("ellipses", "Standard deviational ellipse")
centres = gpkg_layer("mean_centres", "Mean centre")
clusters = gpkg_layer("clusters", "DBSCAN clusters")
fires = gpkg_layer("fires", "Fires (VIIRS SNPP 2025)", "season = 2025")
fires.renderer().setSymbol(QgsMarkerSymbol.createSimple(
    {"name": "circle", "color": "#ff7f0e", "size": "0.6", "outline_style": "no"}))

delhi = QgsVectorLayer(os.path.join(HERE, "delhi.geojson"), "Delhi (28.614 N, 77.209 E)", "ogr")
delhi.renderer().setSymbol(QgsMarkerSymbol.createSimple(
    {"name": "star", "color": "#ffffff", "outline_color": "#000000", "size": "5"}))

for lyr in (fires, clusters, centres, ellipses):
    project.addMapLayer(lyr)
    project.layerTreeRoot().findLayer(lyr).setItemVisibilityChecked(False)
for lyr in (hot[2023], hot[2025], districts, states, delhi):
    project.addMapLayer(lyr)
project.layerTreeRoot().findLayer(hot[2023]).setItemVisibilityChecked(False)

# extent of the study states in UTM 43N
xf = QgsCoordinateTransform(states.crs(), UTM, project)
ext = xf.transformBoundingBox(states.extent())
ext.grow(15000)

# print layout: A4 landscape, 2023 and 2025 side by side
layout = QgsPrintLayout(project)
layout.initializeDefaults()
layout.setName("Gi* hot spots 2023 vs 2025")
page = layout.pageCollection().page(0)
page.setPageSize("A4", page.Landscape)
mm = QgsUnitTypes.LayoutMillimeters


def label(text, x, y, w, h, size, bold=False):
    item = QgsLayoutItemLabel(layout)
    item.setText(text)
    font = QFont("Arial", size)
    font.setBold(bold)
    item.setFont(font)
    layout.addLayoutItem(item)
    item.attemptMove(QgsLayoutPoint(x, y, mm))
    item.attemptResize(QgsLayoutSize(w, h, mm))
    return item


label("Getis-Ord Gi* fire hot spots on the 0.1° grid, 1 Oct - 30 Nov", 10, 6, 277, 9, 16, True)
label("NASA FIRMS VIIRS SNPP 375 m, cleaned (confidence, study states, de-duplication, WorldCover cropland); "
      "queen contiguity, 999 permutations, FDR", 10, 15, 277, 6, 9)

maps = []
for i, season in enumerate((2023, 2025)):
    m = QgsLayoutItemMap(layout)
    m.setCrs(UTM)
    m.setLayers([delhi, states, districts, hot[season]])
    m.setKeepLayerSet(True)
    m.setFrameEnabled(True)
    layout.addLayoutItem(m)
    x = 10 + i * 112
    m.attemptMove(QgsLayoutPoint(x, 24, mm))
    m.attemptResize(QgsLayoutSize(108, 176, mm))
    m.zoomToExtent(ext)
    maps.append(m)
    n_hot = sum(1 for _ in hot[season].getFeatures() if _["gi_class"] > 0)
    label(f"{season}: {n_hot} hot cells", x + 2, 25, 70, 7, 11, True)

legend = QgsLayoutItemLegend(layout)
legend.setTitle("Legend")
legend.setLinkedMap(maps[1])
legend.setAutoUpdateModel(False)
root = legend.model().rootGroup()
root.clear()
for lyr in (hot[2025], districts, states, delhi):
    root.addLayer(lyr)
node = root.findLayer(hot[2025])
node.setUseLayerName(False)
node.setName("Gi* class")
legend.setStyleFont(QgsLegendStyle.Title, QFont("Arial", 11, QFont.Bold))
legend.setStyleFont(QgsLegendStyle.Subgroup, QFont("Arial", 10))
legend.setStyleFont(QgsLegendStyle.SymbolLabel, QFont("Arial", 10))
layout.addLayoutItem(legend)
legend.attemptMove(QgsLayoutPoint(236, 26, mm))

north = QgsLayoutItemPicture(layout)
north.setPicturePath(os.path.join(QgsApplication.svgPaths()[0], "arrows", "NorthArrow_02.svg"))
layout.addLayoutItem(north)
north.attemptMove(QgsLayoutPoint(250, 112, mm))
north.attemptResize(QgsLayoutSize(16, 20, mm))

bar = QgsLayoutItemScaleBar(layout)
bar.setStyle("Single Box")
bar.setLinkedMap(maps[1])
bar.setUnits(QgsUnitTypes.DistanceKilometers)
bar.setUnitLabel("km")
bar.setUnitsPerSegment(50)
bar.setNumberOfSegments(2)
bar.setNumberOfSegmentsLeft(0)
bar.setFont(QFont("Arial", 9))
layout.addLayoutItem(bar)
bar.attemptMove(QgsLayoutPoint(236, 140, mm))

label("CRS: WGS 84 / UTM zone 43N (EPSG:32643)\nData: smog.gpkg (SmokeTrace geodatabase export)\n"
      "Boundaries: geoBoundaries ADM1/ADM2\nMap made in QGIS", 236, 156, 55, 22, 8)

project.layoutManager().addLayout(layout)

os.makedirs(OUT_DIR, exist_ok=True)
exporter = QgsLayoutExporter(layout)
png = os.path.join(OUT_DIR, "gistar_2023_2025_qgis.png")
pdf = os.path.join(OUT_DIR, "gistar_2023_2025_qgis.pdf")
img = QgsLayoutExporter.ImageExportSettings()
img.dpi = 200
r1 = exporter.exportToImage(png, img)
r2 = exporter.exportToPdf(pdf, QgsLayoutExporter.PdfExportSettings())

project.writeEntry("Paths", "/Absolute", False)
ok = project.write(os.path.join(HERE, "smoketrace.qgz"))
print("png", r1, "pdf", r2, "project", ok)
app.exitQgis()
