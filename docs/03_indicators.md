# 3. Indicator registry and calculation methodology

The registry lives in `config/indicators.yaml`; this page is generated from it (plus the factor and alert configuration) and is the reference for every number in the report.

## Calculation conventions

- **Windows** are counted in observations of the input's native frequency: trading days for daily series, weeks for weekly, months/quarters for monthly/quarterly (`yoy` = 12 monthly or 4 quarterly observations).
- **diff**: `x_t − x_{t−n}` (spreads in bp, yields in percentage points shown as bp). **pct_change / yoy**: `(x_t / x_{t−n} − 1)·100`. **ann_change**: `((x_t / x_{t−n})^{p/n} − 1)·100` with p periods per year.
- **pctrank**: share of the trailing window (incl. today) at or below today's value. Windows are 756 trading days (≈3 years) because FRED now limits ICE BofA history to ~3 years.
- **vol**: annualised standard deviation of daily log returns ×√252. **drawdown**: distance from the trailing 252-day high.
- **Baskets**: equal-weight, rebalanced daily, from split/dividend-adjusted closes. Membership is point-in-time (`start` inclusive, `end` exclusive), so additions and removals don't leak into history. Members without a price on a day are skipped that day rather than forward-filled.
- **Relative performance**: simple return difference over the window (basket minus benchmark), not a ratio.
- **Staleness**: an indicator is stale when the age of its last observation exceeds the series' `max_age_days`, which is set from each release's normal publication lag (e.g. monthly CPI is dated the 1st of the reference month, so ~75 days is normal).
- **Yield–dollar–gold regime** (20 trading days, thresholds in `settings.yaml`): 10Y Δ > +15 bp & dollar < −1% & gold > +2% → *sovereign_confidence*; 10Y up & dollar down → *yields_up_dollar_down*; 10Y up & dollar up → *tightening_or_growth*; 10Y down & HY +25 bp → *falling_yields_wider_credit*; 10Y down & dollar up → *yields_down_dollar_up*; else *mixed*. Diagnostic, not causal.

## Scoring methodology

