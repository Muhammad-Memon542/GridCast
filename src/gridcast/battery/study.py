"""RQ4 study (M5-T3..T6): six strategies, settled at the actual day-ahead price.

Rules: PREREGISTRATION.md §7 and the 2027-01-01 entry of §12. The validation window picks
lambda and the best probabilistic strategy; the test window is then run once with them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from gridcast.battery.dispatch import (
    Battery,
    Schedule,
    optimise,
    optimise_cvar,
    rule_of_thumb,
)
from gridcast.battery.scenarios import HOURS, correlation, pit, quantile_mean, scenarios
from gridcast.timeutil.ieso import ts_to_delivery

Array = NDArray[np.float64]
N_SCENARIOS = 300
LAMBDAS = (0.25, 0.5, 1.0)


@dataclass(frozen=True)
class Market:
    """A model's forecasts and the actual prices, aligned by delivery day."""

    days: list[date]
    quantiles: Array  # day x hour x level
    levels: Array
    actual: Array  # day x hour
    past_pits: Array = field(default_factory=lambda: np.empty((0, HOURS)))  # before days[0]

    def median(self) -> Array:
        return np.asarray(
            self.quantiles[:, :, int(np.argmin(np.abs(self.levels - 0.5)))], dtype="float64"
        )

    def mean(self) -> Array:
        return quantile_mean(self.quantiles, self.levels)

    def pits(self) -> Array:
        return np.stack(
            [pit(a, q, self.levels) for a, q in zip(self.actual, self.quantiles, strict=True)]
        )


def market(
    forecasts: pd.DataFrame, actual: pd.Series, start: date, end: date, past: pd.DataFrame | None
) -> Market:
    """Days in [start, end] with 24 forecast hours and 24 actuals. ``past``: earlier forecasts."""

    def cube(frame: pd.DataFrame) -> tuple[list[date], Array, Array, Array]:
        wide = frame.pivot(index="target_ts_utc", columns="quantile", values="value").sort_index()
        y = wide.index.to_series().map(actual)
        day, _ = ts_to_delivery(pd.Series(pd.DatetimeIndex(wide.index)))
        day = pd.Series(day.to_numpy(), index=wide.index)
        ok = y.notna().groupby(day).transform("sum") == HOURS
        wide, y, day = wide[ok], y[ok], day[ok]
        days = list(dict.fromkeys(day))
        q = wide.to_numpy(dtype="float64").reshape(len(days), HOURS, -1)
        levels = np.array([float(c) for c in wide.columns])
        return days, q, levels, y.to_numpy(dtype="float64").reshape(len(days), HOURS)

    days, q, levels, y = cube(forecasts)
    keep = [i for i, d in enumerate(days) if start <= d <= end]
    before = [i for i, d in enumerate(days) if d < start]
    history = [pit(y[i], q[i], levels) for i in before]
    if past is not None and not past.empty:
        pdays, pq, plevels, py = cube(past)
        earlier = [pit(py[i], pq[i], plevels) for i, d in enumerate(pdays) if d < start]
        history = earlier + history
    return Market(
        days=[days[i] for i in keep],
        quantiles=q[keep],
        levels=levels,
        actual=y[keep],
        past_pits=np.stack(history) if history else np.empty((0, HOURS)),
    )


def day_scenarios(m: Market, seed: int = 0) -> list[Array]:
    """Per day, scenarios built only from misses on days already public at issue (<= D-1)."""
    pits = np.vstack([m.past_pits, m.pits()])
    offset = m.past_pits.shape[0]
    out = []
    for i in range(len(m.days)):
        rng = np.random.default_rng([seed, m.days[i].toordinal()])
        corr = correlation(pits[: offset + i])
        out.append(scenarios(m.quantiles[i], m.levels, corr, N_SCENARIOS, rng))
    return out


@dataclass(frozen=True)
class Outcome:
    revenue: Array  # per day, net of degradation
    discharged: Array  # MWh per day
    soc: Array  # end of each day


Plan = Callable[[int, float], Schedule]


