"""Deterministic indicator calculations. No LLM involvement.

Each indicator is computed as a full time series (for history, direction and backtests);
the reported value is the last observation on or before `as_of`, with provenance attached.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from ..config import AppConfig, IndicatorDef
from ..storage import Store


# ------------------------------------------------------------------ data panel
@dataclass
class Panel:
    as_of: dt.date
    fred: dict[str, pd.Series]
    px: dict[str, pd.Series]
    baskets: dict[str, pd.Series]
    synthetic: bool
    price_source: str = "n/a"


def load_panel(cfg: AppConfig, store: Store, as_of: dt.date,
               as_of_ingest: dt.datetime | None = None) -> Panel:
    obs = store.latest("observations", as_of_ingest)
    px = store.latest("prices", as_of_ingest)
    fred = {}
    for sid, g in obs.groupby("series_id"):
        s = pd.Series(g["value"].values, index=pd.to_datetime(g["date"])).sort_index()
        fred[sid] = s[s.index <= pd.Timestamp(as_of)].astype(float)
    prices = {}
    for t, g in px.groupby("ticker"):
        s = pd.Series(g["adj_close"].values, index=pd.to_datetime(g["date"])).sort_index()
        prices[t] = s[s.index <= pd.Timestamp(as_of)].astype(float)
    baskets = {k: basket_index(b.members, prices) for k, b in cfg.universe.baskets.items()}
    synthetic = bool(obs.get("is_synthetic", pd.Series(dtype=bool)).any() or
                     px.get("is_synthetic", pd.Series(dtype=bool)).any())
    src = ",".join(sorted(px["source"].unique())) if not px.empty else "n/a"
    return Panel(as_of, fred, prices, baskets, synthetic, src)


def basket_index(members, prices: dict[str, pd.Series]) -> pd.Series:
    """Equal-weight, daily-rebalanced index using point-in-time membership.
    On each day the basket return is the mean return of members that were (a) in the basket
    that day per the membership record and (b) have a price on both days."""
    cols = {m.ticker: prices[m.ticker] for m in members if m.ticker in prices}
    if not cols:
        return pd.Series(dtype=float)
    df = pd.DataFrame(cols).sort_index()
    rets = df.pct_change(fill_method=None)
    mask = pd.DataFrame({m.ticker: [m.active(d.date()) for d in df.index] for m in members
                         if m.ticker in cols}, index=df.index)
    r = rets.where(mask).mean(axis=1, skipna=True).iloc[1:].fillna(0.0)
    return 100 * (1 + r).cumprod()


# ------------------------------------------------------------------ transforms
def apply_transform(s: pd.Series, d: IndicatorDef, bench: pd.Series | None = None) -> pd.Series:
    s = s.dropna()
    n = d.window
    if d.transform == "level":
        return s
    if d.transform == "diff":
        return s - s.shift(n)
    if d.transform in ("pct_change", "yoy"):
        return (s / s.shift(n) - 1) * 100
    if d.transform == "ann_change":
        return ((s / s.shift(n)) ** (d.periods_per_year / n) - 1) * 100
    if d.transform == "pctrank":
        return s.rolling(n, min_periods=max(n // 2, 20)).apply(lambda w: (w <= w[-1]).mean() * 100, raw=True)
    if d.transform == "vol":
        return np.log(s).diff().rolling(n).std() * np.sqrt(252) * 100
    if d.transform == "drawdown":
        return (s / s.rolling(n, min_periods=1).max() - 1) * 100
    if d.transform == "rel_return":
        a = (s / s.shift(n) - 1) * 100
        b = (bench / bench.shift(n) - 1) * 100
        return (a - b.reindex(a.index)).dropna()
    raise ValueError(d.transform)


# ------------------------------------------------------------------ derived ("fn:") indicators
def _pct(s, n):
    return (s / s.shift(n) - 1) * 100


def fn_software_vs_semis(p: Panel, cfg, d):
    a, b = p.baskets["enterprise_software"], p.baskets["semiconductors"]
    return (_pct(a, d.window) - _pct(b, d.window).reindex(a.index)).dropna()


def fn_ew_vs_cw(p: Panel, cfg, d):
    a, b = p.px["RSP"], p.px["SPY"]
    return (_pct(a, d.window) - _pct(b, d.window).reindex(a.index)).dropna()


def fn_breadth_above_50d(p: Panel, cfg, d):
    tickers = [m.ticker for b in cfg.universe.baskets.values() for m in b.members if m.ticker in p.px]
    df = pd.DataFrame({t: p.px[t] for t in tickers})
    above = (df > df.rolling(50).mean()).astype(float).where(df.rolling(50).count() == 50)
    n = above.notna().sum(axis=1).astype(float)
    return (above.sum(axis=1) / n.where(n > 0) * 100).dropna()


def fn_interest_to_receipts(p: Panel, cfg, d):
    i, r = p.fred["A091RC1Q027SBEA"], p.fred["FGRECPT"]
    return (i / r.reindex(i.index) * 100).dropna()


def fn_deficit_12m(p: Panel, cfg, d):
    return (p.fred["MTSDS133FMS"].rolling(12).sum() / 1000).dropna()


def fn_yield_dollar_gold_regime(p: Panel, cfg, d):
    th = cfg.settings.regimes["yield_dollar_gold"]
    dy = p.fred["DGS10"].diff(20)
    usd = p.px.get("UUP")
    if usd is None or usd.empty:
        usd = p.fred["DTWEXBGS"]
    dd, dg = _pct(usd, 20), _pct(p.px["GLD"], 20)
    dc = p.fred["BAMLH0A0HYM2"].diff(20)
    df = pd.concat({"dy": dy, "dd": dd, "dg": dg, "dc": dc}, axis=1).ffill().dropna()
    return df.apply(lambda r: classify_ydg(r.dy, r.dd, r.dg, r.dc, th), axis=1)


def classify_ydg(dy, dd, dg, dc, th) -> str:
    Y, D, G = th["yield_move_pct"], th["dollar_move_pct"], th["gold_move_pct"]
    if dy > Y and dd < -D and dg > G:
        return "sovereign_confidence"
    if dy > Y and dd < -D:
        return "yields_up_dollar_down"
    if dy > Y and dd > D:
        return "tightening_or_growth"
    if dy < -Y and dc > 25:
        return "falling_yields_wider_credit"
    if dy < -Y and dd > D:
        return "yields_down_dollar_up"
    return "mixed"


FUNCTIONS: dict[str, Callable] = {
    "software_vs_semis": fn_software_vs_semis, "ew_vs_cw": fn_ew_vs_cw,
    "breadth_above_50d": fn_breadth_above_50d, "interest_to_receipts": fn_interest_to_receipts,
    "deficit_12m": fn_deficit_12m, "yield_dollar_gold_regime": fn_yield_dollar_gold_regime,
}
FN_INPUTS = {
    "software_vs_semis": ["basket:enterprise_software", "basket:semiconductors"],
    "ew_vs_cw": ["px:RSP", "px:SPY"], "breadth_above_50d": ["px:<universe>"],
    "interest_to_receipts": ["fred:A091RC1Q027SBEA", "fred:FGRECPT"],
    "deficit_12m": ["fred:MTSDS133FMS"],
    "yield_dollar_gold_regime": ["fred:DGS10", "px:UUP", "px:GLD", "fred:BAMLH0A0HYM2"],
}
FN_MAX_AGE = {"interest_to_receipts": 200, "deficit_12m": 60}


# ------------------------------------------------------------------ results
@dataclass
class IndicatorResult:
    id: str
    label: str
    unit: str
    value: float | str | None
    obs_date: dt.date | None
    age_days: int | None
    stale: bool
    inputs: list[str]
    transform: str
    history: pd.Series = field(repr=False, default_factory=lambda: pd.Series(dtype=float))
    error: str | None = None

    def value_at(self, d: dt.date):
        h = self.history[self.history.index <= pd.Timestamp(d)]
        return None if h.empty else h.iloc[-1]

    def to_dict(self) -> dict:
        v = self.value
        if isinstance(v, (float, np.floating)):
            v = round(float(v), 4)
        return {"id": self.id, "label": self.label, "unit": self.unit, "value": v,
                "obs_date": str(self.obs_date) if self.obs_date else None, "age_days": self.age_days,
                "stale": self.stale, "inputs": self.inputs, "transform": self.transform, "error": self.error}


def _max_age(cfg: AppConfig, key: str, d: IndicatorDef) -> int:
    if d.source == "fred":
        return cfg.series.fred[d.ref].max_age_days
    if d.source == "fn":
        return FN_MAX_AGE.get(d.ref, 6)
    return 6  # prices and baskets: business-daily


def compute_all(cfg: AppConfig, panel: Panel) -> dict[str, IndicatorResult]:
    out = {}
    for key, d in cfg.indicators.items():
        inputs = FN_INPUTS.get(d.ref, []) if d.source == "fn" else [d.input]
        try:
            if d.source == "fred":
                s = apply_transform(panel.fred[d.ref], d)
            elif d.source == "px":
                s = apply_transform(panel.px[d.ref], d, panel.px.get(d.benchmark) if d.benchmark else None)
            elif d.source == "basket":
                b = panel.baskets[d.ref]
                if b.empty:
                    raise KeyError(f"basket {d.ref} has no members with data")
                s = apply_transform(b, d, panel.px.get(d.benchmark) if d.benchmark else None)
            else:
                s = FUNCTIONS[d.ref](panel, cfg, d)
            s = s.dropna()
            if s.empty:
                raise ValueError("no observations after transform")
            obs_date = s.index[-1].date()
            age = (panel.as_of - obs_date).days
            out[key] = IndicatorResult(key, d.label, d.unit, s.iloc[-1], obs_date, age,
                                       age > _max_age(cfg, key, d), inputs, d.transform, s)
        except (KeyError, ValueError) as e:
            out[key] = IndicatorResult(key, d.label, d.unit, None, None, None, True, inputs,
                                       d.transform, error=f"unavailable: {e}")
    return out
