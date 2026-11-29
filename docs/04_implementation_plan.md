# 4. Phased implementation plan

## Phase 1 — Minimum viable product (this delivery)

| Item | Status |
|---|---|
| FRED ingestion (37 series), cached, rate-limited, per-series failure isolation | Done — not yet run against the live API (see "Before first live run") |
| Equity basket data (yfinance behind a provider interface), point-in-time membership | Done — same caveat |
| Treasury curve, real yields, breakevens, term premium, curve slopes | Done |
| HY / IG / BBB spreads, NFCI, VIX, SLOOS | Done |
| Dollar, gold, oil, natural gas; yield–dollar–gold regime classifier | Done |
| Six-factor scoring with direction, freshness, confidence, critical warnings | Done (AI financing deliberately unscored until Phase 2) |
| Seven alert rules with severity, confirmation, cooldown, escalation | Done |
| Five-scenario evidence engine with diffs vs prior report | Done |
| Weekly Markdown + HTML report (10 sections), daily note only when meaningful | Done |
| Historical report storage + JSON payloads for comparison | Done |
| Scheduled execution (GitHub Actions), optional email, optional LLM narrative with number guard | Done |
| Tests: transforms, baskets, scoring, alerts, expression safety, number guard, point-in-time store, end-to-end determinism | 26 passing |

### Before the first live run
1. Push to GitHub and add the `FRED_API_KEY` secret (SMTP / Anthropic keys optional).
2. Run `macromon weekly` locally once; review the data-quality appendix for any FRED series IDs that fail and fix them in `series.yaml`.
3. Read through the heuristic bands in `settings.yaml` against your own priors — they're starting points, not calibrated.

## Phase 2 — Fundamentals and alerts depth (≈3–4 weeks part-time)

- SEC EDGAR `companyfacts` ingestion for hyperscaler/semis/infra/software names; quarterly metrics table (revenue, OCF, capex, capex/OCF, FCF, net debt, interest, leases, D&A, useful-life changes, RPO).
- Aggregate hyperscaler capex/OCF and debt-financed share → scores the **AI financing** factor and enables the "capex exceeds OCF" alert.
- Capex guidance tracking from 8-K exhibits (explicit numbers only; AI revenue only where disclosed).
- NY Fed ACM term premium alongside Kim-Wright; Treasury FiscalData auctions and MTS; TIC holdings.
- `config/calendar.yaml` for earnings dates, auctions, FOMC.
- Scenario evidence expanded with fundamental rules.

## Phase 3 — Intelligence and productivity (≈4 weeks)

- News retrieval (GDELT + primary-source RSS) with relevance filters; LLM summarises retrieved text only, with citations.
- Ray Dalio stream: store links and short excerpts, tag *stated* vs *system inference*, compare with alternative views.
- Census BTOS AI adoption, BLS industry productivity, BEA GDP by industry; high- vs low-AI-exposure industry comparison; the four-stage adoption → output framework.
- Monthly and quarterly report templates; Streamlit/Plotly dashboard reading the same Parquet store.

## Phase 4 — Research sophistication

- ALFRED vintages for true point-in-time macro history; backtest scores and alerts against episodes (2018 Q4, 2020, 2022, 2023 regional banks).
- Calibrate bands to percentiles / hit rates; mark components *calibrated*; confidence can then reach *high*.
- Longer credit history from a licensed source (FRED now limited to 3 years of ICE data).
- Factor attribution, regime classification backtests, scenario stress tests, licensed price/fundamentals vendor.

## Assumptions and decisions made without asking

| Decision | Why | Revisit if |
|---|---|---|
| pandas rather than Polars | Smaller dependency surface, fine at this data size | Data grows to intraday or thousands of tickers |
| Inline SVG sparklines instead of Plotly in the report | Self-contained HTML that renders in email; Plotly kept for the Phase 3 dashboard | You want interactive charts in the weekly |
| yfinance for prices | Free; adequate for personal research | Anything beyond personal use, or reliability problems → licensed vendor |
| GitHub Actions; store in Actions cache, reports in git | Zero infrastructure; keeps licensed raw data out of a public repo | Vintage history matters → object storage |
| Template narrative by default; LLM opt-in | Report must work unattended with no API key; avoids LLM drift | — |
| Heuristic bands from the spec plus my own starting points | Spec asked for transparent configurable thresholds | Phase 4 calibration |
| 3-year percentile windows | FRED ICE history limit | Licensed credit data |

## Open questions (none block Phase 1)

1. **Price data licensing** — stay on yfinance for personal use, or budget for a licensed vendor? (Cost and terms.)
2. **LLM narrative** — enable the Anthropic narrator for the weekly, or keep it fully deterministic?
3. **Delivery** — email via SMTP, or just the committed HTML/Markdown in the repo?
