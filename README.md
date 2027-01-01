# GridCast

Probabilistic day-ahead price forecasting and battery dispatch for Ontario's renewed electricity market.

GridCast forecasts the next day's 24 hourly **day-ahead Ontario Zonal Prices** with 21 calibrated quantiles. It turns those forecasts into charge/discharge schedules for a simulated 100 MW / 400 MWh battery and reports their value in $/MW-year. The project has two halves:

- **Research:** a pre-registered benchmark, from naive baselines through LEAR, LightGBM and deep nets to time-series foundation models, on the market redesigned on 1 May 2025.
- **Production:** a monitored daily pipeline that publishes a timestamped forecast before the 10:00 EPT day-ahead bid window closes.

> **Status (January 2027):** RQ1 and RQ4 complete; five frozen specialists and one zero-shot foundation model scored on the pre-registered test year (2025-11-01 to 2026-11-27); live system public since 2026-10-19. More foundation models, fine-tuning (RQ2c) and RQ3 follow. Each number below links to the file it comes from.

**Technical report (v4.0, 26 pages):** [`paper/report.pdf`](paper/report.pdf), source in [`paper/report.tex`](paper/report.tex).

## Results so far

| | Result | Source |
| --- | --- | --- |
| RQ1: did the redesign change prices? | Level: no (placebo-calibrated p = 0.47). Within-day volatility: yes, larger than at all 48 placebo dates (p = 0.020). Joint hypothesis not supported | [`docs/results/rq1.md`](docs/results/rq1.md) |
| **Forecasting, test year (392 days, 2025-11 to 2026-11)** | LightGBM + CQR: CRPS 5.75, 10% below LEAR, 15% below SARIMAX, 23% below naive d-1 (DM and GW, Holm p < 0.001); 90% coverage 0.901 with intervals 22-35% narrower; only one of the five in the 90% MCS. Median MAE not distinguishable from LEAR's (p = 0.39) | [`docs/results/rq2.md`](docs/results/rq2.md) |
| **Foundation model against specialists, same test year** | Zero-shot Chronos-2, never trained on Ontario prices: CRPS 4.74, 17.5% below LightGBM (95% CI 7.6% to 26.5%; DM Holm p = 0.0004) and 11% below it without the January cold snap. RQ2a supported; RQ2b (specialists win) not supported. Its raw 90% intervals cover 0.874 | [`docs/results/rq2_tsfm.md`](docs/results/rq2_tsfm.md) |
| Forecasting, validation (2025-07 to 2025-10) | LightGBM + CQR: CRPS 3.82, 16-26% below SARIMAX, LEAR and naive d-1 (DM, Holm p < 0.001); 90% coverage 0.898; only model in the 90% MCS | [`docs/results/validation.md`](docs/results/validation.md) |
| RQ4: does better uncertainty make a battery more money? | Simulated 100 MW / 400 MWh battery, test year: the strategy chosen on validation earns $37.8k/MW-year, 73% of perfect foresight, +$1,797/day over planning on the median and +$1,650/day over a rule of thumb (both registered tests supported). A post hoc control attributes 88% of the gain to planning 48 h ahead and 12% to the forecast distribution | [`docs/results/rq4.md`](docs/results/rq4.md) |
| Live out-of-sample (from 2026-10-19) | 52 forecasts to 2026-12-09: CRPS 3.39, 90% coverage 0.895 | [GridCast-forecasts](https://github.com/Muhammad-Memon542/GridCast-forecasts) |

## Pre-registration

The research questions, splits, metrics and decision rules were registered **before any model touched data**:

| | |
| --- | --- |
| File | [`PREREGISTRATION.md`](PREREGISTRATION.md) |
| Registered | 2026-10-15, commit `47d695503c10cd6aac072287f75e5dceff35f8d9` |
| SHA-256 of file at that commit | `36b7789496407ae40c170cbb7bdebb6c6d5ec0425707dac058fd0124d2c0adda` |
| Approved by the owner | 2026-10-15, git tag `prereg-v1.0`. Later changes appear only in its §11 (Amendments) and §12 (Deviations). |

Check it yourself:

```bash
git show 47d6955:PREREGISTRATION.md | shasum -a 256
git diff 47d6955 prereg-v1.0 -- PREREGISTRATION.md
```

## Quick start

Requires [uv](https://docs.astral.sh/uv/). uv installs Python 3.12 itself.

```bash
make setup   # create .venv from uv.lock and install git hooks
make check   # ruff, mypy --strict, pytest (network disabled, coverage gate)
make hooks   # all pre-commit hooks, including gitleaks secret scanning
make help    # every target; data/backtest/paper targets arrive in later milestones
```

Copy `.env.example` to `.env` for local settings. `.env` is git-ignored.

### Data pipeline

```bash
make data-sync   # mirror the production collector's IESO files to data/bronze
make data        # rebuild all silver tables from bronze (~1 min)
make dq          # data-quality report -> docs/results/dq_report.md
```

Backfills, run once: `gridcast gs-pull <dataset> --start 2025-05-01` (Grid Status, ADR-001), `gridcast collect --config configs/backfill_ieso.yaml --force` (IESO history), `gridcast weather` (Open-Meteo, ADR-003).

### Live data collector

Most IESO reports stay online for only 30–90 days, so a collector on the production server (ADR-002) snapshots them every hour and keeps every published version:

```bash
make server-status   # collector timer and latest runs
make server-gaps     # gap report (G1 needs 7 gap-free days)
make collect         # one pass from this machine (fallback: make collector-install)
```

## Repository map

| Path | What |
| --- | --- |
| [`GRIDCAST_PROJECT_PLAN.md`](GRIDCAST_PROJECT_PLAN.md) | Project plan and execution brief |
| [`STATUS.md`](STATUS.md) | Progress log, updated every session |
| [`docs/decisions.md`](docs/decisions.md) | ADRs and the `[VERIFY]` log |
| [`docs/data_sources.md`](docs/data_sources.md) | Dataset register and collection etiquette |
| `configs/project.yaml` | Pre-registered constants: issue time, quantiles, splits, battery |
| `src/gridcast/` | Library code (ingest → parse → features → models → backtest → dispatch → serve) |
| `tests/` | Unit, leakage and golden-file tests (no network) |

## Licences and data terms

- **TimesFM-3** weights are under a non-commercial licence. They are used for the research benchmark only, never in production serving.
- **Open-Meteo** is free for non-commercial use.
- Price history before live collection is **data provided by [Grid Status](https://www.gridstatus.io/)** (ADR-001). Their terms forbid republishing it, so it is excluded from any published dataset.
- The licence for this repository's code is still to be chosen `[OWNER]`.
