"""``gridcast tsfm-test``: zero-shot foundation models on the test window (RQ2a, RQ2b, M4).

Rules fixed in ADR-015 before the window was opened for these models. Foundation models are
frozen in ``configs/frozen/tsfm/`` so that adding one never changes the specialists' published
results. Forecasts are made in the ``tsfm`` environment (``scripts/research/tsfm_test.py``);
this module only scores the cache, so PyTorch and LightGBM never share a process (V-14).
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from scipy.stats import spearmanr

from gridcast.backtest.dataset import truth
from gridcast.backtest.engine import BacktestResult, git_sha
from gridcast.backtest.freeze import FROZEN_DIR, TSFM_DIR, frozen_path, load_frozen
from gridcast.backtest.runner import (
    evaluate,
    load_backtest_config,
    load_features,
    run_test,
    run_validation,
    validation_spike_threshold,
)
from gridcast.backtest.seal import WindowSeal
from gridcast.battery.dispatch import Battery
from gridcast.battery.report import model_market
from gridcast.battery.study import (
    block_bootstrap_ci,
    day_scenarios,
    describe,
    strategies,
)
from gridcast.config import REPO_ROOT, load_project_config, load_yaml
from gridcast.evaluate.metrics import Scores
from gridcast.evaluate.report import _p, comparison_markdown, daily_losses
from gridcast.evaluate.significance import dm_test, gw_test, holm

ENSEMBLE = REPO_ROOT / "configs" / "ensemble_selected.yaml"
WEIGHTS = tuple(round(i / 10, 1) for i in range(11))
BLEND = "blend"
COLD_SNAP = (date(2026, 1, 25), date(2026, 1, 29))


def blend(a: pd.DataFrame, b: pd.DataFrame, weight: float) -> pd.DataFrame:
    """Quantile averaging: ``(1 - weight) * a + weight * b``, level by level."""
    keys = ["target_ts_utc", "quantile"]
    joined = a[[*keys, "value"]].merge(b[[*keys, "value"]], on=keys, suffixes=("_a", "_b"))
    value = (1 - weight) * joined["value_a"] + weight * joined["value_b"]
    return joined[keys].assign(value=value)


def best_by_validation(models: list[str]) -> str:
    """The best model is always named by validation CRPS, never by the test window."""
    return min(models, key=lambda m: float(load_frozen(m)["validation_scores"]["crps"]))


def _stems(folder: Path) -> list[str]:
    return [p.stem for p in sorted(folder.glob("*.yaml"))]


def _actual(data_dir: Path) -> tuple[pd.DataFrame, pd.Series]:
    da = pd.read_parquet(data_dir / "silver" / "da_ozp").drop(columns=["month"], errors="ignore")
    return da, truth(da)


def choose_blend(data_dir: Path) -> Path:
    """Validation: the weight on the best foundation model against the best specialist."""
    specialist = best_by_validation(_stems(FROZEN_DIR))
    tsfm = best_by_validation(_stems(TSFM_DIR))
    _, actual = _actual(data_dir)

    def forecasts(model: str) -> pd.DataFrame:
        frozen = load_frozen(model)
        result, _ = run_validation(
            model,
            data_dir=data_dir,
            params={model: frozen.get("params") or {}},
            calibrate=True,
            out_root=data_dir / "gold" / "forecasts" / "validation",
        )
        if frozen.get("calibrate_cqr"):
            return result.forecasts
        return result.forecasts.assign(value=result.forecasts["value_raw"])

    a, b = forecasts(specialist), forecasts(tsfm)
    crps = {w: float(daily_losses(blend(a, b, w), actual)["crps"].mean()) for w in WEIGHTS}
    payload = {
        "study": "RQ2 blend (secondary)",
        "specialist": specialist,
        "tsfm": tsfm,
        "tsfm_weight": min(crps, key=crps.__getitem__),
        "validation_crps": {str(w): round(v, 4) for w, v in crps.items()},
        "frozen_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "code_git_sha": git_sha(),
    }
    ENSEMBLE.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return ENSEMBLE


def crps_reduction(ours: pd.Series, theirs: pd.Series, reps: int = 10_000) -> dict[str, Any]:
    """Relative CRPS reduction with a 95% moving-block bootstrap interval (7-day blocks)."""
    a, b = ours.to_numpy(dtype="float64"), theirs.to_numpy(dtype="float64")
    n, block = a.size, 7
    starts = np.random.default_rng(0).integers(0, n - block + 1, (reps, n // block + 1))
    idx = (starts[:, :, None] + np.arange(block)).reshape(reps, -1)[:, :n]
    draws = 1 - a[idx].mean(axis=1) / b[idx].mean(axis=1)
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {"reduction": float(1 - a.mean() / b.mean()), "ci95": [float(lo), float(hi)]}


def registered_tests(losses: dict[str, pd.DataFrame], tsfm: str, specialist: str) -> dict[str, Any]:
    """RQ2a and RQ2b: three two-sided DM tests on daily CRPS, Holm-adjusted as one family."""
    rivals = ["naive_d7", "sarimax", specialist]
    days = sorted(set.intersection(*(set(losses[m].index) for m in [tsfm, *rivals])))
    ours = losses[tsfm].loc[days, "crps"]
    rows: dict[str, dict[str, float]] = {}
    for rival in rivals:
        theirs = losses[rival].loc[days, "crps"]
        dm = dm_test(ours, theirs)
        rows[rival] = {
            "crps_tsfm": float(ours.mean()),
            "crps_rival": float(theirs.mean()),
            "dm": dm.statistic,
            "p": dm.p_value,
            "gw_p": gw_test(ours, theirs).p_value,
            "days_better": float((ours < theirs).mean()),
        }
    for row, adjusted in zip(rows.values(), holm([r["p"] for r in rows.values()]), strict=True):
        row["holm_p"] = adjusted

    def beats(rival: str, sign: int) -> bool:
        return sign * rows[rival]["dm"] < 0 and rows[rival]["holm_p"] < 0.05

    return {
        "tsfm": tsfm,
        "specialist": specialist,
        "days": len(days),
        "comparisons": rows,
        "rq2a_supported": beats("naive_d7", 1) and beats("sarimax", 1),
        "rq2b_supported": beats(specialist, -1),
        "tsfm_beats_specialist": beats(specialist, 1),
    }


def battery_check(
    data_dir: Path, model: str, crps: float, actual: pd.Series, last_day: date
) -> dict[str, Any]:
    """RQ4 strategies 3, 4 and 5 on another model's forecasts (§12, 2027-01-01; secondary)."""
    published = json.loads((REPO_ROOT / "docs/results/rq4.json").read_text(encoding="utf-8"))
    battery = Battery.default()
    m = model_market(model, data_dir, actual, last_day)
    runs = strategies(m, battery, day_scenarios(m))
    top = runs["perfect_foresight"]
    days = [str(d) for d in m.days]
    if days != published["daily"]["days"]:
        raise ValueError("the battery windows differ")
    ours, lead = {}, {}
    for name in ("median", "mean", "rolling_48h"):
        ours[name] = describe(runs[name], top, battery)
        gap = runs[name].revenue - pd.Series(published["daily"][name]).to_numpy()
        lo, hi = block_bootstrap_ci(gap, seed=0)
        lead[name] = {"mean_per_day": float(gap.mean()), "ci95": [lo, hi]}
    table = {k: (v["crps"], v["revenue_per_day"]) for k, v in published["rq4b"]["models"].items()}
    table[model] = (crps, float(ours["mean"]["revenue_per_day"]))
    rho = spearmanr([c for c, _ in table.values()], [r for _, r in table.values()])
    return {
        "model": model,
        "against": published["forecast_model"],
        "strategies": ours,
        "lead_over_published": lead,
        "spearman_six_models": float(rho.statistic),
    }


