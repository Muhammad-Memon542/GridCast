"""Leak check for Chronos-2 (report, Section "RQ2, foundation model").

If a forecast for day X used any price or feature from after its issue time, changing those
values would change the forecast. The control changes the last day it may see. Run with:

    UV_PROJECT_ENVIRONMENT=.venv-tsfm uv run --locked --no-default-groups --group tsfm \
        python scripts/research/tsfm_leak_check.py
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from gridcast.backtest.engine import BacktestConfig, run_backtest
from gridcast.backtest.freeze import frozen_path, load_frozen
from gridcast.backtest.runner import load_backtest_config, load_features, model_registry
from gridcast.backtest.seal import WindowSeal
from gridcast.config import Settings, load_project_config

DAYS = (date(2026, 1, 28), date(2026, 7, 14))
EST = "Etc/GMT+5"


def main() -> None:
    data_dir, cfg, project = Settings().data_dir, load_backtest_config(), load_project_config()
    seal = WindowSeal.open_with(project.splits.test.start, frozen_path("chronos2"))
    da = pd.read_parquet(data_dir / "silver" / "da_ozp").drop(columns=["month"], errors="ignore")
    ts = pd.to_datetime(da["ts_utc"], utc=True)
    features = load_features(data_dir, date(2026, 11, 27), cfg)
    factory = model_registry({"chronos2": load_frozen("chronos2")["params"]})["chronos2"]

    def forecast(day: date, prices: pd.DataFrame, inputs: pd.DataFrame) -> np.ndarray:
        bt = BacktestConfig(
            eval_start=day,
            eval_end=day,
            refit_every_days=1,
            min_train_days=cfg.min_train_days,
            residual_days=cfg.residual_days,
            min_residual_days=cfg.min_residual_days,
        )
        result = run_backtest(factory, inputs, prices, bt, seal=seal)
        rows = result.forecasts.sort_values(["target_ts_utc", "quantile"])
        return rows["value"].to_numpy(dtype="float64")

    def shocked_prices(start: pd.Timestamp) -> pd.DataFrame:
        changed = da.copy()
        later = ts >= start
        changed.loc[later, "zonal_price"] = changed.loc[later, "zonal_price"] * 3 + 50
        return changed

    for day in DAYS:
        start = pd.Timestamp(day).tz_localize(EST).tz_convert("UTC")
        base = forecast(day, da, features)
        later = features.copy()
        numeric = later.select_dtypes("number").columns
        later[numeric] = later[numeric].astype("float64")
        later.loc[later["ts_utc"] >= start + timedelta(days=1), numeric] *= 3
        moved = {
            "prices from the target day on": forecast(day, shocked_prices(start), features),
            "features after the target day": forecast(day, da, later),
            "control: prices from the day before on": forecast(
                day, shocked_prices(start - timedelta(days=1)), features
            ),
        }
        for what, values in moved.items():
            print(f"{day}  {what}: largest change ${np.abs(values - base).max():.4f}/MWh")


if __name__ == "__main__":
    main()
