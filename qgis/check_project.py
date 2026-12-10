"""Reopen qgis/smoketrace.qgz and report each layer and layout."""
import os
from qgis.core import QgsApplication, QgsProject

app = QgsApplication([], False)
app.initQgis()
project = QgsProject.instance()
print("read", project.read(os.path.join(os.path.dirname(os.path.abspath(__file__)), "smoketrace.qgz")))
for layer in project.mapLayers().values():
    print(layer.name(), layer.isValid(), layer.featureCount())
print("layouts", [lay.name() for lay in project.layoutManager().layouts()])
app.exitQgis()
