# Macro Regime & AI Economic Monitor

Automated monitoring of the interaction between US sovereign debt, monetary conditions, AI investment and monetization, corporate credit, inflation/energy and realized productivity. The main output is a weekly intelligence report (Markdown + self-contained HTML), plus a short daily note **only** when something meaningful moves.

It's a research and monitoring tool, not a trading system. All numbers come from deterministic, configurable calculations. An optional LLM writes interpretation only, and its text is discarded if it introduces any figure that isn't in the computed data.

## Quick start

```bash
pip install -e ".[dev]"          # add ,llm for the optional Anthropic narrator
pytest -q

# Illustrative run with deterministic synthetic data (no keys, no network)
macromon ingest --demo --as-of 2026-11-27
macromon weekly --demo --as-of 2026-11-20 --no-ingest   # a "prior" report to diff against
macromon weekly --demo --as-of 2026-11-27 --no-ingest
open reports/demo/weekly/2026-11-27.html

# Live
export FRED_API_KEY=...          # free: https://fred.stlouisfed.org/docs/api/api_key.html
macromon weekly                  # ingest + compute + report for the last business day
macromon daily                   # alerts / notable moves; writes a note only if something fired
macromon score-history --start 2023-01-01   # month-end factor scores for backtesting
```

## What's where

| Path | Purpose |
|---|---|
| `docs/01_architecture.md` | Architecture, data flow, repository structure, storage schema |
| `docs/02_data_sources.md` | Data source inventory: availability, cost, frequency, licensing, limitations |
| `docs/03_indicators.md` | Indicator registry and calculation/scoring methodology (generated from config) |
| `docs/04_implementation_plan.md` | Phases, decisions taken, open questions |
| `docs/05_sample_weekly_report.md` / `.html` | Sample weekly report — **illustrative data** |
| `config/*.yaml` | Universe, series, indicators, score bands, alert rules, scenarios |
| `.github/workflows/monitor.yml` | Weekly report Fridays 23:00 UTC (daily alert checks optional); reports committed to `reports/live/` |

## Week-over-week and year-over-year view

Every weekly report compares now with one week and one year earlier: each indicator's value then and the change (bp for rates and spreads, pp for growth/inflation rates, % for prices), with a z-score against that indicator's usual change over the same horizon, so routine noise is separated from unusual moves. Factor scores and scenario evidence are re-evaluated on the past dates with today's rules. The executive summary has a week-over-week and a year-over-year commentary. With `ANTHROPIC_API_KEY` set it is written by Claude from these computed changes only; any draft containing a figure not in the data is rejected and the deterministic summary is shown instead, marked as such. Configure the indicator list under `change_view` in `settings.yaml`.

## Changing things

- **Add a basket member:** `config/universe.yaml`, with a `start` date. To remove one, set `end` rather than deleting it, so history stays point-in-time.
- **Add an indicator:** add the FRED series to `series.yaml`, add an entry to `indicators.yaml`, then reference it from a factor, alert or scenario rule. Config is validated strictly, so unknown keys or references fail at load.
- **Tune thresholds:** `settings.yaml` (bands, alerts, cooldown) and `scenarios.yaml`. Rules use a small safe expression syntax: `hy_oas_chg5d > 50 and spy_ret_1w < -3`.

## Integrity rules enforced in code

- Observation date, FRED vintage date and ingestion timestamp are stored for every value. Re-reading as of an earlier ingest time reproduces past reports.
- Missing or stale inputs are flagged and never filled with estimates. A factor without data shows "Insufficient data".
- Synthetic data is flagged on every row, kept in a separate store and bannered in every report built from it.
- Equity returns use split- and dividend-adjusted prices. Basket membership is point-in-time.
- Re-running a report on the same stored data gives the same numbers (this is tested).

**Licensing:** some FRED series (ICE BofA, S&P) may not be redistributed. The raw data store is therefore kept in the GitHub Actions cache and never committed; only the rendered reports are committed to `reports/live/`.

## GitHub Actions setup

Repository secrets: `FRED_API_KEY` (required). Optional: `ANTHROPIC_API_KEY` (LLM narrative; also set `narrative: {provider: anthropic}` in `settings.yaml`), and `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `REPORT_EMAIL_TO` for email delivery.
