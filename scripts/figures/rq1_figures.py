"""RQ1 figures (M2-T4): ``make figures`` writes paper/figures/rq1_*.{pdf,png}.

Every number comes from the silver tables and docs/results/rq1*.json, the same sources as
docs/results/rq1.md. Colours: the site's validated pair (blue for the series, orange for
go-live); one y-axis per panel, recessive grid.

Run with the ``figures`` group: ``uv run --group figures python scripts/figures/rq1_figures.py``.
"""

from __future__ import annotations

import json
from datetime import date

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from gridcast.config import REPO_ROOT, load_project_config
from gridcast.evaluate.regime import comparable_series, daily_stats

OUT = REPO_ROOT / "paper" / "figures"
RESULTS = REPO_ROOT / "docs" / "results"
BLUE, BLUE_LIGHT, ORANGE = "#2a78d6", "#9ec5f4", "#eb6834"
INK, INK_2, GRID = "#0f2a3a", "#4b6673", "#e1e0d9"

plt.rcParams.update(
    {
        "font.size": 9,
        "axes.edgecolor": GRID,
        "axes.labelcolor": INK_2,
        "axes.titlesize": 10,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.titlecolor": INK,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.grid.axis": "y",
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "xtick.color": INK_2,
        "ytick.color": INK_2,
        "savefig.bbox": "tight",
        "savefig.dpi": 200,
    }
)


def _save(fig: plt.Figure, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"{name}.{ext}")
    plt.close(fig)
    print(OUT / f"{name}.pdf")


def _series(go_live: date) -> pd.DataFrame:
    def read(name: str) -> pd.DataFrame:
        path = REPO_ROOT / "data" / "silver" / name
        return pd.read_parquet(path).drop(columns=["month"], errors="ignore")

    return comparable_series(read("hoep"), read("rt_ozp_hourly"), go_live)


def daily_figure(series: pd.DataFrame, go_live: date, window: tuple[str, str]) -> None:
    d = daily_stats(series)
    d.index = pd.to_datetime(d.index)
    d = d[(d.index >= window[0]) & (d.index <= window[1])]
    fig, axes = plt.subplots(2, 1, figsize=(7.2, 4.6), sharex=True)
    panels = (
        ("mean", "Daily average price ($/MWh)"),
        ("sd", "Within-day spread: s.d. of hourly prices ($/MWh)"),
    )
    for ax, (col, title) in zip(axes, panels, strict=True):
        roll = d[col].rolling(30, center=True, min_periods=15).median()
        top = float(np.nanpercentile(d[col], 98)) * 1.15
        clipped = int((d[col] > top).sum())
        ax.scatter(d.index, d[col].clip(upper=top), s=4, color=BLUE_LIGHT, linewidths=0, zorder=2)
        ax.plot(roll.index, roll, color=BLUE, linewidth=1.6, zorder=3, label="30-day median")
        ax.axvline(pd.Timestamp(go_live), color=ORANGE, linewidth=1.5, zorder=4)
        ax.set_ylim(0, top)
        note = f" ({clipped} days above {top:.0f} drawn at the edge)" if clipped else ""
        ax.set_title(title + note)
        ax.text(
            pd.Timestamp(go_live),
            top * 0.97,
            "  Market Renewal go-live",
            color=ORANGE,
            va="top",
            fontsize=8,
        )
    axes[0].legend(frameon=False, loc="upper left", fontsize=8)
    axes[1].xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 5, 9)))
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    fig.text(
        0.0,
        -0.02,
        "HOEP before go-live, hourly-averaged real-time zonal price after (pre-registration §8)."
        " Dots: one day each.",
        fontsize=7.5,
        color=INK_2,
    )
    _save(fig, "rq1_daily")


def placebo_figure(result: dict, placebo: dict) -> None:
    stats = pd.DataFrame(placebo["placebo_statistics"])
    q = result["placebo_reference"]["placebo_quantiles_50_90_95"]
    obs, pv = result["calibrated"]["observed"], result["calibrated"]["p_values"]
    specs = [
        ("chow_f_mean", "Shift in average price (Chow F)", "{:.0f}"),
        ("chow_f_log_sd", "Shift in volatility (Chow F, log s.d.)", "{:.0f}"),
        ("ks_d", "Change in hourly distribution (KS D)", "{:.2f}"),
        ("abs_log_tail_ratio", "Change in spike tail (|log tail-index ratio|)", "{:.2f}"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 3.9))
    rng = np.random.default_rng(0)
    for ax, (key, title, fmt) in zip(axes.flat, specs, strict=True):
        vals = stats[key].to_numpy(dtype=float)
        ax.scatter(vals, rng.uniform(0.15, 0.85, len(vals)), s=14, color=BLUE, linewidths=0)
        ax.axvline(q[key][2], color=INK_2, linewidth=1, linestyle=(0, (3, 2)))
        ax.axvline(obs[key], color=ORANGE, linewidth=2)
        ax.set_ylim(0, 1.25)
        ax.set_yticks([])
        ax.grid(False)
        ax.spines["left"].set_visible(False)
        ax.set_xlim(0, max(vals.max(), obs[key]) * 1.12)
        ax.set_title(title, fontsize=9)
        p = pv[key]
        ax.text(
            obs[key],
            1.2,
            f"go-live {fmt.format(obs[key])}, p = {p:.3f}"
            if p < 0.05
            else f"go-live {fmt.format(obs[key])}, p = {p:.2f}",
            color=ORANGE,
            fontsize=7.5,
            ha="right" if obs[key] > ax.get_xlim()[1] * 0.55 else "left",
            va="top",
        )
        ax.text(q[key][2], 0.02, " 95th pct", color=INK_2, fontsize=7, va="bottom")
    fig.text(
        0.0,
        -0.03,
        "Blue: the same statistic at 48 monthly placebo dates in the old market"
        " (2020-05 to 2024-04). Calibrated p = (1 + placebos ≥ go-live) / 49 (ADR-012).",
        fontsize=7.5,
        color=INK_2,
    )
    fig.tight_layout()
    _save(fig, "rq1_placebo")


def spikes_figure(result: dict, go_live: date) -> None:
    counts = pd.Series(result["registered_rule"]["monthly_hours_above_p99"])
    months = pd.to_datetime(counts.index + "-01")
    fig, ax = plt.subplots(figsize=(7.2, 2.4))
    ax.bar(months, counts.to_numpy(), width=24, color=BLUE, zorder=2)
    ax.axvline(pd.Timestamp(go_live) - pd.Timedelta(days=15), color=ORANGE, linewidth=1.5)
    threshold = result["registered_rule"]["p99_threshold"]
    ax.set_title(f"Hours per month above the 99th percentile (${threshold:.0f}/MWh)")
    ax.text(pd.Timestamp(go_live), counts.max() * 0.95, "  go-live", color=ORANGE, fontsize=8)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 5, 9)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    _save(fig, "rq1_spikes")


def main() -> None:
    go_live = load_project_config().market.go_live
    result = json.loads((RESULTS / "rq1.json").read_text(encoding="utf-8"))
    placebo = json.loads((RESULTS / "rq1_placebo.json").read_text(encoding="utf-8"))
    window = result["registered_rule"]["window"]
    daily_figure(_series(go_live), go_live, (window[0], window[1]))
    placebo_figure(result, placebo)
    spikes_figure(result, go_live)


if __name__ == "__main__":
    main()
