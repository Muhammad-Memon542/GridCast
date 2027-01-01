# Status — 2027-01-01

Milestone: **G2 approved 2027-01-01; M5 (battery, RQ4) scored on the test year; M4 (foundation models) under way** | Overall: **Green** for quality, **Amber** for schedule

**Live system (ADR-013)**
- https://gridcast.muhammadmemon.ca, plus the append-only log in `Muhammad-Memon542/GridCast-forecasts`
- 75 consecutive daily forecasts (2026-10-19 → 2027-01-01), all published before the 10:00 EPT bid deadline and scored the same afternoon
- Live: CRPS 2.95, 90% coverage 0.913 (validation: 3.82 / 0.898)
- Server (Azure VM): collector 77 gap-free days. It runs code from November (`7d82d9f`); the later scorecard upgrade is optional

**Done on 2027-01-01**
- Operator comparison reworded everywhere (ADR-014): pre-dispatch prices are advisory and come after the day-ahead price is public. The headline is now the 10–23% gain over standard benchmarks
- G2 approved (`docs/gates/G2.md`)
- [M5] Battery study: registration details fixed before any revenue was computed, strategy chosen on validation, test year run once (`docs/results/rq4.md`)
- [M4-T1/T2] Zero-shot Chronos-2: search and test rules fixed in ADR-015, frozen on validation, scored on the test year (`docs/results/rq2_tsfm.md`): **CRPS 4.74 against LightGBM's 5.75**, so RQ2a is supported and RQ2b is not. Leak check and independent re-score pass
- Technical report v4.0 (26 pages), site and README updated with RQ4 and the foundation model
- Backtest fix: a resumed run keeps the weekly refit calendar. Published results were not affected

**Running**
- [M3-T7] Neural validation search, on AC power only, saving after every forecast day: N-HiTS ×3 (best CRPS 5.55) and PatchTST (4.87) done; TFT next, then two more seeds of the best of each

**Next**
- M4: TiRex, TimesFM 2.5 and Moirai 2.0 zero-shot; fine-tuned Chronos-2 (RQ2c); learning curves (RQ3)
- Neural tier: freeze from the validation search, then its test run
- Still open from the plan: the M2-T1 EDA notebook and the epftoolbox DNN

**Needs the owner**
- Whether the live model should change after the foundation-model results (ADR-015, rule 5). Suggested: run Chronos-2 and the blend beside LightGBM first. The server has 1 GB of RAM and the weights are 478 MB, so where to run them needs checking

**Risks**
- Memory on the 8 GB Mac: run one heavy job at a time
- One test winter: the January 2026 cold snap dominates every model's error
