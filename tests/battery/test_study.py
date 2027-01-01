"""Scenarios, settlement and the strategy comparison (M5-T2..T5) on synthetic markets."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from gridcast.battery.dispatch import Battery
from gridcast.battery.report import NAMES, _champion, daily_cycle, markdown, revenue_gap
from gridcast.battery.scenarios import (
    HOURS,
    correlation,
    pit,
    quantile_mean,
    scenarios,
    target_correlation,
)
from gridcast.battery.study import (
    Market,
    Outcome,
    block_bootstrap_ci,
    day_scenarios,
    describe,
    market,
    simulate,
    strategies,
)
from gridcast.models.base import QUANTILES
from gridcast.timeutil.ieso import he_to_ts_utc

LEVELS = np.array(QUANTILES)
B = Battery.default()
SHAPE = 50 + 25 * np.sin(np.pi * (np.arange(24) - 9) / 12)


def toy(n: int = 21, noise: float = 8.0, seed: int = 0) -> Market:
    rng = np.random.default_rng(seed)
    centre = SHAPE + rng.normal(0, 4, (n, 1))
    q = centre[:, :, None] + noise * np.linspace(-2, 2, LEVELS.size)
    return Market(
        days=[date(2025, 11, 4) + timedelta(days=i) for i in range(n)],
        quantiles=q,
        levels=LEVELS,
        actual=centre + rng.normal(0, noise, (n, 24)),
        past_pits=rng.uniform(0.01, 0.99, (40, 24)),
    )


def test_mean_of_quantiles_and_pit() -> None:
    uniform = 100 * LEVELS  # U(0, 100) between the outer levels
    assert quantile_mean(uniform[None, :], LEVELS)[0] == pytest.approx(50)
    skewed = np.exp(3 * LEVELS)
    assert quantile_mean(skewed[None, :], LEVELS)[0] > np.exp(1.5)  # mean above the median
    got = pit(np.array([25.0, -5.0, 200.0]), np.tile(uniform, (3, 1)), LEVELS)
    assert got.tolist() == pytest.approx([0.25, 0.01, 0.99])


def test_scenarios_reproduce_marginals_and_dependence() -> None:
    q = SHAPE[:, None] + 10 * np.linspace(-2, 2, LEVELS.size) ** 3
    corr = target_correlation()
    s = scenarios(q, LEVELS, corr, 20_000, np.random.default_rng(1))
    assert s.shape == (20_000, HOURS)
    inner = (LEVELS > 0.04) & (LEVELS < 0.96)
    got = np.quantile(s, LEVELS[inner], axis=0).T
    spread = q[:, -1] - q[:, 0]
    assert np.abs(got - q[:, inner]).max() < 0.02 * spread.max()
    ranks = np.corrcoef(np.argsort(np.argsort(s, axis=0), axis=0), rowvar=False)
    assert ranks[0, 1] > 0.75
    assert ranks[0, 20] < 0.15


def test_correlation_needs_four_weeks_of_history() -> None:
    rng = np.random.default_rng(0)
    assert np.allclose(correlation(rng.uniform(0.01, 0.99, (27, 24))), target_correlation())
    c = correlation(rng.uniform(0.01, 0.99, (56, 24)))
    assert np.allclose(np.diag(c), 1)
    assert not np.allclose(c, target_correlation())


def test_scenarios_ignore_the_future() -> None:
    a = toy()
    b = Market(a.days, a.quantiles, a.levels, a.actual.copy(), a.past_pits)
    b.actual[10:] += 500  # prices from day 10 on change
    for i in range(11):  # day 10 itself is scheduled before its price is known
        assert np.array_equal(day_scenarios(a)[i], day_scenarios(b)[i])
    assert not np.array_equal(day_scenarios(a)[11], day_scenarios(b)[11])


def test_settlement_carries_charge_and_nothing_beats_perfect_foresight() -> None:
    m = toy()
    out = strategies(m, B, day_scenarios(m), lambdas=(0.5,))
    best = out["perfect_foresight"].revenue.sum()
    for name, o in out.items():
        assert o.revenue.sum() <= best + 1e-3, name
    for name in ("median", "mean", "cvar_0.5"):
        assert np.allclose(out[name].soc, 200, atol=1e-3)  # back to 50% every night
    d = describe(out["mean"], out["perfect_foresight"], B)
    assert 0 < d["share_of_perfect_foresight"] <= 1
    assert d["cvar_5"] >= d["worst_day"]


def test_hand_settled_week() -> None:
    # Flat $20 nights and $120 evenings every day, forecast exactly.
    price = np.full(24, 60.0)
    price[:4], price[17:21] = 20.0, 120.0
    actual = np.tile(price, (7, 1))
    q = np.repeat(actual[:, :, None], LEVELS.size, axis=2)
    m = Market([date(2025, 11, 3) + timedelta(days=i) for i in range(7)], q, LEVELS, actual)
    o = simulate(m, B, lambda i, s: strategies_schedule(m, i, s))
    # From 200 MWh: fill 160 MWh, sell down to 40 MWh, then refill 160 MWh at the $60 hours.
    eta = B.eta
    buy, sell, refill = 160 / eta, 320 * eta, 160 / eta
    by_hand = sell * (120 - 10) - buy * (20 + 10) - refill * (60 + 10)
    assert o.revenue.tolist() == pytest.approx([by_hand] * 7)
    assert o.discharged.tolist() == pytest.approx([sell] * 7)


def strategies_schedule(m: Market, i: int, soc: float):  # type: ignore[no-untyped-def]
    from gridcast.battery.dispatch import optimise

    return optimise(m.median()[i], B, soc, (200.0, 200.0))


def test_market_keeps_whole_days_and_earlier_history() -> None:
    days = [date(2025, 11, 1) + timedelta(days=i) for i in range(3)]
    ts = pd.DatetimeIndex(
        he_to_ts_utc(
            pd.Series([d for d in days for _ in range(24)]), pd.Series(list(range(1, 25)) * 3)
        )
    )
    f = pd.DataFrame(
        [(t, q, 50 + 10 * q) for t in ts for q in QUANTILES],
        columns=["target_ts_utc", "quantile", "value"],
    )
    actual = pd.Series(55.0, index=ts).drop(ts[-1])  # last day incomplete
    m = market(f, actual, days[1], days[2], past=None)
    assert m.days == [days[1]]
    assert m.past_pits.shape == (1, 24)
    assert m.past_pits[0, 0] == pytest.approx(0.5)


def test_bootstrap_interval_brackets_the_mean() -> None:
    x = np.random.default_rng(0).normal(100, 20, 200)
    lo, hi = block_bootstrap_ci(x, reps=2000)
    assert lo < x.mean() < hi
    assert 3 < hi - lo < 9  # about 2 x 1.96 x 20 / sqrt(200) = 5.5


def _outcome(daily: np.ndarray) -> Outcome:
    return Outcome(daily, np.zeros(daily.size), np.full(daily.size, 200.0))


def test_champion_is_the_validation_winner() -> None:
    assert _champion() == "lgbm"


def test_difference_is_supported_only_when_the_interval_excludes_zero() -> None:
    rng = np.random.default_rng(0)
    base = rng.normal(1000, 50, 120)
    better = revenue_gap(_outcome(base + rng.normal(40, 20, 120)), _outcome(base))
    same = revenue_gap(_outcome(base + rng.normal(0, 20, 120)), _outcome(base))
    assert better["supported"] is True
    assert better["ci95"][0] > 0
    assert same["supported"] is False


def test_markdown_states_every_registered_test() -> None:
    m, b = toy(28), Battery.default()
    runs = strategies(m, b, day_scenarios(m))
    top = runs["perfect_foresight"]
    table = {k: describe(o, top, b) for k, o in runs.items()}
    gap = revenue_gap(runs["rolling_48h"], runs["median"])
    plan = daily_cycle(m.mean(), b)
    assert np.isclose(plan(0, 200.0).soc(b, 200.0)[-1], 200.0)
    text = markdown(
        {
            "window": {"start": "2025-11-04", "end": "2025-12-01", "days": 28},
            "forecast_model": "toy",
            "strategies": table,
            "rq4a": {"best": "rolling_48h", **gap},
            "o5": {"best": "rolling_48h", **gap},
            "secondary": {"mean": gap},
            "value_of_forecast": gap,
            "rq4b": {
                "models": {"toy": {"crps": 5.0, **table["mean"]}},
                "spearman": -0.9,
                "supported": False,
            },
            "sweeps": {
                "efficiency": {"88%": dict.fromkeys(("perfect_foresight", "median", "mean"), 1.0)}
            },
        }
    )
    assert all(NAMES[k] in text for k in runs)
    assert "RQ4a" in text
    assert "O5" in text
    assert "not supported" in text