def simulate(m: Market, battery: Battery, plan: Plan) -> Outcome:
    """Commit each day's schedule, settle it at the actual price, carry the charge over."""
    soc = battery.energy / 2
    rev, out, socs = [], [], []
    for i in range(len(m.days)):
        s = plan(i, soc)
        day = Schedule(charge=s.charge[:HOURS], discharge=s.discharge[:HOURS])
        path = day.soc(battery, soc)
        if path.min() < battery.soc_min - 1e-3 or path.max() > battery.soc_max + 1e-3:
            raise RuntimeError(f"state of charge out of range on {m.days[i]}")
        soc = float(np.clip(path[-1], battery.soc_min, battery.soc_max))
        rev.append(day.revenue(m.actual[i], battery))
        out.append(float(day.discharge.sum()))
        socs.append(soc)
    return Outcome(np.array(rev), np.array(out), np.array(socs))


def perfect_foresight(m: Market, battery: Battery) -> Outcome:
    """One optimisation over the whole window: an upper bound for every strategy."""
    full = optimise(m.actual.ravel(), battery, battery.energy / 2)
    c, d = full.charge.reshape(-1, HOURS), full.discharge.reshape(-1, HOURS)
    rev = (m.actual * (d - c)).sum(axis=1) - battery.kappa * (c + d).sum(axis=1)
    return Outcome(rev, d.sum(axis=1), full.soc(battery, battery.energy / 2)[HOURS - 1 :: HOURS])


def strategies(
    m: Market, battery: Battery, scen: list[Array] | None, lambdas: tuple[float, ...] = LAMBDAS
) -> dict[str, Outcome]:
    """Every registered strategy. Without ``scen``, only those that need no scenarios."""
    half = battery.energy / 2
    closed = (half, half)
    median, mean = m.median(), m.mean()
    out = {
        "perfect_foresight": perfect_foresight(m, battery),
        "rule_of_thumb": simulate(m, battery, lambda i, s: rule_of_thumb(median[i], battery, s)),
        "median": simulate(m, battery, lambda i, s: optimise(median[i], battery, s, closed)),
        "mean": simulate(m, battery, lambda i, s: optimise(mean[i], battery, s, closed)),
    }
    if scen is None:
        return out

    def rolling(i: int, soc: float) -> Schedule:
        day = scen[i].mean(axis=0)
        return optimise(np.concatenate([day, day]), battery, soc, (half, battery.soc_max))

    out["rolling_48h"] = simulate(m, battery, rolling)
    for lam in lambdas:

        def averse(i: int, soc: float, lam: float = lam) -> Schedule:
            return optimise_cvar(scen[i], battery, soc, closed, lam)

        out[f"cvar_{lam:g}"] = simulate(m, battery, averse)
    return out


def block_bootstrap_ci(
    daily: Array, block: int = 7, reps: int = 10_000, seed: int = 0
) -> tuple[float, float]:
    """95% percentile interval of the mean: moving blocks (pre-registration §6)."""
    n = daily.size
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n - block + 1, size=(reps, int(np.ceil(n / block))))
    idx = (starts[:, :, None] + np.arange(block)).reshape(reps, -1)[:, :n]
    lo, hi = np.percentile(daily[idx].mean(axis=1), [2.5, 97.5])
    return float(lo), float(hi)


def describe(o: Outcome, best: Outcome, battery: Battery) -> dict[str, Any]:
    rev = o.revenue
    worst = np.sort(rev)[: max(1, int(np.ceil(0.05 * rev.size)))]
    return {
        "days": int(rev.size),
        "revenue_per_day": float(rev.mean()),
        "revenue_per_mw_year": float(rev.mean() * 365 / battery.power),
        "share_of_perfect_foresight": float(rev.sum() / best.revenue.sum()),
        "cycles_per_day": float(o.discharged.mean() / battery.energy),
        "revenue_per_mwh_discharged": float(rev.sum() / max(o.discharged.sum(), 1e-9)),
        "worst_day": float(rev.min()),
        "cvar_5": float(worst.mean()),
        "losing_days": float((rev < 0).mean()),
    }
