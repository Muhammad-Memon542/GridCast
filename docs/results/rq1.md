# RQ1 — Did Market Renewal change how Ontario prices behave?

Generated 2026-11-26 from `docs/results/rq1.json` (`gridcast rq1 --after-g1`, after the owner approved G1). Pre-registration §1, §7 and the 2026-10-17 amendment (§11, ADR-012).

**Data.** The comparable series (pre-registration §8): HOEP before go-live and real-time OZP averaged to hourly after. Windows of 12 months on each side of 2025-05-01: 2024-05-01 → 2025-04-30 (8,760 hours) and 2025-05-01 → 2026-04-30 (8,746 hours).

## Headline (placebo-calibrated, pre-registered amendment)

The go-live statistics are compared with the same statistics at 48 monthly dates in the old market, where nothing changed. Calibrated p = (1 + placebos at least as large) / 49. **A break is supported if p < 0.05 for both the level and the volatility statistic.**

| Statistic | Go-live | Placebo 95th pct | Calibrated p | Unusual? |
| --- | --- | --- | --- | --- |
| Chow F, daily mean (level) | 75.9 | 322.2 | 0.469 | no |
| Chow F, daily log s.d. (volatility) | 226.9 | 162.7 | **0.020** | **yes: larger than all 48 placebos** |
| KS distance, hourly prices | 0.205 | 0.521 | 0.673 | no |
| \|log tail-index ratio\| | 0.254 | 0.493 | 0.469 | no |

**Verdict: not supported.** The redesign did not shift the price *level* by more than ordinary year-to-year swings do. It did coincide with a shift in *volatility* larger than at any of the 48 placebo dates.

## Registered rule (reported unchanged)

| Criterion | Result | Detail |
| --- | --- | --- |
| Chow test, daily mean, p < 0.05 | yes | F = 75.9, p < 1e-15; HAC shift test p = 1.2e-4 |
| Chow test, daily log s.d., p < 0.05 | yes | F = 226.9, p < 1e-15; HAC shift test p = 6.9e-26 |
| Detected break within ±30 days | **no** | PELT breaks at 2025-01-16, 02-25, **06-15**, 11-17, 12-17, 2026-01-16, 02-15; the nearest is 45 days after go-live |
| KS rejects equal hourly distributions | yes | D = 0.205, p < 1e-15 |
| Hill tail-index CIs disjoint | yes | α 2.02 [1.85, 2.19] before, 2.60 [2.41, 2.85] after (a thinner upper tail relative to the bulk) |

**Registered rule: not supported** (one criterion fails). The placebo check showed the rule fires at 1 in 5 dates where nothing changed, so its other rejections carry little weight on their own.

## What changed, descriptively

| Daily statistic (comparable series) | Before (median) | After (median) |
| --- | --- | --- |
| Mean price ($/MWh) | 33.8 | 52.6 |
| Within-day s.d. of hourly prices ($/MWh) | 11.8 | 34.9 |

Average prices rose (mean 40.5 → 68.1 $/MWh), but by an amount the old market also produced in some years (for example 2021: 14.9 → 32.8). The within-day spread roughly tripled, which no placebo year matched. Hours above the period's 99th percentile ($341/MWh) cluster in winter 2026 (55 in January, 42 in February), not at go-live.

## Caveats

- **Change of quantity.** HOEP and the zonal price are different prices (§8). Some of the volatility shift may come from the measurement itself (a load-weighted zonal average of nodal prices replacing the uniform price) rather than from market behaviour. The placebos cannot separate the two, because they never cross that change.
- **Dependent placebos.** Placebo windows overlap, so the reference distribution is descriptive and p = 0.020 is the smallest value attainable with 48 placebos.
- 14 of the 8,760 post-go-live hours (0.16%) are missing or incomplete in the real-time series (the first three hours of go-live day, which start before the 5-minute data, plus isolated hours) and are left out; they cannot move daily statistics materially.

## Conclusion for RQ1

The pre-registered hypothesis, a structural break at go-live in level **and** volatility, is **not supported**. The data support a narrower finding: **since the redesign, prices have been far more volatile within the day than any comparable change in the old market**, while the higher average price is within normal year-to-year variation. This difference is what makes probabilistic forecasting (RQ2) and battery value (RQ4) more relevant in the new market.
