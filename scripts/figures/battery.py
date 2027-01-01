"""Battery figures for the report (paper/figures/battery_*.pdf), from docs/results/rq4.json."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

plt.rcParams.update(
    {"font.size": 8, "font.family": "serif", "axes.spines.top": False, "axes.spines.right": False}
)
r = json.loads(Path("docs/results/rq4.json").read_text())
days = pd.to_datetime(r["daily"]["days"])
LINES = [
    ("perfect_foresight", "Perfect foresight", "#b0b0b0", 1.0, "--"),
    ("rolling_48h", "48-hour rolling horizon", "#2a78d6", 1.8, "-"),
    ("rule_of_thumb", "Rule of thumb", "#e09f3e", 1.0, "-"),
    ("median", "24-hour plan on the median", "#555555", 1.0, "-"),
    ("cvar_0.25", r"Risk-averse, $\lambda = 0.25$", "#7a5195", 1.0, "-"),
]
fig, ax = plt.subplots(figsize=(6.3, 2.9))
ends = []
for key, label, color, width, style in LINES:
    y = np.cumsum(r["daily"][key]) / 1e6
    ax.plot(days, y, color=color, lw=width, ls=style, label=label)
    ends.append((y[-1], key))
ax.axvspan(
    pd.Timestamp("2026-01-25"), pd.Timestamp("2026-01-30"), color="#d1495b", alpha=0.12, lw=0
)
ax.annotate("cold snap", (pd.Timestamp("2026-01-31"), ax.get_ylim()[1] * 0.93), color="#d1495b")
ax.set_ylabel("Cumulative net revenue ($ million)")
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
ax.grid(axis="y", lw=0.3, color="#dddddd")
ax.set_ylim(0, None)
ax.legend(frameon=False, loc="lower right", ncols=2)
fig.tight_layout()
fig.savefig("paper/figures/battery_cumulative.pdf")
print({k: round(float(v), 2) for v, k in ends})
