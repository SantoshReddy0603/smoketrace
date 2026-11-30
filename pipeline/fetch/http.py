"""HTTP helpers for the fetchers: a shared client, GET with retries and streamed downloads.

The retry rules are the same as the collectors' (network errors, 429 and 5xx are
retried; other 4xx are raised at once), so both reuse `collectors.common`.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import httpx

from collectors.common import BACKOFF_S, RETRIES, get_with_retries, make_client

__all__ = ["download", "get_with_retries", "make_client"]

CHUNK_BYTES = 1 << 20


def download(
    client: httpx.Client,
    url: str,
    path: Path,
    retries: int = RETRIES,
    backoff_s: float = BACKOFF_S,
) -> Path:
    """Stream `url` to `path` through a temporary file, so a broken transfer leaves nothing behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    for attempt in range(1, retries + 1):
        try:
            with client.stream("GET", url) as response:
                if response.status_code != 429 and response.status_code < 500:
                    response.raise_for_status()
                    with open(tmp, "wb") as fh:
                        for chunk in response.iter_bytes(CHUNK_BYTES):
                            fh.write(chunk)
                    os.replace(tmp, path)
                    return path
                if attempt == retries:
                    response.raise_for_status()
        except httpx.TransportError:
            tmp.unlink(missing_ok=True)
            if attempt == retries:
                raise
        time.sleep(backoff_s * attempt)
    raise RuntimeError("unreachable")
