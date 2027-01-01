"""O3 operator reference (ADR-009 option A)."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from gridcast.evaluate.o3 import compare, first_vintage, published_da
from gridcast.timeutil.ieso import he_to_ts_utc

DAY = date(2025, 11, 4)


def _hours(day: date) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(he_to_ts_utc(pd.Series([day] * 24), pd.Series(range(1, 25))))


def _vintage(
    day: date, issued: str, price: float, source: str = "ieso", hours: int = 24
) -> pd.DataFrame:
    ts = _hours(day)[:hours]
    return pd.DataFrame(
        {
            "target_ts_utc": ts,
            "delivery_date": day,
            "issued_at_utc": pd.Timestamp(issued, tz="UTC"),
            "zonal_price": price,
            "source": source,
        }
    )


def test_first_complete_vintage_wins_and_ieso_beats_gridstatus() -> None:
    predisp = pd.concat(
        [
            _vintage(DAY, "2025-11-03 20:00", 10.0, hours=20),  # incomplete: skipped
            _vintage(DAY, "2025-11-04 01:19", 30.0, source="gridstatus"),
            _vintage(DAY, "2025-11-04 01:19", 31.0),  # same vintage from IESO's file
            _vintage(DAY, "2025-11-04 02:19", 50.0),  # later vintage: not used
        ]
    )
    price, issued = first_vintage(predisp)
    assert len(price) == 24
    assert (price == 31.0).all()
    assert issued[DAY] == pd.Timestamp("2025-11-04 01:19", tz="UTC")


def test_compare_scores_whole_days_and_applies_the_dm_rule() -> None:
    hours = _hours(DAY).append(_hours(date(2025, 11, 5)))
    rng = np.random.default_rng(0)
    actual = pd.Series(50 + rng.normal(0, 5, size=48), index=hours)
    ours = actual + 1.0  # off by $1 every hour
    operator = actual + 5.0  # off by $5 every hour
    result = compare(ours, operator, actual.drop(hours[-1]))  # day 2 incomplete: dropped
    assert result["days"] == 1
    assert result["mae_ours"] == 1.0
    assert result["mae_operator"] == 5.0
    assert result["supported"] is False  # one day cannot give p < 0.05

    many = pd.DatetimeIndex(
        [t for d in pd.date_range("2025-11-04", periods=30) for t in _hours(d.date())]
    )
    actual = pd.Series(50 + rng.normal(0, 5, size=len(many)), index=many)
    noisy_ours = actual + rng.normal(0, 1, size=len(many))
    noisy_operator = actual + rng.normal(0, 8, size=len(many))
    result = compare(noisy_ours, noisy_operator, actual)
    assert result["days"] == 30
    assert result["mae_ours"] < result["mae_operator"]
    assert result["supported"] is True
    assert compare(noisy_ours, noisy_operator, actual.iloc[:0])["days"] == 0


def test_published_da_is_scored_on_the_same_whole_days() -> None:
    hours = pd.DatetimeIndex(
        [t for d in pd.date_range("2025-11-04", periods=30) for t in _hours(d.date())]
    )
    rng = np.random.default_rng(1)
    rt = pd.Series(60 + rng.normal(0, 10, size=len(hours)), index=hours)
    da = rt + rng.normal(0, 1, size=len(hours))
    ours = rt + rng.normal(0, 4, size=len(hours))
    operator = (rt + rng.normal(0, 8, size=len(hours))).iloc[:-1]  # last day incomplete
    r = published_da(ours, operator, da, rt)
    assert r["days"] == 29
    assert r["mae_published_da"] < r["mae_ours"] < r["mae_operator"]
    assert r["p_better_than_ours"] < 0.05
    assert r["p_better_than_operator"] < 0.05
    assert published_da(ours, operator, da, rt.iloc[:0])["days"] == 0