Each factor component maps an indicator value to −2…+2 through ordered bands (`value < max` → score) or a category map. The factor score is the mean of available component scores, rounded half away from zero. Reported separately: **direction** (component-score mean now vs 20 trading days ago: ±0.25 threshold), **freshness**, **confidence** (coverage ≥80% and all fresh → high; ≥50% → medium; else low; capped at *medium* while no component is calibrated, and by each factor's `max_confidence`), and **critical warnings** (any critical component at −2).

Method labels: *heuristic* = hand-set threshold; *percentile* = scored against own trailing history; *calibrated* = validated by backtest. **No component is calibrated in Phase 1.** `macromon score-history` produces month-end factor histories for backtesting; it uses current-vintage data, so revisions create look-ahead until ALFRED vintages are wired in (Phase 4).

## Factor components

| Factor | Indicator | Method | Critical | Bands / map |
|---|---|---|:---:|---|
| AI monetization | `sw_vs_semis_3m` | heuristic |  | < -15: -2; -15–-5: -1; -5–5: +0; 5–15: +1; ≥ 15: +2 |
| AI monetization | `hyper_vs_spy_3m` | heuristic |  | < -15: -2; -15–-5: -1; -5–5: +0; 5–15: +1; ≥ 15: +2 |
| AI financing sustainability | — | — | — | Requires hyperscaler capex / operating cash flow from SEC filings (Phase 2). |
| Corporate credit health | `hy_oas` | heuristic | yes | < 350: +1; 350–550: +0; 550–750: -1; ≥ 750: -2 |
| Corporate credit health | `hy_oas_chg20d` | heuristic | yes | < -25: +1; -25–25: +0; 25–75: -1; ≥ 75: -2 |
| Corporate credit health | `bbb_oas_pct3y` | percentile |  | < 20: +1; 20–70: +0; 70–90: -1; ≥ 90: -2 |
| Corporate credit health | `nfci` | heuristic |  | < -0.35: +1; -0.35–0: +0; 0–0.5: -1; ≥ 0.5: -2 |
| Corporate credit health | `vix` | heuristic |  | < 14: +1; 14–22: +0; 22–32: -1; ≥ 32: -2 |
| Sovereign debt stability | `term_prem_chg60d` | heuristic |  | < -0.25: +1; -0.25–0.2: +0; 0.2–0.5: -1; ≥ 0.5: -2 |
| Sovereign debt stability | `ust_30y_chg20d` | heuristic | yes | < -0.2: +1; -0.2–0.2: +0; 0.2–0.45: -1; ≥ 0.45: -2 |
| Sovereign debt stability | `ydg_regime` | heuristic | yes | sovereign_confidence: -2; yields_up_dollar_down: -1; tightening_or_growth: +0; falling_yields_wider_credit: +0; mixed: +0; yields_down_dollar_up: +0 |
| Sovereign debt stability | `interest_to_receipts` | heuristic |  | < 10: +1; 10–15: +0; 15–20: -1; ≥ 20: -2 |
| Sovereign debt stability | `debt_gdp_chg4q` | heuristic |  | < -2: +2; -2–0: +1; 0–2: +0; 2–5: -1; ≥ 5: -2 |
| Inflation and energy stability | `core_pce_yoy` | heuristic |  | < 1.5: +0; 1.5–2.3: +2; 2.3–2.8: +1; 2.8–3.3: +0; 3.3–4: -1; ≥ 4: -2 |
| Inflation and energy stability | `core_cpi_3m_ann` | heuristic |  | < 1.5: +0; 1.5–2.5: +1; 2.5–3.5: +0; 3.5–4.5: -1; ≥ 4.5: -2 |
| Inflation and energy stability | `fwd_5y5y` | heuristic |  | < 1.8: +0; 1.8–2.5: +1; 2.5–2.8: +0; 2.8–3.1: -1; ≥ 3.1: -2 |
| Inflation and energy stability | `brent_chg60d` | heuristic |  | < -15: +1; -15–15: +0; 15–30: -1; ≥ 30: -2 |
| Realized productivity | `productivity_yoy` | heuristic |  | < 0: -2; 0–0.75: -1; 0.75–1.75: +0; 1.75–2.75: +1; ≥ 2.75: +2 |
| Realized productivity | `ulc_yoy` | heuristic |  | < 1.5: +1; 1.5–3: +0; 3–4.5: -1; ≥ 4.5: -2 |
| Realized productivity | `real_gdp_yoy` | heuristic |  | < 0: -2; 0–1: -1; 1–2: +0; 2–3: +1; ≥ 3: +2 |

## Alert rules

| Rule | Fires when | Critical when | Cooldown |
|---|---|---|---|
| High-yield spreads widened sharply | `hy_oas_chg5d > 50` | `hy_oas_chg5d > 100` | 5d (escalation to critical overrides) |
| 10-year Treasury yield jumped | `ust_10y_chg5d > 0.30` | `ust_10y_chg5d > 0.50` | 5d (escalation to critical overrides) |
| Yields rising while the dollar weakens | `ust_10y_chg5d > 0.15 and dollar_etf_chg5d < -1.0` | `ust_10y_chg5d > 0.25 and dollar_etf_chg5d < -1.5 and gold_chg5d > 2` | 5d (escalation to critical overrides) |
| Semiconductor and software baskets both fell sharply | `semis_ret_1m < -10 and software_ret_1m < -10` | `semis_ret_1m < -20 and software_ret_1m < -20` | 5d (escalation to critical overrides) |
| Credit spreads widening alongside equity declines | `hy_oas_chg5d > 25 and spy_ret_1w < -3` | `hy_oas_chg5d > 60 and spy_ret_1w < -6` | 5d (escalation to critical overrides) |
| Oil price shock | `brent_chg5d > 10 or brent_chg5d < -10` | `brent_chg5d > 20` | 5d (escalation to critical overrides) |
| Several risk factors deteriorating together | `factors_deteriorating >= 3` | `factors_deteriorating >= 4` | 5d (escalation to critical overrides) |

## Indicator registry

| id | Label | Input | Transform | Window | Unit |
|---|---|---|---|---|---|
| `hy_oas` | HY OAS | `fred:BAMLH0A0HYM2` | level |  | bps |
| `hy_oas_chg5d` | HY OAS 5d change | `fred:BAMLH0A0HYM2` | diff | 5 | bps |
| `hy_oas_chg20d` | HY OAS 20d change | `fred:BAMLH0A0HYM2` | diff | 20 | bps |
| `hy_oas_pct3y` | HY OAS 3y percentile | `fred:BAMLH0A0HYM2` | pctrank | 756 | pctile |
| `ig_oas` | IG OAS | `fred:BAMLC0A0CM` | level |  | bps |
| `ig_oas_chg20d` | IG OAS 20d change | `fred:BAMLC0A0CM` | diff | 20 | bps |
| `bbb_oas` | BBB OAS | `fred:BAMLC0A4CBBB` | level |  | bps |
| `bbb_oas_pct3y` | BBB OAS 3y percentile | `fred:BAMLC0A4CBBB` | pctrank | 756 | pctile |
| `nfci` | Chicago Fed NFCI | `fred:NFCI` | level |  | index |
| `vix` | VIX | `fred:VIXCLS` | level |  | index |
| `sloos_ci` | SLOOS net % tightening (C&I) | `fred:DRTSCILM` | level |  | pct |
| `ust_3m` | 3M yield | `fred:DGS3MO` | level |  | pct |
| `ust_2y` | 2Y yield | `fred:DGS2` | level |  | pct |
| `ust_10y` | 10Y yield | `fred:DGS10` | level |  | pct |
| `ust_30y` | 30Y yield | `fred:DGS30` | level |  | pct |
| `ust_2y_chg5d` | 2Y 5d change | `fred:DGS2` | diff | 5 | pct |
| `ust_10y_chg5d` | 10Y 5d change | `fred:DGS10` | diff | 5 | pct |
| `ust_10y_chg20d` | 10Y 20d change | `fred:DGS10` | diff | 20 | pct |
| `ust_30y_chg20d` | 30Y 20d change | `fred:DGS30` | diff | 20 | pct |
| `real_10y` | 10Y real yield | `fred:DFII10` | level |  | pct |
| `real_10y_chg20d` | 10Y real yield 20d change | `fred:DFII10` | diff | 20 | pct |
| `curve_10y2y` | 10Y-2Y slope | `fred:T10Y2Y` | level |  | pct |
| `curve_10y3m` | 10Y-3M slope | `fred:T10Y3M` | level |  | pct |
| `curve_10y2y_chg20d` | 10Y-2Y 20d change | `fred:T10Y2Y` | diff | 20 | pct |
| `term_prem_10y` | 10Y term premium (KW) | `fred:THREEFYTP10` | level |  | pct |
| `term_prem_chg60d` | Term premium 60d change | `fred:THREEFYTP10` | diff | 60 | pct |
| `fed_funds` | Effective fed funds | `fred:DFF` | level |  | pct |
| `fed_assets_chg13w` | Fed balance sheet 13w change | `fred:WALCL` | pct_change | 13 | pct |
| `dollar_broad_chg20d` | Broad dollar 20d change | `fred:DTWEXBGS` | pct_change | 20 | pct |
| `dollar_etf_chg20d` | UUP 20d change | `px:UUP` | pct_change | 20 | pct |
| `gold_chg20d` | Gold (GLD) 20d change | `px:GLD` | pct_change | 20 | pct |
| `gold_chg5d` | Gold (GLD) 5d change | `px:GLD` | pct_change | 5 | pct |
| `dollar_etf_chg5d` | UUP 5d change | `px:UUP` | pct_change | 5 | pct |
| `ydg_regime` | Yield-dollar-gold regime | `fn:yield_dollar_gold_regime` | level |  | code |
| `debt_gdp` | Federal debt % GDP | `fred:GFDEGDQ188S` | level |  | pct |
| `debt_gdp_chg4q` | Debt/GDP 4q change | `fred:GFDEGDQ188S` | diff | 4 | pp |
| `interest_to_receipts` | Federal interest / receipts | `fn:interest_to_receipts` | level |  | pct |
| `deficit_12m` | Federal surplus (+) / deficit (-), trailing 12m | `fn:deficit_12m` | level |  | usd_bn |
| `cpi_yoy` | CPI y/y | `fred:CPIAUCSL` | yoy | 12 | pct |
| `core_cpi_yoy` | Core CPI y/y | `fred:CPILFESL` | yoy | 12 | pct |
| `core_cpi_3m_ann` | Core CPI 3m annualized | `fred:CPILFESL` | ann_change | 3 | pct |
| `pce_yoy` | PCE y/y | `fred:PCEPI` | yoy | 12 | pct |
| `core_pce_yoy` | Core PCE y/y | `fred:PCEPILFE` | yoy | 12 | pct |
| `wages_yoy` | Avg hourly earnings y/y | `fred:CES0500000003` | yoy | 12 | pct |
| `breakeven_10y` | 10Y breakeven | `fred:T10YIE` | level |  | pct |
| `fwd_5y5y` | 5y5y forward inflation | `fred:T5YIFR` | level |  | pct |
| `brent` | Brent | `fred:DCOILBRENTEU` | level |  | usd |
| `brent_chg60d` | Brent 60d change | `fred:DCOILBRENTEU` | pct_change | 60 | pct |
| `brent_chg5d` | Brent 5d change | `fred:DCOILBRENTEU` | pct_change | 5 | pct |
| `wti` | WTI | `fred:DCOILWTICO` | level |  | usd |
| `natgas_chg20d` | Henry Hub 20d change | `fred:DHHNGSP` | pct_change | 20 | pct |
| `productivity_yoy` | Labor productivity y/y | `fred:OPHNFB` | yoy | 4 | pct |
| `productivity_qoq_ann` | Labor productivity q/q ann. | `fred:OPHNFB` | ann_change | 1 | pct |
| `ulc_yoy` | Unit labor costs y/y | `fred:ULCNFB` | yoy | 4 | pct |
| `real_gdp_yoy` | Real GDP y/y | `fred:GDPC1` | yoy | 4 | pct |
| `ip_invest_yoy` | IP-products investment y/y (nominal) | `fred:Y001RC1Q027SBEA` | yoy | 4 | pct |
| `spy_ret_1w` | SPY 1w | `px:SPY` | pct_change | 5 | pct |
| `spy_ret_1m` | SPY 1m | `px:SPY` | pct_change | 21 | pct |
| `spy_drawdown` | SPY drawdown from 52w high | `px:SPY` | drawdown | 252 | pct |
| `spy_vol_1m` | SPY 1m realized vol | `px:SPY` | vol | 21 | pct |
| `ew_vs_cw_3m` | RSP minus SPY, 3m | `fn:ew_vs_cw` | level | 63 | pct |
| `sw_vs_semis_1m` | Software minus semis, 1m | `fn:software_vs_semis` | level | 21 | pct |
| `sw_vs_semis_3m` | Software minus semis, 3m | `fn:software_vs_semis` | level | 63 | pct |
| `semis_ret_1m` | Semis basket 1m | `basket:semiconductors` | pct_change | 21 | pct |
| `software_ret_1m` | Software basket 1m | `basket:enterprise_software` | pct_change | 21 | pct |
| `hyper_vs_spy_3m` | Hyperscalers vs SPY, 3m | `basket:hyperscalers` | rel_return | 63 | pct |
| `infra_vs_spy_3m` | Physical infra vs SPY, 3m | `basket:physical_infra` | rel_return | 63 | pct |
| `breadth_50d` | Tracked universe above 50d MA | `fn:breadth_above_50d` | level |  | pct |
