"""Forecast the test window with every frozen foundation model (M4-T2, ADR-015).

    UV_PROJECT_ENVIRONMENT=.venv-tsfm uv run --locked --no-default-groups --group tsfm \
        python scripts/research/tsfm_test.py

Only writes the forecast cache and prints no score: ``gridcast tsfm-test`` scores it.
"""

from __future__ import annotations

from datetime import date

from gridcast.backtest.freeze import TSFM_DIR, load_frozen
from gridcast.backtest.runner import run_test, run_validation
from gridcast.config import Settings

LAST_DAY = date(2026, 11, 27)  # the published window (rq2.json)


def main() -> None:
    data_dir = Settings().data_dir
    for path in sorted(TSFM_DIR.glob("*.yaml")):
        frozen = load_frozen(path.stem)
        # the battery's scenarios start from the model's own validation residuals
        run_validation(
            path.stem,
            data_dir=data_dir,
            params={path.stem: frozen["params"]},
            calibrate=bool(frozen["calibrate_cqr"]),
            out_root=data_dir / "gold" / "forecasts" / "validation",
        )
        cache = data_dir / "gold" / "forecasts" / "test"
        result, _ = run_test(
            path.stem,
            frozen,
            path,
            data_dir=data_dir,
            out_root=cache,
            last_day=LAST_DAY,
        )
        print(path.stem, len(result.days), "days,", round(result.predict_seconds, 1), "s")


if __name__ == "__main__":
    main()
