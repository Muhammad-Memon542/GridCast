"""``gridcast site-data``: research data for the project site, built from results files.

Writes ``site/data/site.json``. Every number shown on the site's research page comes from
here (plan §0 rule 6): frozen configs (validation scores), the RQ1 placebo results, the
project config and the pre-registration record. Counts and aggregates only; no raw
Grid Status data (ADR-001).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from gridcast.backtest.freeze import FROZEN_DIR
from gridcast.config import REPO_ROOT, load_project_config, load_yaml

PREREG_COMMIT = "47d695503c10cd6aac072287f75e5dceff35f8d9"
LABELS = {
    "lgbm": "LightGBM + CQR",
    "sarimax": "SARIMAX",
    "lear": "LEAR",
    "naive_d1": "Yesterday's price",
    "naive_d7": "Last week's price",
}
FOUNDATION_LABELS = {"chronos2": "Chronos-2, zero-shot", "blend": "Blend of the two"}


def _git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True)
    return out.stdout


def preregistration() -> dict[str, Any]:
    text = _git("show", f"{PREREG_COMMIT}:PREREGISTRATION.md")
    return {
        "commit": PREREG_COMMIT,
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "registered": "2026-10-15",
        "tag": "prereg-v1.0",
        "url": "https://github.com/Muhammad-Memon542/GridCast/blob/main/PREREGISTRATION.md",
    }


def validation() -> list[dict[str, Any]]:
    rows = []
    for path in sorted(FROZEN_DIR.glob("*.yaml")):
        frozen = load_yaml(path)
        if not str(path.stem).startswith(tuple(LABELS)):
            continue
        scores = frozen["validation_scores"]
        rows.append(
            {
                "model": path.stem,
                "label": LABELS.get(path.stem, path.stem),
                "calibrated": bool(frozen.get("calibrate_cqr")),
                **{
                    k: round(float(scores[k]), 4)
                    for k in (
                        "crps",
                        "mae",
                        "rmse",
                        "rmae",
                        "coverage_80",
                        "coverage_90",
                        "width_90",
                    )
                },
            }
        )
    return sorted(rows, key=lambda r: r["crps"])


def placebo() -> dict[str, Any]:
    path = REPO_ROOT / "docs" / "results" / "rq1_placebo.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "statistics": data.get("placebo_statistics", []),
        "quantiles_50_90_95": data.get("placebo_reference", {}).get(
            "placebo_quantiles_50_90_95", {}
        ),
    }


def rq1() -> dict[str, Any]:
    """The go-live verdict (after G1): observed statistics, calibrated p-values, verdicts."""
    path = REPO_ROOT / "docs" / "results" / "rq1.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    rule = data["registered_rule"]
    return {
        "observed": data["calibrated"]["observed"],
        "p_values": data["calibrated"]["p_values"],
        "supported": data["calibrated"]["supported"],
        "registered_rule_supported": rule["supported"],
        "daily_mean": rule["daily_mean"],
        "window": rule["window"],
    }


def rq2_test() -> dict[str, Any]:
    """Test-window results of the frozen specialist models (after G1), for the research page."""
    path = REPO_ROOT / "docs" / "results" / "rq2.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    keys = ("crps", "mae", "rmae", "coverage_80", "coverage_90", "width_90")
    models = []
    for label, sc in data["models"].items():
        base = label.removesuffix("+cqr")
        models.append(
            {
                "model": label,
                "label": LABELS.get(base, base),
                **{k: round(float(sc[k]), 5) for k in keys},
            }
        )
    o3 = {
        target: {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}
        for target, r in data.get("o3", {}).items()
    }
    daily = data.get("daily_crps", {})
    dates = sorted({d for series in daily.values() for d in series})
    race = {
        LABELS.get(label.removesuffix("+cqr"), label): [series.get(d) for d in dates]
        for label, series in daily.items()
    }
    return {
        "window": data["window"],
        "champion": LABELS.get(str(data["champion"]).removesuffix("+cqr"), data["champion"]),
        "models": sorted(models, key=lambda r: r["crps"]),
        "o3": o3,
        "race": {"dates": dates, "daily_crps": race},
    }


def rq2_tsfm() -> dict[str, Any]:
    """Zero-shot foundation model and blend on the same test window (RQ2a, RQ2b)."""
    path = REPO_ROOT / "docs" / "results" / "rq2_tsfm.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    test = data["registered"]
    keys = ("crps", "mae", "rmae", "coverage_80", "coverage_90", "width_90")
    rows = [
        {
            "model": name,
            "label": FOUNDATION_LABELS[name],
            **{k: round(float(data["models"][name][k]), 5) for k in keys},
        }
        for name in (test["tsfm"], "blend")
    ]
    versus = {
        rival: {k: round(float(c[k]), 6) for k in ("dm", "holm_p", "days_better")}
        for rival, c in test["comparisons"].items()
    }
    return {
        "models": rows,
        "specialist": test["specialist"],
        "versus": versus,
        "rq2a_supported": test["rq2a_supported"],
        "rq2b_supported": test["rq2b_supported"],
        "tsfm_beats_specialist": test["tsfm_beats_specialist"],
        "blend_weight": data["blend"]["tsfm_weight"],
        "blend_p": data["blend"]["p_two_sided"],
        "cold_snap_crps": data["cold_snap_crps"],
    }


def rq4() -> dict[str, Any]:
    """The battery study (M5): registered comparisons and the post hoc decomposition."""
    path = REPO_ROOT / "docs" / "results" / "rq4.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    post = data["post_hoc_decomposition"]
    keep = ("revenue_per_mw_year", "share_of_perfect_foresight")

    def short(row: dict[str, Any]) -> dict[str, float]:
        return {k: round(float(row[k]), 4) for k in keep}

    def gap(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "per_day": round(float(row["mean_per_day"]), 1),
            "ci95": [round(float(v), 1) for v in row["ci95"]],
        }

    return {
        "window": data["window"],
        "best": data["rq4a"]["best"],
        "strategies": {k: short(v) for k, v in data["strategies"].items()},
        "naive_forecast_24h": short(data["rq4b"]["models"]["naive_d1"]),
        "vs_median": gap(data["rq4a"]),
        "vs_rule_of_thumb": gap(data["o5"]),
        "horizon": gap(post["horizon_effect"]),
        "distribution": gap(post["distribution_effect"]),
        "forecast": gap(post["forecast_effect_48h"]),
    }


def status(rq1_result: dict[str, Any], rq2_result: dict[str, Any]) -> dict[str, str]:
    rq1_text = "Placebo reference ready; go-live verdict after the data gate (G1)"
    if rq1_result:
        p = rq1_result["p_values"]
        rq1_text = (
            f"Verdict: no break in price level (p = {p['chow_f_mean']:.2f}), but volatility"
            f" shifted more than at any of 48 placebo dates (p = {p['chow_f_log_sd']:.3f})."
            " Hypothesis (level and volatility) not supported"
        )
    rq2_text = "Specialist models tuned and validated; foundation models not started"
    if rq2_result:
        rq2_text = (
            f"Specialists scored on the test year ({rq2_result['window']['days']} days);"
            " foundation-model comparison follows in M4"
        )
    if rq2_tsfm():
        rq2_text = (
            "Zero-shot Chronos-2 beats the tuned specialists on the test year; further"
            " foundation models and fine-tuning follow"
        )
    return {
        "rq1": rq1_text,
        "rq2": rq2_text,
        "rq3": "Not started; follows the foundation models (M4)",
        "rq4": "Complete on the test year (docs/results/rq4.md)",
    }


def build(out: Path | None = None) -> Path:
    project = load_project_config()
    payload = {
        "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "code_git_sha": _git("rev-parse", "--short", "HEAD").strip(),
        "project": {
            "issue_time_local": str(project.forecast.issue_time_local)[:5],
            "quantiles": list(project.forecast.quantiles),
            "go_live": str(project.market.go_live),
            "splits": {
                "validation": {
                    "start": str(project.splits.validation.start),
                    "end": str(project.splits.validation.end),
                },
                "test": {"start": str(project.splits.test.start), "end": None},
            },
            "battery": {
                "power_mw": project.battery.power_mw,
                "energy_mwh": project.battery.energy_mwh,
            },
        },
        "preregistration": preregistration(),
        "validation": {"window": "2025-07-01 to 2025-10-31", "models": validation()},
        "rq1_placebo": placebo(),
        "rq1": rq1(),
        "rq2_test": rq2_test(),
        "rq2_tsfm": rq2_tsfm(),
        "rq4": rq4(),
        "status": status(rq1(), rq2_test()),
    }
    out = out or REPO_ROOT / "site" / "data" / "site.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    return out
