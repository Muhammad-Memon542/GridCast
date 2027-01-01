"""Zero-shot Chronos-2 on the validation window (M4-T2, ADR-015). Nothing is trained.

    UV_PROJECT_ENVIRONMENT=.venv-tsfm uv run --locked --no-default-groups --group tsfm \
        python scripts/research/tsfm_validation.py [--freeze]

Grid and rule fixed in docs/decisions.md ADR-015 before the first score: context
{56 days, everything} x covariates {off, on} x {raw, CQR}; the lowest validation CRPS is
frozen. ``--freeze`` writes configs/frozen/tsfm/chronos2.yaml.
"""

from __future__ import annotations

import argparse
import json
import time
from itertools import product
from typing import Any

import pandas as pd

from gridcast.backtest.dataset import truth
from gridcast.backtest.freeze import freeze
from gridcast.backtest.runner import run_validation
from gridcast.config import Settings
from gridcast.evaluate.report import daily_losses

GRID = [{"context_days": c, "covariates": v} for c, v in product((56, None), (False, True))]


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--freeze", action="store_true")
    do_freeze = args.parse_args().freeze
    data_dir = Settings().data_dir
    cache = data_dir / "gold" / "forecasts" / "validation"
    da = pd.read_parquet(data_dir / "silver" / "da_ozp").drop(columns=["month"], errors="ignore")
    actual = truth(da)
    rows: list[dict[str, Any]] = []
    for params in GRID:
        started = time.perf_counter()
        result, scores = run_validation(
            "chronos2", params={"chronos2": params}, calibrate=True, out_root=cache
        )
        raw = result.forecasts.assign(value=result.forecasts["value_raw"])
        seconds = round(time.perf_counter() - started, 1)
        rows.append({**params, "cqr": True, "seconds": seconds, **scores.as_dict()})
        rows.append(
            {**params, "cqr": False, "crps": float(daily_losses(raw, actual)["crps"].mean())}
        )
        print(
            json.dumps(
                {k: rows[-2][k] for k in ("crps", "mae", "coverage_90", "seconds")}
                | params
                | {"raw_crps": round(rows[-1]["crps"], 4)}
            ),
            flush=True,
        )
    out = data_dir / "gold" / "tuning" / "chronos2_validation.json"
    out.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
    best = min(rows, key=lambda r: r["crps"])
    print("best:", {k: best[k] for k in ("context_days", "covariates", "cqr", "crps")})
    if do_freeze:
        params = {k: best[k] for k in ("context_days", "covariates")}
        source = "ADR-015 grid, lowest validation CRPS (zero-shot, pinned weights)"
        print(freeze("chronos2", params=params, calibrate=best["cqr"], source=source))


if __name__ == "__main__":
    main()
