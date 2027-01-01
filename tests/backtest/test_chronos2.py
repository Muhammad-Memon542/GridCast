"""The Chronos-2 wrapper, with a fake pipeline: no weights, no network (M4-T1)."""

from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from gridcast.models.base import QUANTILES, Forecaster, to_wide
from gridcast.models.chronos2 import Chronos2
from gridcast.models.neural import EXOGENOUS

START = pd.Timestamp("2025-06-01 05:00", tz="UTC")


class FakePipeline:
    def __init__(self) -> None:
        self.tasks: list[dict] = []

    def predict_quantiles(self, inputs, prediction_length, quantile_levels):  # type: ignore[no-untyped-def]
        self.tasks.append(inputs[0])
        last = inputs[0]["target"][-prediction_length:]
        q = last[:, None] + 10 * (np.array(quantile_levels)[None, :] - 0.5)
        return [q[None, :, ::-1]], [last[None, :]]  # deliberately crossing


def _frame(hours: int) -> pd.DataFrame:
    ts = pd.date_range(START, periods=hours, freq="h")
    f = pd.DataFrame({"ts_utc": ts, "hour_ending": (np.arange(hours) % 24) + 1})
    for i, c in enumerate(EXOGENOUS):
        if c != "hour_ending":
            f[c] = np.arange(hours, dtype=float) + i
    return f


@pytest.mark.parametrize(
    ("covariates", "context_days", "length"), [(True, None, 240), (False, 3, 72)]
)
def test_context_is_unbroken_and_stops_before_the_target(
    covariates: bool, context_days: int | None, length: int
) -> None:
    f = _frame(264)
    past, rows = f.iloc[:240], f.iloc[240:]
    gap = past.index[120:144]  # a day whose prices were never published
    known = past.drop(gap)
    pipe = FakePipeline()
    model = Chronos2(context_days=context_days, covariates=covariates, pipeline=pipe)
    assert isinstance(model, Forecaster)
    target = pd.Series(50.0 + known["hour_ending"].to_numpy())
    model.fit(known, target, as_of=datetime(2025, 6, 10))
    out = model.predict_quantiles(rows, as_of=datetime(2025, 6, 10), target_day=date(2025, 6, 11))
    task = pipe.tasks[0]
    assert task["target"].size == length
    assert np.isnan(task["target"]).sum() == (24 if context_days is None else 0)
    assert task["target"][-1] == 74.0  # hour-ending 24 of the day before
    wide = to_wide(out)
    assert wide.shape == (24, len(QUANTILES))
    assert (np.diff(wide.to_numpy(), axis=1) >= 0).all()
    assert ("future_covariates" in task) is covariates
    if covariates:
        assert set(task["past_covariates"]) == set(EXOGENOUS)
        assert all(v.size == 24 for v in task["future_covariates"].values())
        assert not any(np.isnan(v).any() for v in task["past_covariates"].values())


def test_needs_history() -> None:
    with pytest.raises(RuntimeError, match="fit"):
        Chronos2(pipeline=FakePipeline()).inputs(_frame(24))
