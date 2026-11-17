"""Command-line entry point for the pipeline.

    python -m pipeline.run fetch|build|analyse|model|export|all [--years 2023 2024]

Each stage lives in its own sub-package and exposes `run(years)`.
"""

from __future__ import annotations

import argparse
import importlib
import sys
import time

from pipeline import config

STAGES: dict[str, str] = {
    "fetch": "pipeline.fetch",
    "build": "pipeline.process",
    "analyse": "pipeline.analysis",
    "model": "pipeline.model",
    "export": "pipeline.export",
}


def run_stage(name: str, years: tuple[int, ...]) -> bool:
    module = importlib.import_module(STAGES[name])
    stage = getattr(module, "run", None)
    if stage is None:
        print(f"[{name}] not implemented yet, skipping")
        return False
    started = time.perf_counter()
    print(f"[{name}] starting for seasons {', '.join(map(str, years))}")
    stage(years)
    print(f"[{name}] done in {time.perf_counter() - started:.1f} s")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pipeline.run", description=__doc__.splitlines()[0])
    parser.add_argument("stage", choices=[*STAGES, "all"])
    parser.add_argument(
        "--years",
        type=int,
        nargs="+",
        default=[*config.HIST_YEARS, config.LIVE_YEAR],
        help="burning seasons to process (default: 2023-2026)",
    )
    args = parser.parse_args(argv)

    config.ensure_dirs()
    years = tuple(sorted(set(args.years)))
    names = list(STAGES) if args.stage == "all" else [args.stage]
    for name in names:
        run_stage(name, years)
    return 0


if __name__ == "__main__":
    sys.exit(main())
