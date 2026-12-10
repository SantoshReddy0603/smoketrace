"""In-process cache with a time to live per entry.

Each upstream feed is fetched at most once per TTL, whatever the request rate.
If a refresh fails, the last good value is served (marked stale) rather than an
error, so a slow or broken upstream does not take the live view down; it is
tried again after RETRY_S. Only when there has never been a good value does the
error reach the caller, and that error is also kept for RETRY_S, so a rate-limited
upstream is not called again on every request.

One lock per key, so concurrent requests for an expired entry trigger a single
refresh and the others wait for it.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

RETRY_S = 300


@dataclass
class Entry:
    value: Any
    fetched: float  # time.time() of the last successful refresh
    error: str | None = None  # message of the last failed refresh, if any
    failed: float = 0.0  # time of that failure


class TTLCache:
    def __init__(self, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.entries: dict[str, Entry] = {}
        self.failures: dict[str, tuple[Exception, float]] = {}  # keys that never had a value
        self.locks: dict[str, threading.Lock] = {}
        self.guard = threading.Lock()

    def lock_for(self, key: str) -> threading.Lock:
        with self.guard:
            return self.locks.setdefault(key, threading.Lock())

    def get(self, key: str, ttl_s: float, fetch: Callable[[], Any]) -> Entry:
        with self.lock_for(key):
            entry = self.entries.get(key)
            now = self.clock()
            if entry is not None and (now - entry.fetched < ttl_s or (entry.error and now - entry.failed < RETRY_S)):
                return entry
            if entry is None and key in self.failures and now - self.failures[key][1] < RETRY_S:
                raise self.failures[key][0]
            try:
                entry = Entry(fetch(), now)
            except Exception as exc:  # serve the old value when there is one
                if entry is None:
                    self.failures[key] = (exc, now)
                    raise
                entry.error, entry.failed = f"{type(exc).__name__}: {exc}", now
                return entry
            self.entries[key] = entry
            self.failures.pop(key, None)
            return entry

    def status(self) -> dict[str, dict]:
        now = self.clock()
        status = {key: {"age_s": None, "last_error": f"{type(exc).__name__}: {exc}"}
                  for key, (exc, _) in self.failures.items()}
        status.update({
            key: {"age_s": round(now - e.fetched), **({"last_error": e.error} if e.error else {})}
            for key, e in self.entries.items()
        })
        return status

    def clear(self) -> None:
        self.entries.clear()
        self.failures.clear()
