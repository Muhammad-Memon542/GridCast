"""Tier 4: Chronos-2, a pretrained time-series foundation model, used zero-shot (M4-T1).

Nothing is trained here. Each morning the model reads the day-ahead prices published so far
(and, optionally, the builder's covariates for past and target hours, all known at issue)
and returns the next 24 hours at the 21 levels it was trained on, which are ours. Prices go
in raw: the model scales its own inputs. Weights: ``amazon/chronos-2``, Apache-2.0, pinned.

Optional dependency group ``tsfm``, in its own environment:
``UV_PROJECT_ENVIRONMENT=.venv-tsfm uv run --no-default-groups --group tsfm ...``.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd

from gridcast.models.base import QUANTILES, to_long
from gridcast.models.neural import EXOGENOUS

MODEL_ID = "amazon/chronos-2"
REVISION = "95a9710e2596287d08352589f42634fa5abdf0a7"  # 2025-10-30, before the test window
HOUR = pd.Timedelta(hours=1)


@lru_cache(maxsize=1)
def _pipeline(model_id: str, revision: str) -> Any:  # pragma: no cover - downloads weights
    from chronos import Chronos2Pipeline

    return Chronos2Pipeline.from_pretrained(model_id, revision=revision, device_map="cpu")


class Chronos2:
    point_only = False
    name = "chronos2"

    def __init__(
        self,
        context_days: int | None = None,
        covariates: bool = True,
        pipeline: Any = None,
    ) -> None:
        self.context_days = context_days
        self.covariates = covariates
        self._pipe = pipeline
        self._history: pd.DataFrame | None = None

    def fit(self, features: pd.DataFrame, target: pd.Series, *, as_of: datetime) -> None:
        """Zero-shot: keep the published history as context, train nothing."""
        self.observe(features, target)

    def observe(self, features: pd.DataFrame, target: pd.Series) -> None:
        columns = ["ts_utc", *EXOGENOUS] if self.covariates else ["ts_utc"]
        h = features[columns].assign(y=target.to_numpy(dtype="float64")).sort_values("ts_utc")
        self._history = h.set_index("ts_utc")

    def inputs(self, rows: pd.DataFrame) -> dict[str, Any]:
        """One task: an unbroken hourly context that ends right before the first target hour."""
        if self._history is None:
            raise RuntimeError("fit() first")
        start = rows["ts_utc"].iloc[0]
        h = self._history[self._history.index < start]
        first = h.index[0]
        if self.context_days is not None:
            first = max(first, start - pd.Timedelta(days=self.context_days))
        # a day without published prices (2025-05-22) becomes missing values, not a seam
        h = h.reindex(pd.date_range(first, start - HOUR, freq="h"))
        task: dict[str, Any] = {"target": h["y"].to_numpy(dtype="float32")}
        if self.covariates:
            past = h[list(EXOGENOUS)].astype("float64").ffill().bfill().fillna(0.0)
            future = rows[list(EXOGENOUS)].astype("float64").reset_index(drop=True)
            future = future.ffill().bfill().fillna(past.iloc[-1])
            task["past_covariates"] = {c: past[c].to_numpy(dtype="float32") for c in EXOGENOUS}
            task["future_covariates"] = {c: future[c].to_numpy(dtype="float32") for c in EXOGENOUS}
        return task

    def predict_quantiles(
        self,
        features: pd.DataFrame,
        *,
        as_of: datetime,
        target_day: date,
        quantiles: Sequence[float] = QUANTILES,
    ) -> pd.DataFrame:
        rows = features.sort_values("hour_ending")
        pipe = self._pipe or _pipeline(MODEL_ID, REVISION)
        out, _ = pipe.predict_quantiles(
            [self.inputs(rows)], prediction_length=len(rows), quantile_levels=list(quantiles)
        )
        values = np.asarray(out[0], dtype="float64")[0]  # one target: hours x levels
        return to_long(rows["ts_utc"].reset_index(drop=True), values, quantiles)
