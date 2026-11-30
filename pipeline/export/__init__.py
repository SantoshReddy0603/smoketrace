"""Export stage: write the static layers and forecast scores for the web app into web/public/data/,
and the fire mask the live API filters FIRMS detections with (api/data/)."""

from __future__ import annotations

from pipeline.export import forecast, live_mask, replay, web


def run(years: tuple[int, ...]) -> list:
    files = web.export_base() + web.export_analysis() + forecast.export() + replay.export_all(years)
    manifest = web.write_manifest(files)
    print(f"[export] {len(files)} files, manifest {manifest}")
    live_mask.build()  # kept when it exists; rebuilt only when the tiles or boundaries change
    return files
