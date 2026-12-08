"""Figure for the technical report: live daily CRPS and cumulative interval coverage.

Usage:
    python scripts/figures/live_scorecard.py SCORECARD_JSON OUT_PDF

SCORECARD_JSON is scorecard.json from the GridCast-forecasts repository.
"""

import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

VALIDATION_CRPS = 3.819  # docs/results/validation.md, lgbm+cqr


def main(src: str, out: str) -> None:
    with open(src) as f:
        card = json.load(f)
    df = pd.DataFrame(card["daily"])
    df["target_day"] = pd.to_datetime(df["target_day"])
    df = df.sort_values("target_day")
    cum90 = df["coverage_90"].expanding().mean()
    cum80 = df["coverage_80"].expanding().mean()

    plt.rcParams.update({"font.size": 8, "font.family": "serif"})
    fig, (a1, a2) = plt.subplots(
        2, 1, figsize=(6.2, 3.6), sharex=True, gridspec_kw={"height_ratios": [1.2, 1]}
    )
    a1.bar(df["target_day"], df["crps"], width=0.8, color="#2a78d6")
    a1.axhline(VALIDATION_CRPS, color="#555", ls="--", lw=0.8)
    a1.text(
        df["target_day"].iloc[-1],
        8.4,
        f"dashed: validation CRPS {VALIDATION_CRPS:.2f}",
        color="#555",
        fontsize=7,
        ha="right",
    )
    a1.set_ylabel("Daily CRPS\n($/MWh)")
    a1.spines[["top", "right"]].set_visible(False)
    a2.plot(df["target_day"], cum90, color="#d1495b", lw=1.4, label="90% interval")
    a2.plot(df["target_day"], cum80, color="#2a9d8f", lw=1.4, label="80% interval")
    a2.axhline(0.9, color="#d1495b", ls=":", lw=0.8)
    a2.axhline(0.8, color="#2a9d8f", ls=":", lw=0.8)
    a2.set_ylim(0.6, 1.0)
    a2.set_ylabel("Cumulative\ncoverage")
    a2.legend(frameon=False, loc="lower right", ncol=2)
    a2.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