def build(data_dir: Path, last_day: date, out: Path = Path("docs/results/rq2_tsfm.md")) -> Path:
    da, actual = _actual(data_dir)
    cfg, start = load_backtest_config(), load_project_config().splits.test.start
    specialists, tsfms = _stems(FROZEN_DIR), _stems(TSFM_DIR)
    forecasts: dict[str, pd.DataFrame] = {}
    scores: dict[str, Scores] = {}
    for model in [*specialists, *tsfms]:
        result, scores[model] = run_test(
            model,
            load_frozen(model),
            frozen_path(model),
            data_dir=data_dir,
            out_root=data_dir / "gold" / "forecasts" / "test",
            last_day=last_day,
        )
        forecasts[model] = result.forecasts
    chosen = load_yaml(ENSEMBLE)
    WindowSeal.open_with(start, ENSEMBLE)
    weight = float(chosen["tsfm_weight"])
    forecasts[BLEND] = blend(forecasts[chosen["specialist"]], forecasts[chosen["tsfm"]], weight)
    scores[BLEND] = evaluate(
        BacktestResult(forecasts=forecasts[BLEND]),
        load_features(data_dir, last_day, cfg),
        da,
        validation_spike_threshold(da, cfg),
    )
    losses = {m: daily_losses(f, actual) for m, f in forecasts.items()}
    tsfm, specialist = best_by_validation(tsfms), best_by_validation(specialists)
    tests = registered_tests(losses, tsfm, specialist)
    daily = pd.DataFrame({m: frame["crps"] for m, frame in losses.items()}).dropna()
    month = pd.Series([f"{d:%Y-%m}" for d in daily.index], index=daily.index)
    snap = [d for d in daily.index if COLD_SNAP[0] <= d <= COLD_SNAP[1]]
    rest = daily.drop(index=snap)
    pairs = {f"{BLEND} vs {m}": dm_test(daily[BLEND], daily[m]).p_value for m in (specialist, tsfm)}
    record = {
        "window": {"start": str(start), "end": str(last_day), "days": len(daily)},
        "models": {m: s.as_dict() for m, s in scores.items()},
        "registered": tests,
        "crps_reduction": {m: crps_reduction(daily[tsfm], daily[m]) for m in specialists},
        "blend": {**chosen, "p_two_sided": pairs},
        "monthly_crps": daily.groupby(month).mean().round(3).to_dict("index"),
        "cold_snap_crps": daily.loc[snap].mean().round(2).to_dict(),
        "without_cold_snap": {
            "crps": rest.mean().round(3).to_dict(),
            "p_tsfm_vs_specialist": dm_test(rest[tsfm], rest[specialist]).p_value,
        },
        "battery": battery_check(data_dir, tsfm, scores[tsfm].crps, actual, last_day),
        "daily_crps": {
            m: {str(d): round(float(v), 4) for d, v in daily[m].items()} for m in (*tsfms, BLEND)
        },
        "git_sha": git_sha(),
    }
    out.with_suffix(".json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    note = (
        f"Test window {start} to {last_day} ({len(daily)} delivery days). Foundation models are"
        " zero-shot: nothing is trained on Ontario prices. Rules: pre-registration §7 and"
        " ADR-015, fixed before the window was opened for these models. The specialists are the"
        " same cached forecasts as in `rq2.md`. Generated by `gridcast tsfm-test`."
    )
    title = "RQ2a and RQ2b: zero-shot foundation models against tuned specialists"
    table = comparison_markdown(scores, losses, title=title, note=note)
    out.write_text(table + "\n".join(_lines(record)) + "\n", encoding="utf-8")
    return out


