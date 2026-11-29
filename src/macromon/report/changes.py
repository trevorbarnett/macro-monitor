"""Week-over-week and year-over-year change view - deterministic.

For every configured indicator: value now, one week ago and one year ago (latest observation
available on each date), the change over each horizon in natural units (bp for rates and
spreads, pp for growth/inflation rates, % for prices, points for indices), and a z-score that
compares the change with the usual size of changes over that horizon in the indicator's own
history. Factor scores and scenario evidence are re-evaluated at the same past dates.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from ..config import AppConfig
from ..indicators.engine import IndicatorResult, Panel
from ..scenarios.engine import assess
from ..signals.scoring import round_score, score_value

HORIZONS = {"1w": 7, "1y": 365}


RATE_CATEGORIES = {"rates", "fed", "inflation"}
LOW_FREQ_FN = {"interest_to_receipts", "deficit_12m"}


def _fred_meta(cfg: AppConfig, r: IndicatorResult):
    d = cfg.indicators[r.id]
    return cfg.series.fred.get(d.ref) if d.source == "fred" else None


def is_low_freq(cfg: AppConfig, r: IndicatorResult) -> bool:
    m = _fred_meta(cfg, r)
    return (m is not None and m.freq in ("monthly", "quarterly")) or cfg.indicators[r.id].ref in LOW_FREQ_FN


def change_mode(cfg: AppConfig, r: IndicatorResult) -> str:
    """How a change in this indicator is expressed."""
    if r.unit == "bps":
        return "bp_native"        # spreads already stored in bp
    m = _fred_meta(cfg, r)
    if r.unit == "pct" and r.transform == "level" and m is not None and m.category in RATE_CATEGORIES:
        return "bp"               # yields, slopes, breakevens, policy rate (stored in %)
    if r.unit in ("pct", "pp"):
        return "pp"               # growth/inflation rates, ratios, relative returns
    if r.unit in ("usd", "usd_bn") and r.id != "deficit_12m":
        return "pct"              # prices
    return "abs"                  # indices (VIX, NFCI, dollar index), deficit


def _delta(now, then, mode):
    if now is None or then is None:
        return None
    if mode == "bp":
        return (now - then) * 100
    if mode == "pct":
        return (now / then - 1) * 100 if then else None
    return now - then             # bp_native, pp, abs


def _delta_series(s: pd.Series, n: int, mode: str) -> pd.Series:
    if mode == "pct":
        return (s / s.shift(n) - 1) * 100
    d = s - s.shift(n)
    return d * 100 if mode == "bp" else d


def fmt_delta(d, mode) -> str:
    if d is None or pd.isna(d):
        return "n/a"
    return {"bp": f"{d:+,.0f} bp", "bp_native": f"{d:+,.0f} bp", "pp": f"{d:+,.2f} pp", "pct": f"{d:+,.1f}%"}.get(mode, f"{d:+,.2f}")


def _obs_per(s: pd.Series, days: int, as_of: dt.date) -> int:
    recent = s[s.index > pd.Timestamp(as_of) - pd.Timedelta(days=365)]
    per_year = max(len(recent), 1)
    return max(1, round(per_year * days / 365))


def indicator_changes(cfg: AppConfig, ind: dict[str, IndicatorResult], as_of: dt.date) -> list[dict]:
    from .build import fmt

    rows = []
    for group, ids in cfg.settings.change_view.items():
        for i in ids:
            r = ind[i]
            mode = change_mode(cfg, r)
            row = {"group": group, "id": i, "label": r.label, "mode": mode, "now": r.value,
                   "now_display": fmt(r), "obs_date": str(r.obs_date) if r.obs_date else None,
                   "low_freq": is_low_freq(cfg, r)}
            h = pd.to_numeric(r.history, errors="coerce").dropna()
            for tag, days in HORIZONS.items():
                d0 = as_of - dt.timedelta(days=days)
                past = h[h.index <= pd.Timestamp(d0)]
                then = None if past.empty else float(past.iloc[-1])
                then_date = None if past.empty else past.index[-1].date()
                delta = _delta(r.value if isinstance(r.value, (int, float, np.floating)) else None, then, mode)
                z = None
                if delta is not None and len(h) > 30:
                    n = _obs_per(h, days, as_of)
                    hist = _delta_series(h, n, mode).dropna()
                    hist = hist[hist.index <= pd.Timestamp(as_of)].tail(756 if tag == "1w" else 10_000)
                    sd = hist.std()
                    if sd and not pd.isna(sd) and len(hist) >= 20:
                        z = float(delta / sd)
                same_obs = then_date is not None and r.obs_date is not None and then_date == r.obs_date
                row[tag] = {
                    "value": then, "display": fmt(r, then) if then is not None else "n/a",
                    "obs_date": str(then_date) if then_date else None,
                    "delta": None if delta is None else round(float(delta), 4),
                    "delta_display": "no new data" if same_obs else fmt_delta(delta, mode),
                    "z": None if z is None else round(z, 2), "no_new_data": same_obs,
                }
            rows.append(row)
    return rows


def basket_changes(cfg: AppConfig, panel: Panel) -> list[dict]:
    rows = []
    series = {k: (b.label, panel.baskets[k]) for k, b in cfg.universe.baskets.items()}
    series |= {t: (t, panel.px.get(t, pd.Series(dtype=float))) for t in cfg.universe.benchmarks}
    for k, (label, s) in series.items():
        s = s.dropna()
        if s.empty:
            continue
        out = {"id": k, "label": label}
        for tag, days in HORIZONS.items():
            past = s[s.index <= pd.Timestamp(panel.as_of - dt.timedelta(days=days))]
            out[tag] = None if past.empty else round(float((s.iloc[-1] / past.iloc[-1] - 1) * 100), 2)
        rows.append(out)
    return rows


def _values_at(ind: dict[str, IndicatorResult], d: dt.date) -> dict:
    out = {}
    for k, r in ind.items():
        v = r.value_at(d) if not r.history.empty else None
        out[k] = None if v is None or (isinstance(v, float) and pd.isna(v)) else v
    return out


def factor_timeline(cfg: AppConfig, ind: dict[str, IndicatorResult], as_of: dt.date) -> dict:
    """Factor score now / 1w ago / 1y ago, recomputed with the same rules."""
    out = {}
    for k, f in cfg.settings.factors.items():
        row = {}
        for tag, days in {"now": 0, **HORIZONS}.items():
            d = as_of - dt.timedelta(days=days)
            sc = [score_value(c, ind[c.indicator].value_at(d)) for c in f.components]
            sc = [x for x in sc if x is not None]
            raw = sum(sc) / len(sc) if sc else None
            row[tag] = {"score": round_score(raw) if raw is not None else None,
                        "raw": None if raw is None else round(raw, 2)}
        out[k] = {"label": f.label, **row}
    return out


def scenario_timeline(cfg: AppConfig, ind: dict[str, IndicatorResult], as_of: dt.date) -> dict:
    out = {}
    for tag, days in HORIZONS.items():
        for k, s in assess(cfg, _values_at(ind, as_of - dt.timedelta(days=days)), None).items():
            out.setdefault(k, {"title": s.title})[tag] = {"balance": s.balance, "supporting": s.supporting,
                                                           "contradicting": s.contradicting}
    return out


def top_movers(rows: list[dict], tag: str, n: int = 6, min_z: float = 1.0) -> list[dict]:
    cands = [r for r in rows if r[tag]["z"] is not None and not r[tag]["no_new_data"] and abs(r[tag]["z"]) >= min_z]
    return sorted(cands, key=lambda r: -abs(r[tag]["z"]))[:n]


def build_changes(cfg: AppConfig, ind: dict[str, IndicatorResult], panel: Panel, scen_now: dict) -> dict:
    rows = indicator_changes(cfg, ind, panel.as_of)
    factors = factor_timeline(cfg, ind, panel.as_of)
    scen = scenario_timeline(cfg, ind, panel.as_of)
    for k, s in scen_now.items():
        scen[k]["now"] = {"balance": s.balance, "supporting": s.supporting, "contradicting": s.contradicting}
    new_releases = [r for r in rows if r["1w"]["obs_date"] and r["obs_date"] and r["1w"]["obs_date"] != r["obs_date"]
                    and r["low_freq"]]
    return {
        "as_of": str(panel.as_of),
        "week_ago": str(panel.as_of - dt.timedelta(days=7)),
        "year_ago": str(panel.as_of - dt.timedelta(days=365)),
        "groups": list(cfg.settings.change_view), "indicators": rows, "baskets": basket_changes(cfg, panel),
        "factors": factors, "scenarios": scen,
        "movers_1w": [r["id"] for r in top_movers(rows, "1w")],
        "movers_1y": [r["id"] for r in top_movers(rows, "1y", n=8)],
        "new_releases_this_week": [r["id"] for r in new_releases],
    }


# ------------------------------------------------------------------ deterministic commentary
def _mover_text(rows_by_id, ids, tag):
    parts = []
    for i in ids:
        r = rows_by_id[i]
        c = r[tag]
        parts.append(f"{r['label']} {c['delta_display']} to {r['now_display']} ({c['z']:+.1f}σ vs its usual {'weekly' if tag == '1w' else 'annual'} change)")
    return parts


def _factor_moves(ch, tag):
    out = []
    for f in ch["factors"].values():
        a, b = f[tag]["score"], f["now"]["score"]
        if a is not None and b is not None and a != b:
            out.append(f"{f['label']} {a:+d} → {b:+d}")
    return out


def _scenario_moves(ch, tag):
    out = []
    for s in ch["scenarios"].values():
        a, b = s[tag]["balance"], s["now"]["balance"]
        if a != b:
            out.append(f"{s['title']} net evidence {a:+d} → {b:+d}")
    return out


def template_wow(ch: dict) -> str:
    by = {r["id"]: r for r in ch["indicators"]}
    lines = []
    m = _mover_text(by, ch["movers_1w"], "1w")
    lines.append("**Largest moves this week relative to their normal weekly range:** " +
                 ("; ".join(m) + "." if m else "no indicator moved more than one standard deviation of its usual weekly change."))
    eq = {b["id"]: b for b in ch["baskets"]}
    eqt = [f"{b['label']} {b['1w']:+.1f}%" for b in eq.values() if b.get("1w") is not None]
    if eqt:
        lines.append("**Equities, 1 week:** " + "; ".join(eqt) + ".")
    fm, sm = _factor_moves(ch, "1w"), _scenario_moves(ch, "1w")
    lines.append("**Scores vs a week ago:** " + ("; ".join(fm) if fm else "no factor score changed") + ".")
    if sm:
        lines.append("**Scenario evidence vs a week ago:** " + "; ".join(sm) + ".")
    if ch["new_releases_this_week"]:
        lines.append("**New data released this week:** " + ", ".join(by[i]["label"] for i in ch["new_releases_this_week"]) + ".")
    return "\n\n".join(lines)


def template_yoy(ch: dict) -> str:
    by = {r["id"]: r for r in ch["indicators"]}
    lines = []
    m = _mover_text(by, ch["movers_1y"], "1y")
    lines.append("**Largest changes over the past year relative to typical annual changes:** " +
                 ("; ".join(m) + "." if m else "no indicator's 12-month change exceeds one standard deviation of its history."))
    eqt = [f"{b['label']} {b['1y']:+.1f}%" for b in ch["baskets"] if b.get("1y") is not None]
    if eqt:
        lines.append("**Equities, 12 months:** " + "; ".join(eqt) + ".")
    fm, sm = _factor_moves(ch, "1y"), _scenario_moves(ch, "1y")
    lines.append("**Scores vs a year ago:** " + ("; ".join(fm) if fm else "no factor score differs from a year ago") + ".")
    if sm:
        lines.append("**Scenario evidence vs a year ago:** " + "; ".join(sm) + ".")
    return "\n\n".join(lines)
