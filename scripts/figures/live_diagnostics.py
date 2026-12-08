"""Live out-of-sample diagnostics for the technical report.

Joins the published forecasts (``forecasts/YYYY/MM/*.json``) with the hourly actual prices
that each version of ``scorecard.json`` lists under ``recent_hours``, then draws three
figures and writes the numbers quoted in the report.

Usage:
    python scripts/figures/live_diagnostics.py LOG_DIR ACTUALS_JSON OUT_DIR

LOG_DIR is a checkout of GridCast-forecasts. ACTUALS_JSON maps ``ts_utc`` to the actual
day-ahead price (built from the scorecard history with ``git show``).
"""

import glob
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

plt.rcParams.update(
    {"font.size": 8, "font.family": "serif", "axes.spines.top": False, "axes.spines.right": False}
)
BLUE, RED, GREY = "#2a78d6", "#d1495b", "#555555"


def load(log_dir: str, actuals_path: str) -> tuple[pd.DataFrame, np.ndarray]:
    actual = json.loads(Path(actuals_path).read_text())
    rows = []
    for path in sorted(glob.glob(f"{log_dir}/forecasts/*/*/*.json")):
        fc = json.loads(Path(path).read_text())
        levels = fc["quantile_levels"]
        for h in fc["hours"]:
            rows.append(
                {
                    "day": fc["target_day"],
                    "ts": h["ts_utc"],
                    "he": h["hour_ending"],
                    "y": actual.get(h["ts_utc"]),
                    **{f"q{lv}": q for lv, q in zip(levels, h["quantiles"], strict=True)},
                }
            )
    df = pd.DataFrame(rows).dropna(subset=["y"])
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df, np.array(levels)


def main(log_dir: str, actuals_path: str, out_dir: str) -> None:
    df, levels = load(log_dir, actuals_path)
    cols = [f"q{lv}" for lv in levels]
    q, y = df[cols].to_numpy(), df["y"].to_numpy()
    out = Path(out_dir)

    # 1. Reliability and PIT histogram
    observed = (y[:, None] <= q).mean(axis=0)
    pit = np.bincount((y[:, None] > q).sum(axis=1), minlength=len(levels) + 1)
    widths = np.diff(np.concatenate([[0.0], levels, [1.0]]))
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(6.3, 2.5))
    a1.plot([0, 1], [0, 1], color=GREY, lw=0.8, ls="--")
    a1.plot(levels, observed, "o-", color=BLUE, ms=3, lw=1.2)
    a1.set_xlabel("Nominal quantile level $\\tau$")
    a1.set_ylabel("Share of prices $\\leq \\hat q_\\tau$")
    a1.set_title("(a) Quantile reliability", loc="left", fontsize=8)
    edges = np.concatenate([[0.0], levels, [1.0]])
    a2.bar(
        edges[:-1],
        pit / len(y) / widths,
        width=widths,
        align="edge",
        color=BLUE,
        edgecolor="white",
        lw=0.5,
    )
    a2.axhline(1.0, color=GREY, lw=0.8, ls="--")
    a2.set_xlabel("PIT (between published quantiles)")
    a2.set_ylabel("Density")
    a2.set_title("(b) PIT histogram", loc="left", fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "live_reliability.pdf")

    # 2. By hour of day
    pin = np.maximum(levels * (y[:, None] - q), (levels - 1) * (y[:, None] - q)).mean(axis=1)
    by = df.assign(crps=pin).groupby("he").agg(crps=("crps", "mean"), price=("y", "mean"))
    fig, a1 = plt.subplots(figsize=(6.3, 2.2))
    a1.bar(by.index, by["crps"], color=BLUE, width=0.75)
    a1.set_xlabel("Hour ending (EST)")
    a1.set_ylabel("Mean CRPS ($/MWh)")
    a1.set_xticks(range(1, 25))
    a2 = a1.twinx()
    a2.spines["right"].set_visible(True)
    a2.plot(by.index, by["price"], color=RED, lw=1.4, marker="o", ms=2.5)
    a2.set_ylabel("Mean price ($/MWh)", color=RED)
    a2.tick_params(axis="y", colors=RED)
    fig.tight_layout()
    fig.savefig(out / "live_by_hour.pdf")

    # 3. Fan chart, last 14 delivery days
    last = df[df["day"].isin(sorted(df["day"].unique())[-14:])].sort_values("ts")
    t = last["ts"].dt.tz_convert("Etc/GMT+5")
    fig, ax = plt.subplots(figsize=(6.3, 2.5))
    ax.fill_between(
        t, last["q0.05"], last["q0.95"], color=BLUE, alpha=0.18, lw=0, label="90% interval"
    )
    ax.fill_between(
        t, last["q0.25"], last["q0.75"], color=BLUE, alpha=0.35, lw=0, label="50% interval"
    )
    ax.plot(t, last["q0.5"], color=BLUE, lw=0.9, label="Median")
    ax.plot(t, last["y"], color=RED, lw=0, marker=".", ms=2.2, label="Actual")
    ax.set_ylabel("Day-ahead OZP ($/MWh)")
    ax.legend(frameon=False, ncol=4, loc="upper left", fontsize=7)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out / "live_fan.pdf")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
