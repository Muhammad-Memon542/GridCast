"""RQ2a/RQ2b verdicts and the blend, on synthetic losses (ADR-015)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from gridcast.backtest.freeze import FROZEN_DIR, TSFM_DIR, frozen_path
from gridcast.backtest.tsfm_report import _lines, blend, crps_reduction, registered_tests

DAYS = [date(2026, 1, 1) + timedelta(days=i) for i in range(200)]


def _losses(mean: float, seed: int) -> pd.DataFrame:
    noise = np.random.default_rng(seed).normal(0, 0.5, len(DAYS))
    return pd.DataFrame({"crps": mean + noise}, index=DAYS)


@pytest.mark.parametrize(
    ("tsfm", "a", "b", "reverse"),
    [(5.0, True, False, True), (6.5, True, True, False), (9.0, False, True, False)],
)
def test_verdicts_follow_the_registered_rules(tsfm: float, a: bool, b: bool, reverse: bool) -> None:
    losses = {
        "chronos2": _losses(tsfm, 0),
        "lgbm": _losses(6.0, 1),
        "sarimax": _losses(7.0, 2),
        "naive_d7": _losses(11.0, 3),
    }
    r = registered_tests(losses, "chronos2", "lgbm")
    assert r["days"] == 200
    assert (r["rq2a_supported"], r["rq2b_supported"], r["tsfm_beats_specialist"]) == (a, b, reverse)
    assert all(c["holm_p"] >= c["p"] for c in r["comparisons"].values())


def test_a_tie_supports_neither_direction() -> None:
    losses = {m: _losses(6.0, i) for i, m in enumerate(("chronos2", "lgbm", "sarimax", "naive_d7"))}
    r = registered_tests(losses, "chronos2", "lgbm")
    verdicts = [r["rq2a_supported"], r["rq2b_supported"], r["tsfm_beats_specialist"]]
    assert not any(verdicts)


def test_crps_reduction_interval_brackets_the_estimate() -> None:
    r = crps_reduction(_losses(4.5, 0).crps, _losses(6.0, 1).crps, reps=500)
    assert r["reduction"] == pytest.approx(0.25, abs=0.02)
    assert r["ci95"][0] < r["reduction"] < r["ci95"][1]


def test_blend_averages_matching_quantiles() -> None:
    ts = pd.Timestamp("2026-01-01 05:00", tz="UTC")
    a = pd.DataFrame({"target_ts_utc": ts, "quantile": [0.1, 0.5, 0.9], "value": [0.0, 10.0, 20.0]})
    b = a.assign(value=[10.0, 20.0, 60.0]).iloc[::-1]  # row order must not matter
    assert blend(a, b, 0.0)["value"].tolist() == [0.0, 10.0, 20.0]
    assert blend(a, b, 0.25)["value"].tolist() == [2.5, 12.5, 30.0]


def test_foundation_models_never_join_the_specialists() -> None:
    assert frozen_path("chronos2").parent == TSFM_DIR
    assert frozen_path("lgbm").parent == FROZEN_DIR
    assert "chronos2" not in {p.stem for p in FROZEN_DIR.glob("*.yaml")}


def test_report_text_states_both_verdicts() -> None:
    losses = {
        "chronos2": _losses(5.0, 0),
        "lgbm": _losses(6.0, 1),
        "sarimax": _losses(7.0, 2),
        "naive_d7": _losses(11.0, 3),
    }
    means = {"lgbm": 6.0, "chronos2": 5.0, "blend": 4.9}
    plan = {"revenue_per_mw_year": 30_000.0, "share_of_perfect_foresight": 0.6}
    lead = {"mean_per_day": 100.0, "ci95": [-50.0, 250.0]}
    plans = ("median", "mean", "rolling_48h")
    record = {
        "registered": registered_tests(losses, "chronos2", "lgbm"),
        "blend": {
            "specialist": "lgbm",
            "tsfm": "chronos2",
            "tsfm_weight": 0.6,
            "p_two_sided": {"blend vs lgbm": 0.01},
        },
        "crps_reduction": {"lgbm": crps_reduction(losses["chronos2"].crps, losses["lgbm"].crps)},
        "monthly_crps": {"2026-01": means},
        "cold_snap_crps": means,
        "without_cold_snap": {"crps": means, "p_tsfm_vs_specialist": 0.2},
        "battery": {
            "model": "chronos2",
            "against": "lgbm",
            "strategies": dict.fromkeys(plans, plan),
            "lead_over_published": dict.fromkeys(plans, lead),
            "spearman_six_models": -0.9,
        },
    }
    text = "\n".join(_lines(record))
    assert "zero-shot beats simple baselines:** **supported**" in text
    assert "**not supported**. The difference is significant the other way" in text
    assert "+100 (95% CI -50 to +250)" in text
