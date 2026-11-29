# 2. Data source inventory

Status: **P1** implemented in Phase 1 · **P2–P4** planned · **✗** not accessible without paid institutional data.
Costs and terms change; verify before relying on any source. Rate limits are as published by the provider at time of writing.

| Source | Data | Status | Cost | Frequency / lag | Licensing | Limitations |
|---|---|---|---|---|---|---|
| **FRED API** (St. Louis Fed) | Treasury curve, real yields, breakevens, Kim-Wright term premium, Fed balance sheet, dollar index, ICE BofA OAS, NFCI, VIX, CPI/PCE, productivity, GDP, fiscal series, release calendar | P1 | Free (API key) | Daily to quarterly; most dailies update next morning | Public-domain for government series; **ICE BofA, S&P, some EIA series are licensed and may not be redistributed** | **Since April 2026 ICE BofA spreads (and some licensed series, e.g. EIA spot oil) are limited to ~3 years of history on FRED** — constrains percentile windows and threshold calibration. Latest-vintage only unless ALFRED is used. |
| **ALFRED** (FRED vintages) | Point-in-time macro data | P4 | Free | — | As FRED | Needed to backtest scores without revision look-ahead |
| **Yahoo Finance via yfinance** | Equity/ETF adjusted prices (baskets, SPY/RSP/EFA/EEM, GLD, UUP) | P1 | Free | Daily, same evening | Unofficial; Yahoo terms restrict use to personal purposes | Can break or rate-limit without notice; adjusted history is restated after dividends (handled by append-changes) |
| Licensed price vendor (e.g. Tiingo, Polygon, EODHD) | Same, plus fundamentals on some tiers | P4 option | Paid, low-cost retail tiers exist | Daily | Vendor licence | Drop-in via `PriceProvider` protocol |
| **SEC EDGAR** (XBRL `companyfacts`, filings, 8-K) | Revenue, OCF, capex, debt, interest, leases, D&A, RPO, segment data | P2 | Free | Quarterly, at filing | Public | Requires User-Agent; ~10 req/s fair-access limit; AI revenue rarely tagged — must come from text with explicit disclosure only |
| Earnings releases / transcripts | Guidance, capex commentary | P2 | Releases free (8-K ex-99); transcripts usually paid | Quarterly | Varies | Free path = press releases + 8-K exhibits |
| **NY Fed ACM term premium** | 10Y term premium (second model alongside Kim-Wright) | P2 | Free download | Daily, lagged | Public | File download, not an API |
| **Treasury FiscalData API** | Auction results (incl. high yield vs WI for tails where available), Monthly Treasury Statement, debt to the penny, interest expense | P2 | Free | Daily / monthly | Public | Auction tail requires when-issued yield; WI data is not in FiscalData — tails approximated or sourced elsewhere |
| **TIC** (Treasury International Capital) | Foreign holdings of Treasuries | P2 | Free | Monthly, ~6-week lag | Public | Custodial bias (holdings attributed to custody location) |
| **CBO** | Baseline deficits, debt projections, interest outlays | P3 | Free | Several times a year | Public | Manual/structured download |
| **BLS API v2** | Productivity by industry, unit labor costs, employment by sector | P3 | Free (key) | Monthly / quarterly | Public | Daily query cap; industry productivity is annual with long lags |
| **BEA API** | GDP by industry, IP investment detail | P3 | Free (key) | Quarterly | Public | Revisions |
| **Census BTOS** | Business AI-use survey (adoption) | P3 | Free | Biweekly | Public | Self-reported; definition changes |
| **EIA API** | Oil, gas, inventories, production | P2 | Free (key) | Daily / weekly | Public | — |
| News (GDELT, primary-source RSS: Fed, Treasury, USTR, OFAC, OPEC) | Geopolitics, sanctions, tariffs | P3 | Free | Continuous | Varies | Needs relevance filtering and dedup; LLM summarises only retrieved text |
| Ray Dalio publications (LinkedIn/X posts, economicprinciples.org, interviews) | Views on Big Cycle, debt, gold, AI | P3 | Free | Irregular | Copyright — store links + short excerpts only | Attribute verbatim vs inferred carefully |
| Forward earnings revisions | Consensus EPS revisions | ✗ | Institutional (LSEG/FactSet/Bloomberg) | — | Restrictive | **Not available from free sources;** report says so rather than approximating |
| Hyperscaler CDS | Single-name CDS spreads | ✗ | Institutional (Markit/Bloomberg) | — | Restrictive | Proxy: issuer bond spreads via TRACE (FINRA, free, delayed) — P4 |
| Corporate bond issuance | Issuance volumes | P3 partial | SIFMA monthly statistics free | Monthly | SIFMA terms | Coarse; no issuer detail |
| Defaults / distressed | Default rates | P3 partial | Rating-agency summaries free, data paid | Monthly | Restrictive | Coverage limited to headline figures |

## Phase 1 substitutions and their reasons

- **Gold:** FRED no longer carries LBMA gold prices, so the GLD ETF is used (tracking error vs spot is small but not zero).
- **Dollar:** DTWEXBGS is published with a lag; the UUP ETF provides a timelier signal for the yield–dollar–gold classifier, falling back to DTWEXBGS if unavailable.
- **Breadth:** True S&P 500 breadth needs constituent data. Phase 1 uses (a) equal- vs cap-weighted S&P (RSP − SPY) and (b) % of the tracked AI universe above its 50-day average.
- **Term premium:** Kim-Wright (FRED `THREEFYTP10`) in Phase 1; ACM added in Phase 2 so the report can show model disagreement.
- **AI model providers basket:** no frontier model developer is listed yet (Anthropic's IPO was reported as scheduled and OpenAI as pre-IPO in recent IPO trackers). The basket exists with no members; it renders as "no members/data" rather than substituting proxies.
