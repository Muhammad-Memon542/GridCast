"""Test-window figures for the report (paper/figures/test_*.pdf).

Usage: python scripts/figures/test_window.py <verify.json> <data root>

verify.json comes from scripts/figures/test_window_verify.py, an independent re-score of
the cached test forecasts in data/gold/forecasts/test/ against silver DA OZP.
"""

import glob
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
import pandas as pd

plt.rcParams.update(
    {"font.size": 8, "font.family": "serif", "axes.spines.top": False, "axes.spines.right": False}
)
BLUE, RED, GREY = "#2a78d6", "#d1495b", "#555555"
COLORS = {
    "lgbm": BLUE,
    "lear": "#e09f3e",
    "sarimax": "#7a5195",
    "naive_d1": GREY,
    "naive_d7": "#b0b0b0",
}
OUT = Path("paper/figures")

v = json.loads(Path(sys.argv[1]).read_text())
root = Path(sys.argv[2])
labels = {k: m["label"] for k, m in v["models"].items()}

# 1. Monthly CRPS by model (log scale) + 90% coverage of LightGBM
fig, (a, b) = plt.subplots(
    2, 1, figsize=(6.3, 3.9), sharex=True, gridspec_kw={"height_ratios": [2.3, 1]}
)
months = list(v["monthly"]["lgbm"])
x = np.arange(len(months))
for k in ["naive_d7", "naive_d1", "sarimax", "lear", "lgbm"]:
    a.plot(
        x,
        [v["monthly"][k][m] for m in months],
        marker="o",
        ms=3,
        lw=1.6 if k == "lgbm" else 1,
        color=COLORS[k],
        label=labels[k],
        zorder=3 if k == "lgbm" else 2,
    )
a.set_yscale("log")
a.set_yticks([2, 5, 10, 20, 40])
a.set_yticklabels(["2", "5", "10", "20", "40"])
a.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
a.set_ylabel("Mean CRPS ($/MWh)")
a.legend(frameon=False, ncol=5, loc="upper center", bbox_to_anchor=(0.5, 1.16), fontsize=7)
cov = [v["monthly_cov90"][m] for m in months]
b.bar(x, cov, color=BLUE, width=0.6)
b.axhline(0.9, color=GREY, ls=":", lw=1)
b.set_ylim(0.7, 1.0)
b.set_ylabel("90% coverage")
b.set_xticks(x)
b.set_xticklabels(
    [
        pd.Timestamp(m + "-01").strftime("%b\n%y")
        if i in (0, len(months) - 1) or m.endswith("-01")
        else pd.Timestamp(m + "-01").strftime("%b")
        for i, m in enumerate(months)
    ]
)
fig.tight_layout()
fig.savefig(OUT / "test_monthly.pdf")

# 2. Reliability + PIT (LightGBM)
taus = np.array([float(t) for t in v["reliability"]])
obs = np.array(list(v["reliability"].values()))
fig, (a, b) = plt.subplots(1, 2, figsize=(6.3, 2.5))
a.plot([0, 1], [0, 1], color=GREY, lw=0.8, ls=":")
a.plot(taus, obs, marker="o", ms=3, color=BLUE)
a.set_xlabel("Nominal quantile level")
a.set_ylabel("Share of prices at or below")
a.set_title("(a) Reliability", loc="left", fontsize=8)
edges = np.concatenate([[0], taus, [1]])
hist = np.array(v["pit_hist"]) / sum(v["pit_hist"]) / np.diff(edges)
b.bar(edges[:-1], hist, width=np.diff(edges), align="edge", color=BLUE, edgecolor="white", lw=0.4)
b.axhline(1, color=GREY, ls=":", lw=1)
b.set_xlabel("PIT")
b.set_ylabel("Density")
b.set_title("(b) PIT histogram", loc="left", fontsize=8)
fig.tight_layout()
fig.savefig(OUT / "test_reliability.pdf")


# 3. Cumulative daily CRPS difference, benchmark minus LightGBM
def daily_crps(key: str) -> pd.Series:
    (d,) = glob.glob(str(root / f"data/gold/forecasts/test/{key}_*"))
    f = pd.concat(pd.read_parquet(p) for p in sorted(glob.glob(f"{d}/*.parquet")))
    w = f.pivot_table(index="target_ts_utc", columns="quantile", values="value")
    p = pd.read_parquet(root / "data/silver/da_ozp").sort_values("version").groupby("ts_utc").last()
    m = w.join(p[["zonal_price", "delivery_date"]], how="inner")
    t = np.array(w.columns, dtype=float)
    diff = m.zonal_price.to_numpy()[:, None] - m[w.columns].to_numpy()
    m["crps"] = np.maximum(t * diff, (t - 1) * diff).mean(1)
    s = m.groupby("delivery_date").crps.mean()
    s.index = pd.to_datetime(s.index)
    return s.loc[v["window"]["start"] : v["window"]["end"]]


base = daily_crps("lgbm")
fig, ax = plt.subplots(figsize=(6.3, 2.4))
for k in ["lear", "sarimax", "naive_d1"]:
    d = (daily_crps(k) - base).cumsum()
    ax.plot(d.index, d.values, color=COLORS[k], lw=1.2, label=f"{labels[k]} $-$ LightGBM")
ax.axhline(0, color=GREY, lw=0.8)
ax.axvspan(pd.Timestamp("2026-01-25"), pd.Timestamp("2026-01-29"), color=RED, alpha=0.12, lw=0)
ax.text(pd.Timestamp("2026-02-03"), -60, "cold snap, 25-29 Jan", fontsize=7, color=RED, va="center")
ax.set_ylabel("Cumulative CRPS gap ($/MWh)")
ax.legend(frameon=False, fontsize=7, loc="upper left")
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[11, 1, 3, 5, 7, 9]))
fig.tight_layout()
fig.savefig(OUT / "test_cumulative.pdf")
print("wrote", sorted(p.name for p in OUT.glob("test_*.pdf")))
