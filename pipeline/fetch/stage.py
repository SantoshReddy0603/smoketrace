"""Fetch stage steps; see the package docstring for the outputs."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pandas as pd

from pipeline import config
from pipeline.fetch import boundaries, cams, firms, meteo, openaq, stations, worldcover
from pipeline.fetch.http import make_client

SUMMARY_COLUMNS = ["dataset", "season", "rows", "first", "last", "note", "file"]


def print_summary(rows: list[dict]) -> None:
    table = pd.DataFrame(rows).reindex(columns=SUMMARY_COLUMNS).fillna("")
    table["season"] = table["season"].astype(str).str.replace(r"\.0$", "", regex=True)
    with pd.option_context("display.max_colwidth", 60, "display.width", 200):
        print(table.to_string(index=False))


def run(years: tuple[int, ...], today: date | None = None) -> list[dict]:
    today = today or datetime.now(timezone.utc).date()
    rows: list[dict] = []
    with make_client() as client:
        rows += boundaries.run(client)
        rows += firms.run(client, years, today)
        rows += openaq.run(client, years, today)
        rows += stations.run(client, years, today)
        rows += meteo.run(client, years, today)
        rows += cams.run(client, years, today)
        rows += worldcover.run(client)
    print_summary(rows)
    return rows