def _lines(r: dict[str, Any]) -> list[str]:
    t, b = r["registered"], r["blend"]
    say = {True: "**supported**", False: "**not supported**"}
    lines = [
        "",
        "## Registered tests",
        "",
        f"`{t['tsfm']}` is the foundation model and `{t['specialist']}` the specialist with the"
        " lowest validation CRPS. Two-sided Diebold-Mariano tests on daily CRPS, one Holm family.",
        "",
        "| Against | CRPS, foundation | CRPS, rival | DM stat | Holm p | GW p | Better days |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for rival, c in t["comparisons"].items():
        lines.append(
            f"| `{rival}` | {c['crps_tsfm']:.3f} | {c['crps_rival']:.3f} | {c['dm']:.2f}"
            f" | {_p(c['holm_p'])} | {_p(c['gw_p'])} | {c['days_better']:.0%} |"
        )
    snap, rest, bat = r["cold_snap_crps"], r["without_cold_snap"], r["battery"]
    plans = {
        "median": "3. Optimised on the median",
        "mean": "4. Optimised on the mean",
        "rolling_48h": "5. 48-hour rolling horizon",
    }
    names = [t["specialist"], t["tsfm"], BLEND]
    return [
        *lines,
        "",
        f"- **RQ2a, zero-shot beats simple baselines:** {say[t['rq2a_supported']]}.",
        f"- **RQ2b, tuned specialists beat zero-shot:** {say[t['rq2b_supported']]}."
        + (" The difference is significant the other way." if t["tsfm_beats_specialist"] else ""),
        "",
        "CRPS reduction against each specialist, with a 95% moving-block bootstrap interval"
        " (7-day blocks): "
        + "; ".join(
            f"`{m}` {c['reduction']:.1%} [{c['ci95'][0]:.1%}, {c['ci95'][1]:.1%}]"
            for m, c in r["crps_reduction"].items()
        )
        + ".",
        "",
        "## Blend (secondary)",
        "",
        f"Quantile average of `{b['specialist']}` and `{b['tsfm']}`, with weight"
        f" {b['tsfm_weight']} on the foundation model chosen on validation"
        " (`configs/ensemble_selected.yaml`). Two-sided DM p, unadjusted: "
        + ", ".join(f"{k}: {v:.2g}" for k, v in b["p_two_sided"].items())
        + ".",
        "",
        "## Where they differ (descriptive)",
        "",
        "| Mean daily CRPS | " + " | ".join(f"`{n}`" for n in names) + " |",
        "| --- |" + " --- |" * len(names),
        *[
            f"| {m} | " + " | ".join(f"{row[n]:.2f}" for n in names) + " |"
            for m, row in r["monthly_crps"].items()
        ],
        "| Cold snap, 25-29 Jan 2026 | " + " | ".join(f"{snap[n]:.1f}" for n in names) + " |",
        "| Without the cold snap | " + " | ".join(f"{rest['crps'][n]:.2f}" for n in names) + " |",
        "",
        f"Without those five days, `{t['tsfm']}` against `{t['specialist']}`:"
        f" two-sided DM p = {rest['p_tsfm_vs_specialist']:.2g}.",
        "",
        "## Battery (secondary)",
        "",
        f"RQ4's strategies on `{bat['model']}` forecasts, against the published run on"
        f" `{bat['against']}` (pre-registration §12).",
        "",
        "| Strategy | $/MW-year | % of perfect foresight | $/day against the published run |",
        "| --- | --- | --- | --- |",
        *[
            f"| {label} | {bat['strategies'][k]['revenue_per_mw_year']:,.0f}"
            f" | {bat['strategies'][k]['share_of_perfect_foresight']:.1%}"
            f" | {bat['lead_over_published'][k]['mean_per_day']:+,.0f}"
            f" (95% CI {bat['lead_over_published'][k]['ci95'][0]:+,.0f} to"
            f" {bat['lead_over_published'][k]['ci95'][1]:+,.0f}) |"
            for k, label in plans.items()
        ],
        "",
        "Spearman's rho between CRPS and strategy 4 revenue over the six models:"
        f" {bat['spearman_six_models']:.2f}.",
    ]
