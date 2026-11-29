# 1. Architecture and repository structure

## Design principles

1. **The numbers never come from the LLM.** Ingestion, transforms, scores, alerts and scenario evidence are deterministic Python driven by YAML config. The LLM (optional) receives the computed payload and writes interpretation only; any number in its output that is not in the payload causes the text to be discarded in favour of the deterministic template (`narrative/base.py::unsupported_numbers`).
2. **Configuration over code.** Universe, series, indicator registry, score bands, alert rules and scenario evidence rules are YAML validated by Pydantic with `extra="forbid"`, so typos fail loudly rather than silently changing a threshold.
3. **Append-only, reproducible storage.** Every ingest appends only new or revised rows, stamped with `ingested_at` (and FRED's `realtime_start`). Reading "latest as of ingest time T" reproduces any past report exactly.
4. **Honest gaps.** Missing data yields `None`, never an estimate: a factor with no inputs shows "Insufficient data", alert rules that can't be evaluated are listed, and scenario rules report how many were evaluable.
5. **No single composite.** Six factor scores are shown side by side; critical components (HY level/change, 30Y move, yield–dollar–gold regime) raise warnings that are displayed even when the factor average looks benign.

## Data flow

```
 FRED API ─┐                         ┌─> indicators (series + provenance) ─┬─> factor scores (bands)
 Yahoo/    ├─> ingest ─> Parquet ────┤                                     ├─> alerts (cooldown, severity)
 other     │   (append  (DuckDB      └─> baskets (EW, point-in-time)       ├─> scenario evidence
 providers ┘    changes)  views)                                           └─> report payload (JSON)
                                                                                  │
                                       narrator (template | LLM + number guard) ──┤
                                                                                  v
                                                     Markdown + HTML (+ email) ─> reports/<mode>/
```

## Components (spec §8 mapping)

| # | Component | Module | Notes |
|---|---|---|---|
| 1 | Data ingestion | `ingest/fred.py`, `ingest/equities.py`, `ingest/synthetic.py` | Provider protocol for prices; per-series failures are recorded, never fatal |
| 2 | Normalization | ingest modules + `config/series.yaml` `scale` | OAS → bp; dates → `date`; adjusted closes for returns |
| 3 | Historical storage | `storage.py` | Parquet batches per table, DuckDB window query for latest-as-of |
| 4 | Indicator calculations | `indicators/engine.py` | Registry-driven transforms + named derived functions |
| 5 | Signal generation | `signals/scoring.py`, `signals/alerts.py`, `signals/expr.py` | Safe AST expression evaluator for config rules |
| 6 | Scenario evaluation | `scenarios/engine.py` | Supporting / contradicting / unevaluable evidence, diff vs prior report |
| 7 | News & documents | *Phase 2–3* | EDGAR, news, Dalio stream |
| 8 | LLM narrative | `narrative/base.py` | Interchangeable; template default |
| 9 | Report rendering | `report/build.py`, `report/render.py`, `report/templates/` | Self-contained HTML with inline SVG sparklines |
| 10 | Scheduling & delivery | `.github/workflows/monitor.yml`, `delivery/email.py`, `cli.py` | GitHub Actions cron, SMTP optional |

## Repository structure

```
macro-monitor/
├── config/
│   ├── universe.yaml        # baskets with point-in-time membership
│   ├── series.yaml          # FRED series, units, staleness windows
│   ├── indicators.yaml      # indicator registry (single source of truth)
│   ├── settings.yaml        # factor bands, alert rules, daily digest thresholds
│   └── scenarios.yaml       # scenario evidence rules, catalysts, invalidation
├── src/macromon/
│   ├── config.py            # Pydantic data contracts
│   ├── storage.py           # Parquet + DuckDB
│   ├── ingest/              # fred, equities (provider protocol), synthetic demo data
│   ├── indicators/engine.py # panel, baskets, transforms, derived indicators
│   ├── signals/             # expr evaluator, scoring, alerts
│   ├── scenarios/engine.py
│   ├── narrative/base.py    # template + LLM narrators, numeric guard
│   ├── report/              # payload builder, renderer, Jinja templates
│   ├── delivery/email.py
│   ├── pipeline.py          # orchestration
│   └── cli.py               # `macromon ...`
├── tests/                   # calculations, point-in-time, alerts, guard, end-to-end
├── docs/                    # this design pack
├── data/<live|demo>/        # store/ (Parquet), state/ (alert cooldowns), cache/ (HTTP)
├── reports/<live|demo>/     # weekly/*.md|html|json, daily/*.md, score_history.csv
└── .github/workflows/monitor.yml
```

## Storage schema

| Table | Key | Columns |
|---|---|---|
| `observations` | source, series_id, date | value, realtime_start, ingested_at, is_synthetic |
| `prices` | ticker, date | close, adj_close, volume, source, ingested_at, is_synthetic |
| `series_meta` | source, series_id | title, units, frequency, last_updated, observation_end, ingested_at |

Weekly report JSON payloads are the record of past scores and scenario evidence; the next report diffs against the most recent one.

## Deployment notes

- **Licensed data stays out of git.** FRED's ICE BofA and S&P series carry redistribution restrictions, so the Parquet store lives in the GitHub Actions cache (rebuilt from the APIs if evicted) and only rendered reports are committed. A cache eviction loses only previously seen vintages; move the store to S3/R2 if those matter.
- Secrets: `FRED_API_KEY` (required), `ANTHROPIC_API_KEY` (optional), SMTP variables (optional).
