"""Helpers shared by the collectors: HTTP with retries, atomic writes, bbox clip, logging."""

from __future__ import annotations

import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pandas as pd

from pipeline import config

TIMEOUT_S = 60
RETRIES = 3
BACKOFF_S = 15
USER_AGENT = "smoketrace-collector/0.1"
LOG_DIR = config.COLLECTED_DIR / "logs"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def make_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(
        timeout=TIMEOUT_S,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
        transport=transport,
    )


def _is_retryable(response: httpx.Response) -> bool:
    return response.status_code == 429 or response.status_code >= 500


def get_with_retries(
    client: httpx.Client,
    url: str,
    params: dict | None = None,
    retries: int = RETRIES,
    backoff_s: float = BACKOFF_S,
    headers: dict | None = None,
) -> httpx.Response:
    """GET `url`, retrying network errors, 429 and 5xx with a linear back-off.

    Other 4xx errors (bad key, bad URL) are raised at once since a retry cannot fix them.
    """
    for attempt in range(1, retries + 1):
        try:
            response = client.get(url, params=params, headers=headers)
        except httpx.TransportError:
            if attempt == retries:
                raise
        else:
            if not _is_retryable(response):
                response.raise_for_status()
                return response
            if attempt == retries:
                response.raise_for_status()
        time.sleep(backoff_s * attempt)
    raise RuntimeError("unreachable")


def in_bbox(df: pd.DataFrame, lat: str = "latitude", lon: str = "longitude") -> pd.Series:
    """Boolean mask of rows inside the study bbox (edges included)."""
    min_lon, min_lat, max_lon, max_lat = config.BBOX
    return df[lat].between(min_lat, max_lat) & df[lon].between(min_lon, max_lon)


def atomic_write_csv(df: pd.DataFrame, path: Path) -> None:
    """Write to a temporary file first so a crash never leaves a half-written snapshot."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)


def setup_logging(name: str) -> logging.Logger:
    """Log to stderr and append to data/collected/logs/<name>.log."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(name)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%S%z")
        for handler in (
            logging.StreamHandler(sys.stderr),
            logging.FileHandler(LOG_DIR / f"{name}.log", encoding="utf-8"),
        ):
            handler.setFormatter(fmt)
            logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger
