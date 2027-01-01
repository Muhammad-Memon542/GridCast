"""``gridcast battery``: RQ4 on validation (choose), then on the test window (score).

``--validation`` picks lambda and the best probabilistic strategy and writes
configs/battery_selected.yaml. The test run opens the ADR-011 seal with that file, so it only
works once the choice is committed. Results: docs/results/rq4.{md,json}.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from scipy.stats import spearmanr

from gridcast.backtest.dataset import truth
from gridcast.backtest.engine import git_sha
from gridcast.backtest.freeze import FROZEN_DIR, frozen_path, load_frozen
from gridcast.backtest.runner import load_backtest_config, run_test, run_validation
from gridcast.backtest.seal import WindowSeal
from gridcast.battery.dispatch import Array, Battery, Schedule, optimise
from gridcast.battery.study import (
    LAMBDAS,
    Market,
    Outcome,
    Plan,
    block_bootstrap_ci,
    day_scenarios,
    describe,
    market,
    perfect_foresight,
    simulate,
    strategies,
)
from gridcast.config import REPO_ROOT, load_project_config, load_yaml

SELECTION = REPO_ROOT / "configs" / "battery_selected.yaml"
RESULTS = REPO_ROOT / "docs" / "results"
NAMES = {
    "perfect_foresight": "1. Perfect foresight (upper bound)",
    "rule_of_thumb": "2. Rule of thumb (4 cheapest / 4 dearest)",
    "median": "3. Optimised on the median",
    "mean": "4. Optimised on the mean",
    "rolling_48h": "5. 48-hour rolling horizon",
    **{f"cvar_{lam:g}": f"6. Risk-averse, λ = {lam:g}" for lam in LAMBDAS},
}


def _actual(data_dir: Path) -> pd.Series:
    da = pd.read_parquet(data_dir / "silver" / "da_ozp").drop(columns=["month"], errors="ignore")
    return truth(da)


def _specialists() -> list[str]:
    return [p.stem for p in sorted(FROZEN_DIR.glob("*.yaml"))]


def _champion() -> str:
    return min(_specialists(), key=lambda m: float(load_frozen(m)["validation_scores"]["crps"]))


def _validation_forecasts(model: str, data_dir: Path) -> pd.DataFrame:
    frozen = load_frozen(model)
    result, _ = run_validation(
        str(frozen["model"]),
        data_dir=data_dir,
        params={str(frozen["model"]): frozen.get("params") or {}},
        calibrate=bool(frozen.get("calibrate_cqr")),
        out_root=data_dir / "gold" / "forecasts" / "validation",
    )
    return result.forecasts


def model_market(model: str, data_dir: Path, actual: pd.Series, last_day: date) -> Market:
    frozen = load_frozen(model)
    result, _ = run_test(
        str(frozen["model"]),
        frozen,
        frozen_path(model),
        data_dir=data_dir,
        out_root=data_dir / "gold" / "forecasts" / "test",
        last_day=last_day,
    )
    start = load_project_config().splits.test.start
    past = _validation_forecasts(model, data_dir)
    return market(result.forecasts, actual, start, last_day, past)


def choose(data_dir: Path) -> Path:
    """Validation: pick lambda, then the best of strategies 4, 5 and 6 by mean daily revenue."""
    window = load_backtest_config().validation_eval
    champion, battery = _champion(), Battery.default()
    forecasts = _validation_forecasts(champion, data_dir)
    m = market(forecasts, _actual(data_dir), window.start, window.end, None)
    runs = strategies(m, battery, day_scenarios(m))
    table = {k: describe(o, runs["perfect_foresight"], battery) for k, o in runs.items()}

    def value(name: str) -> float:
        return float(table[name]["revenue_per_day"])

    cvar = max((f"cvar_{lam:g}" for lam in LAMBDAS), key=value)
    best = max(("mean", "rolling_48h", cvar), key=value)
    payload = {
        "study": "RQ4 battery",
        "forecast_model": champion,
        "window": [str(window.start), str(window.end)],
        "cvar_strategy": cvar,
        "best_probabilistic_strategy": best,
        "validation": table,
        "frozen_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "code_git_sha": git_sha(),
    }
    SELECTION.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return SELECTION


def daily_cycle(path: Array, battery: Battery) -> Plan:
    """Optimise each day on ``path`` and return to half charge every night."""
    half = (battery.energy / 2, battery.energy / 2)

    def plan(i: int, soc: float) -> Schedule:
        return optimise(path[i], battery, soc, half)

    return plan


def _two_days(path: Array, battery: Battery) -> Plan:
    """Strategy 5's horizon on a single price path: plan 48 h, commit the first 24."""

    def plan(i: int, soc: float) -> Schedule:
        both = np.concatenate([path[i], path[i]])
        return optimise(both, battery, soc, (battery.energy / 2, battery.soc_max))

    return plan


def revenue_gap(a: Outcome, b: Outcome, seed: int = 0) -> dict[str, Any]:
    d = a.revenue - b.revenue
    lo, hi = block_bootstrap_ci(d, seed=seed)
    return {
        "mean_per_day": float(d.mean()),
        "ci95": [lo, hi],
        "supported": bool(lo > 0),
        "better_days": float((d > 1e-6).mean()),
    }


def run(data_dir: Path) -> dict[str, Any]:
    """The test window, once, with the committed validation choice."""
    project = load_project_config()
    chosen = load_yaml(SELECTION)
    seal = WindowSeal.open_with(project.splits.test.start, SELECTION)
    last = date.fromisoformat(json.loads((RESULTS / "rq2.json").read_text())["window"]["end"])
    seal.check(last)
    battery, actual = Battery.default(), _actual(data_dir)
    champion, best = str(chosen["forecast_model"]), str(chosen["best_probabilistic_strategy"])
    m = model_market(champion, data_dir, actual, last)
    scen = day_scenarios(m)
    runs = strategies(m, battery, scen)
    top = runs["perfect_foresight"]
    probabilistic = ("mean", "rolling_48h", str(chosen["cvar_strategy"]))

    # RQ4b and the value of the forecast: every model through strategy 4
    rq2 = json.loads((RESULTS / "rq2.json").read_text())["models"]
    by_model: dict[str, dict[str, Any]] = {}
    per_model = {}
    for name in _specialists():
        mm = m if name == champion else model_market(name, data_dir, actual, last)
        o = simulate(mm, battery, daily_cycle(mm.mean(), battery))
        per_model[name] = o
        key = next(k for k in rq2 if k.removesuffix("+cqr") == name)
        by_model[name] = {"crps": rq2[key]["crps"], **describe(o, top, battery)}
    rho = spearmanr(
        [v["crps"] for v in by_model.values()],
        [v["revenue_per_day"] for v in by_model.values()],
    )

    # Post hoc control (§12, 2027-01-01): strategy 5 changes the horizon as well as the input.
    # The same 48-hour plan on the median, and on yesterday's prices, separates the two.
    control = simulate(m, battery, _two_days(m.median(), battery))
    naive = model_market("naive_d1", data_dir, actual, last)
    naive_48h = simulate(naive, battery, _two_days(naive.median(), battery))
    decomposition = {
        "median_48h": describe(control, top, battery),
        "naive_d1_48h": describe(naive_48h, top, battery),
        "horizon_effect": revenue_gap(control, runs["median"]),
        "distribution_effect": revenue_gap(runs["rolling_48h"], control),
        "forecast_effect_48h": revenue_gap(control, naive_48h),
    }

    sweeps: dict[str, dict[str, dict[str, float]]] = {"efficiency": {}, "degradation": {}}
    variants = [
        *(
            ("efficiency", f"{e:.0%}", replace(battery, eta=float(np.sqrt(e))))
            for e in (0.85, 0.88, 0.90)
        ),
        *(("degradation", f"${k:g}", replace(battery, kappa=k)) for k in (5.0, 10.0, 20.0)),
    ]
    plans = {"median": m.median(), "mean": m.mean()}
    for group, label, b in variants:
        pf = perfect_foresight(m, b)
        row = {"perfect_foresight": float(pf.revenue.mean() * 365 / b.power)}
        for k, q in plans.items():
            o = simulate(m, b, daily_cycle(q, b))
            row[k] = float(o.revenue.mean() * 365 / b.power)
        sweeps[group][label] = row

    cold = [i for i, d in enumerate(m.days) if date(2026, 1, 25) <= d <= date(2026, 1, 29)]
    return {
        "window": {"start": str(m.days[0]), "end": str(m.days[-1]), "days": len(m.days)},
        "forecast_model": champion,
        "selection": {k: chosen[k] for k in ("cvar_strategy", "best_probabilistic_strategy")},
        "strategies": {k: describe(o, top, battery) for k, o in runs.items()},
        "rq4a": {"best": best, **revenue_gap(runs[best], runs["median"])},
        "o5": {"best": best, **revenue_gap(runs[best], runs["rule_of_thumb"])},
        "secondary": {k: revenue_gap(runs[k], runs["median"]) for k in probabilistic},
        "post_hoc_decomposition": decomposition,
        "value_of_forecast": revenue_gap(per_model[champion], per_model["naive_d1"]),
        "rq4b": {
            "models": by_model,
            "spearman": float(rho.statistic),
            "supported": bool(abs(float(rho.statistic)) < 0.5),
        },
        "sweeps": sweeps,
        "cold_snap_share_of_revenue": {
            k: float(o.revenue[cold].sum() / o.revenue.sum()) for k, o in runs.items()
        },
        "daily": {
            "days": [str(d) for d in m.days],
            **{k: [round(float(v), 1) for v in o.revenue] for k, o in runs.items()},
        },
        "git_sha": git_sha(),
    }


def _money(v: float) -> str:
    return f"{v:,.0f}"


def _decomposition_lines(r: dict[str, Any], ci: Callable[[dict[str, Any]], str]) -> list[str]:
    d = r.get("post_hoc_decomposition")
    if not d:
        return []
    share = {k: f"{d[k]['share_of_perfect_foresight']:.1%}" for k in ("median_48h", "naive_d1_48h")}
    return [
        "## Where the gain comes from (post hoc, not registered)",
        "",
        "Strategy 5 differs from strategy 3 in two ways: it uses the forecast distribution, and"
        " it plans 48 hours instead of 24. Running the same 48-hour plan on the **median**"
        " forecast separates them:",
        "",
        f"- **Longer horizon** (48 h on the median minus strategy 3): {ci(d['horizon_effect'])}.",
        f"- **Forecast distribution** (strategy 5 minus 48 h on the median):"
        f" {ci(d['distribution_effect'])}.",
        f"- **Better forecast** (48 h on our median minus 48 h on yesterday's prices):"
        f" {ci(d['forecast_effect_48h'])}.",
        "",
        f"The 48-hour plan on the median earns {share['median_48h']} of perfect foresight; on"
        f" yesterday's prices, {share['naive_d1_48h']}.",
        "",
    ]


def markdown(r: dict[str, Any]) -> str:
    w, a, o5, b = r["window"], r["rq4a"], r["o5"], r["rq4b"]
    lines = [
        "# RQ4 — Does better uncertainty make a battery more money?",
        "",
        f"100 MW / 400 MWh battery, {w['start']} to {w['end']} ({w['days']} days), scheduled at"
        f" 09:00 the day before on `{r['forecast_model']}` forecasts and settled at the actual"
        " day-ahead price, net of $10/MWh degradation. Rules: pre-registration §7 and §12"
        " (2027-01-01, fixed before any revenue was computed). Generated by `gridcast battery`.",
        "",
        "## Strategies",
        "",
        "| Strategy | $/MW-year | % of perfect foresight | Cycles/day | Worst day ($) |"
        " Mean of worst 5% ($) | Losing days |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for k, v in r["strategies"].items():
        lines.append(
            f"| {NAMES[k]} | {_money(v['revenue_per_mw_year'])}"
            f" | {v['share_of_perfect_foresight']:.1%} | {v['cycles_per_day']:.2f}"
            f" | {_money(v['worst_day'])} | {_money(v['cvar_5'])} | {v['losing_days']:.1%} |"
        )

    def ci(d: dict[str, Any]) -> str:
        return (
            f"{d['mean_per_day']:+,.0f} $/day (95% CI {d['ci95'][0]:+,.0f} to"
            f" {d['ci95'][1]:+,.0f}; better on {d['better_days']:.0%} of days)"
        )

    verdict = {True: "**supported**", False: "**not supported**"}
    lines += [
        "",
        "## Registered tests",
        "",
        f"- **RQ4a, probabilistic dispatch adds value:** {verdict[a['supported']]}."
        f" {NAMES[a['best']]} (chosen on validation) minus strategy 3: {ci(a)}.",
        f"- **O5, decision value (primary endpoint):** {verdict[o5['supported']]}."
        f" The same strategy minus the rule of thumb: {ci(o5)}.",
        f"- **RQ4b, accuracy correlates only loosely with revenue (|rho| < 0.5):**"
        f" {verdict[b['supported']]}. Spearman's rho between test CRPS and revenue is"
        f" {b['spearman']:.2f} over {len(b['models'])} models, too few to read much into.",
        "",
        *_decomposition_lines(r, ci),
        "## Secondary",
        "",
        "Each probabilistic strategy minus strategy 3 (median):",
        "",
        *[f"- {NAMES[k]}: {ci(d)}" for k, d in r["secondary"].items()],
        "",
        f"Value of the forecast, strategy 4 on `{r['forecast_model']}` minus strategy 4 on"
        f" yesterday's prices: {ci(r['value_of_forecast'])}.",
        "",
        "| Model (strategy 4) | Test CRPS | $/MW-year | % of perfect foresight |",
        "| --- | --- | --- | --- |",
    ]
    for k, v in sorted(b["models"].items(), key=lambda kv: kv[1]["crps"]):
        lines.append(
            f"| `{k}` | {v['crps']:.2f} | {_money(v['revenue_per_mw_year'])}"
            f" | {v['share_of_perfect_foresight']:.1%} |"
        )
    lines += [
        "",
        "## Sensitivity ($/MW-year)",
        "",
        "| Setting | Perfect foresight | Median | Mean |",
        "| --- | --- | --- | --- |",
    ]
    for group, rows in r["sweeps"].items():
        for label, v in rows.items():
            lines.append(
                f"| {group.capitalize()} {label} | {_money(v['perfect_foresight'])}"
                f" | {_money(v['median'])} | {_money(v['mean'])} |"
            )
    lines += [
        "",
        "Battery size (10 to 250 MW at 4 hours) does not change $/MW-year: the battery is a"
        " price-taker, so revenue scales exactly with its power. A real 250 MW unit would move"
        " prices against itself (registered limitation, §8).",
        "",
    ]
    return "\n".join(lines)


def build(data_dir: Path) -> Path:
    r = run(data_dir)
    (RESULTS / "rq4.json").write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    out = RESULTS / "rq4.md"
    out.write_text(markdown(r), encoding="utf-8")
    return out
