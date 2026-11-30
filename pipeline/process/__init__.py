"""Build stage: clean the raw inputs, grid the fires and write the geodatabase.

Outputs: data/processed/fires_<year>.parquet, data/processed/smog.duckdb,
data/processed/smog.gpkg and docs/qa_report.md.
"""

from __future__ import annotations


def run(years: tuple[int, ...]) -> dict:
    # Imported here so the API can use single modules without loading the whole stage.
    from pipeline.process.stage import run as run_stage

    return run_stage(years)
