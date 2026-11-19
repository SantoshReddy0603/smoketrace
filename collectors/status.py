"""Report how many snapshots each collector has saved per day, to spot gaps early.

    python -m collectors.status [--days 7]
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from collectors.common import utc_now
from pipeline import config

CPCB_NAME = re.compile(r"cpcb_(\d{8})T(\d{2})Z\.csv$")
FIRMS_NAME = re.compile(r"firms_\w+_(\d{8})\.csv$")


def cpcb_hours_per_day(root: Path = config.CPCB_COLLECTED_DIR) -> Counter:
    counts: Counter = Counter()
    for path in root.glob("*/*/cpcb_*.csv"):
        match = CPCB_NAME.search(path.name)
        if match:
            counts[match.group(1)] += 1
    return counts


def latest_cpcb(root: Path = config.CPCB_COLLECTED_DIR) -> datetime | None:
    stamps = []
    for path in root.glob("*/*/cpcb_*.csv"):
        match = CPCB_NAME.search(path.name)
        if match:
            stamps.append(datetime.strptime("".join(match.groups()), "%Y%m%d%H").replace(tzinfo=timezone.utc))
    return max(stamps, default=None)


def firms_days(root: Path = config.FIRMS_COLLECTED_DIR) -> dict[str, set[str]]:
    days: dict[str, set[str]] = {}
    for source in config.FIRMS_LIVE_7D_URLS:
        days[source] = {
            m.group(1) for p in (root / source).glob("*.csv") if (m := FIRMS_NAME.search(p.name))
        }
    return days


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="collectors.status", description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args(argv)

    now = utc_now()
    cpcb = cpcb_hours_per_day()
    firms = firms_days()
    sources = list(firms)
    print(f"{'day (UTC)':<11} {'CPCB hours':>10}  " + "  ".join(f"{s:>7}" for s in sources))
    for back in range(args.days - 1, -1, -1):
        day = (now - timedelta(days=back)).strftime("%Y%m%d")
        marks = "  ".join(f"{'yes' if day in firms[s] else '-':>7}" for s in sources)
        print(f"{day:<11} {cpcb.get(day, 0):>10}  {marks}")

    latest = latest_cpcb()
    if latest is None:
        print("no CPCB snapshots yet")
    else:
        age_h = (now - latest).total_seconds() / 3600
        print(f"latest CPCB snapshot: {latest:%Y-%m-%d %H}:00 UTC ({age_h:.1f} h ago)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
