"""Fetch stage: download raw inputs into data/raw and print what was saved.

Every fetcher caches what it downloads, so a re-run only fetches what is missing
(and refreshes the live season). Sources that need a key are skipped with a note
when the key is not in .env.
"""

from __future__ import annotations

from datetime import date


def run(years: tuple[int, ...], today: date | None = None) -> list[dict]:
    # Imported here so the API can use single modules without loading the whole stage.
    from pipeline.fetch.stage import run as run_stage

    return run_stage(years, today)
