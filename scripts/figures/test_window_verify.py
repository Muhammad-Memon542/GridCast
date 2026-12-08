"""Independent re-score of the GridCast test-window forecasts.

Reads only the cached forecasts and the silver DA OZP table; does not import the
gridcast package. Writes verify.json with everything the report and figures need.
"""

import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

BASE = sys.argv[1] if len(sys.argv) > 1 else "."
MODELS = {
    "lgbm": "LightGBM + CQR",
    "lear": "LEAR",
    "sarimax": "SARIMAX",
    "naive_d1": "Previous day",
    "naive_d7": "Previous week",
}

prices = pd.read_parquet(f"{BASE}/data/silver/da_ozp")
prices = (
    prices.sort_values("version")
    .groupby("ts_utc", as_index=False)
    .last()[["ts_utc", "delivery_date", "hour_ending", "zonal_price"]]
)

fc = {}
for key in MODELS:
    (d,) = glob.glob(f"{BASE}/data/gold/forecasts/test/{key}_*")
    f = pd.concat(pd.read_parquet(p) for p in sorted(glob.glob(f"{d}/*.parquet")))
    w = f.pivot_table(
        index=["target_ts_utc", "issued_at_utc"], columns="quantile", values="value"
    ).reset_index()
    fc[key] = w
    lead = (w.target_ts_utc - w.issued_at_utc).dt.total_seconds() / 3600
    print(
        key,
        len(w),
        "rows; lead hours",
        lead.min(),
        "-",
        lead.max(),
        "; git",
        f.git_sha.unique(),
        "; created",
        f.created_at_utc.min().date(),
        "-",
        f.created_at_utc.max().date(),
    )

taus = np.array(sorted(fc["lgbm"].columns[2:]))
start, end = pd.Timestamp("2025-11-01"), pd.Timestamp("2026-11-27")


def score(w):
    m = w.merge(prices, left_on="target_ts_utc", right_on="ts_utc", how="inner")
    m["day"] = pd.to_datetime(m.delivery_date)
    m = m[(m.day >= start) & (m.day <= end)].copy()
    y = m.zonal_price.to_numpy()[:, None]
    q = m[list(taus)].to_numpy()
    diff = y - q
    pin = np.maximum(taus * diff, (taus - 1) * diff)
    m["crps"] = pin.mean(1)
    m["ae"] = np.abs(y[:, 0] - m[0.5])
    m["in80"] = (m.zonal_price >= m[0.1]) & (m.zonal_price <= m[0.9])
    m["in90"] = (m.zonal_price >= m[0.05]) & (m.zonal_price <= m[0.95])
    m["w90"] = m[0.95] - m[0.05]
    m["below_med"] = m.zonal_price <= m[0.5]
    m["pit_bin"] = (y >= q).sum(1)  # 0..21
    return m


S = {k: score(w) for k, w in fc.items()}
days = sorted(set.intersection(*[set(s.day) for s in S.values()]))
print("common days", len(days), days[0].date(), days[-1].date())
daily = {k: s.groupby("day")[["crps", "ae"]].mean().loc[days] for k, s in S.items()}


def dm(a, b, lag=6):
    d = a - b
    n = len(d)
    dc = d - d.mean()
    gamma = [np.dot(dc[k:], dc[: n - k]) / n for k in range(lag + 1)]
    var = gamma[0] + 2 * sum((1 - k / (lag + 1)) * gamma[k] for k in range(1, lag + 1))
    t = d.mean() / np.sqrt(var / n)
    return float(t), float(2 * (1 - stats.norm.cdf(abs(t))))


rng = np.random.default_rng(0)


