# Status — 2026-12-08

Milestone: **G1 approved 2026-11-26; specialist test year scored (RQ2, tiers 0-2)**; live system public since 2026-10-18 | Overall: **Green** for quality, **Amber** for schedule (G4 mid-December no longer realistic; M4/M5 on hold at the owner's request)

**Live system (ADR-013)**
- https://gridcast.muhammadmemon.ca, plus the append-only log in `Muhammad-Memon542/GridCast-forecasts`
- 40 consecutive daily forecasts (2026-10-19 → 2026-11-27): all published before 10:00 EPT on D−1 and scored at 14:20 the same day
- Live: CRPS 3.54, MAE $10.39/MWh, 90% coverage 0.89, 80% coverage 0.78 (validation: 3.82 / 10.64 / 0.898 / ~0.80). Worst day 2026-11-03 (CRPS 8.3), best 2026-11-22 (1.5)
- DST change 2026-11-01 handled in production (V-02 confirmed live)
- Server (Azure VM): up 41 days, disk 10%, collector 41 gap-free days

**Done since 2026-11-26**
- G1 approved; RQ1 verdict after G1 (`docs/results/rq1.md`)
- Test-window backtests of the five frozen models, 2025-11-01 → 2026-11-27 (392 days), run 2026-11-26 to 2026-11-30: `docs/results/rq2.md`. LightGBM + CQR CRPS 5.75 (LEAR 6.40, SARIMAX 6.78, naive d−1 7.44); only model in the 90% MCS; O3 supported for DA and RT OZP
- Independent re-score (`scripts/figures/test_window_verify.py`) reproduces every point estimate; adds GW, per-hour DM, Newey–West robustness and bootstrap skill intervals
- Technical report v3 with the test year; project site updated

**Done 2026-10-17 to 2026-11-26**
- Project site, forecast log and daily scorecard (ADR-013); afternoon scorecard timer at 14:20 Toronto
- [M1-T5] Grid Status pre-dispatch vintages, 2025-05-01 → (370,368 rows, 74% of the November quota); identical to IESO files on all 48,840 overlapping vintages; available 6 min after publish (V-17)
- Silver rebuilt with the server's data to 2026-11-26; `docs/results/dq_report.md` regenerated
- `docs/gates/G1.md` final

**Running**
- [M3-T7] Neural validation search, resumed 2026-11-26 on AC power: done N-HiTS ×3 (best CRPS 5.55), PatchTST (4.87); next TFT, then seeds 1–2 for the best of each. Grid and selection rule fixed on 2026-10-17

**Next**
- Neural tier: freeze from the validation search, then its test run
- Extend the test window as new days arrive (the split is open-ended; rerun `gridcast test-window` with the same frozen configs)

**Blocked / needs owner**
- M4 (foundation models: RQ2 TSFM side, RQ3) and M5 (battery: RQ4): on hold until the owner says go

**Risks**
- R6 (Grid Status quota): no further pulls planned
- Schedule: G2 can follow quickly after G1; G3/G4 depend on when M4/M5 start