def block_boot_ratio(a, b, block=7, reps=4000):
    n = len(a)
    starts = rng.integers(0, n - block + 1, size=(reps, n // block + 1))
    idx = (starts[:, :, None] + np.arange(block)).reshape(reps, -1)[:, :n]
    return np.percentile(1 - a[idx].mean(1) / b[idx].mean(1), [2.5, 97.5])


out = {
    "window": {"start": str(days[0].date()), "end": str(days[-1].date()), "days": len(days)},
    "models": {},
}
L = daily["lgbm"]
for k, s in S.items():
    s = s[s.day.isin(days)]
    r = {
        "label": MODELS[k],
        "hours": len(s),
        "crps": s.crps.mean(),
        "mae": s.ae.mean(),
        "rmse": float(np.sqrt((s.ae**2).mean())),
        "cov80": s.in80.mean(),
        "cov90": s.in90.mean(),
        "width90": s.w90.mean(),
        "below_median": s.below_med.mean(),
    }
    if k != "lgbm":
        r["dm_crps"] = dm(L.crps.to_numpy(), daily[k].crps.to_numpy())
        r["dm_mae"] = dm(L.ae.to_numpy(), daily[k].ae.to_numpy())
        r["skill_crps"] = 1 - L.crps.mean() / daily[k].crps.mean()
        r["skill_crps_ci"] = block_boot_ratio(L.crps.to_numpy(), daily[k].crps.to_numpy()).tolist()
    out["models"][k] = {
        a: (float(v) if isinstance(v, (np.floating, float)) else v) for a, v in r.items()
    }

# Holm across the four LightGBM comparisons (CRPS)
ps = sorted((out["models"][k]["dm_crps"][1], k) for k in MODELS if k != "lgbm")
running = 0
for i, (p, k) in enumerate(ps):
    running = max(running, min(1, (len(ps) - i) * p))
    out["models"][k]["holm_crps"] = running

# diagnostics for figures
lg = S["lgbm"][S["lgbm"].day.isin(days)]
out["monthly"] = {
    k: s[s.day.isin(days)].groupby(s.day.dt.strftime("%Y-%m")).crps.mean().round(4).to_dict()
    for k, s in S.items()
}
out["monthly_cov90"] = lg.groupby(lg.day.dt.strftime("%Y-%m")).in90.mean().round(4).to_dict()
out["by_hour"] = {
    k: s[s.day.isin(days)].groupby("hour_ending").crps.mean().round(4).tolist()
    for k, s in S.items()
}
out["reliability"] = {str(t): float((lg.zonal_price <= lg[t]).mean()) for t in taus}
out["pit_hist"] = np.bincount(lg.pit_bin, minlength=len(taus) + 1).tolist()
spike = lg.zonal_price > lg.zonal_price.quantile(0.95)
out["spikes"] = {
    "threshold": float(lg.zonal_price.quantile(0.95)),
    "above_q95_share": float((lg.zonal_price > lg[0.95]).mean()),
    "cov90_in_spikes": float(lg[spike].in90.mean()),
    "crps_spike_hours": float(lg[spike].crps.mean()),
    "crps_share_from_spikes": float(lg[spike].crps.sum() / lg.crps.sum()),
}
out["price_stats"] = {
    "mean": float(lg.zonal_price.mean()),
    "sd": float(lg.zonal_price.std()),
    "max": float(lg.zonal_price.max()),
    "min": float(lg.zonal_price.min()),
}
# win rate: share of days LightGBM has the lowest daily CRPS
D = pd.DataFrame({k: daily[k].crps for k in MODELS})
out["daily_win_share"] = D.idxmin(axis=1).value_counts(normalize=True).round(4).to_dict()
out["worst_days_lgbm"] = (
    L.crps.sort_values(ascending=False).head(5).round(2).rename(lambda d: str(d.date())).to_dict()
)
Path("verify.json").write_text(json.dumps(out, indent=1, default=float))
for k, r in out["models"].items():
    print(k, {a: r[a] for a in ("crps", "mae", "rmse", "cov80", "cov90", "width90")})
    if k != "lgbm":
        print(
            "   skill",
            r["skill_crps"],
            r["skill_crps_ci"],
            "DM",
            r["dm_crps"],
            "Holm",
            r["holm_crps"],
        )
print("spikes", out["spikes"])
print("below median", out["models"]["lgbm"]["below_median"])
print("wins", out["daily_win_share"])
print("monthly lgbm", out["monthly"]["lgbm"])
print("monthly cov90", out["monthly_cov90"])
print("worst", out["worst_days_lgbm"])


# ---- registered extras: GW (one step, instruments 1, d_{t-1}) and per-hour DM (no HAC) ----
def gw(a, b):
    d = a - b
    zz = np.column_stack([np.ones(len(d) - 1), d[:-1]]) * d[1:, None]
    zb = zz.mean(0)
    om = zz.T @ zz / len(zz)
    s = float(len(zz) * zb @ np.linalg.solve(om, zb))
    return s, float(1 - stats.chi2.cdf(s, 2))


def dm0(a, b):
    d = a - b
    t = d.mean() / np.sqrt(np.var(d) / len(d))
    return float(t), float(2 * (1 - stats.norm.cdf(abs(t))))


gwres, per_hour = {}, {}
for k in MODELS:
    if k == "lgbm":
        continue
    gwres[k] = {
        "crps": gw(L.crps.to_numpy(), daily[k].crps.to_numpy()),
        "mae": gw(L.ae.to_numpy(), daily[k].ae.to_numpy()),
    }
    a = S["lgbm"][S["lgbm"].day.isin(days)].pivot(index="day", columns="hour_ending", values="crps")
    b = S[k][S[k].day.isin(days)].pivot(index="day", columns="hour_ending", values="crps")
    res = [dm0(a[h].to_numpy(), b[h].to_numpy()) for h in range(1, 25)]
    per_hour[k] = {
        "better_p05": sum(t < 0 and p < 0.05 for t, p in res),
        "worse_p05": sum(t > 0 and p < 0.05 for t, p in res),
        "t": [round(t, 2) for t, _ in res],
    }
for loss in ("crps", "mae"):
    ks = list(gwres)
    adj = np.minimum(
        1,
        np.maximum.accumulate(
            np.sort([gwres[k][loss][1] for k in ks]) * (len(ks) - np.arange(len(ks)))
        ),
    )
    order = np.argsort([gwres[k][loss][1] for k in ks])
    for r, i in enumerate(order):
        gwres[ks[i]][loss + "_holm"] = float(adj[r])
out["gw"] = gwres
out["per_hour_dm"] = per_hour
# HAC Holm (robustness)
ks = [k for k in MODELS if k != "lgbm"]
ps = np.array([out["models"][k]["dm_crps"][1] for k in ks])
o = np.argsort(ps)
adj = np.minimum(1, np.maximum.accumulate(ps[o] * (len(ps) - np.arange(len(ps)))))
for r, i in enumerate(o):
    out["models"][ks[i]]["holm_crps_hac"] = float(adj[r])
# validation-threshold spikes, test reliability table
Path("verify.json").write_text(json.dumps(out, indent=1, default=float))
for k in gwres:
    print(
        k,
        "GW crps",
        np.round(gwres[k]["crps"], 4),
        "holm",
        round(gwres[k]["crps_holm"], 5),
        "| GW mae",
        np.round(gwres[k]["mae"], 4),
        "holm",
        round(gwres[k]["mae_holm"], 4),
        "| per-hour DM better/worse",
        per_hour[k]["better_p05"],
        per_hour[k]["worse_p05"],
    )
print("reliability", {k: round(v, 3) for k, v in out["reliability"].items()})
