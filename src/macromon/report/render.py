"""Render Markdown and self-contained HTML (inline SVG sparklines, no external assets)."""
from __future__ import annotations

import re
from pathlib import Path

import markdown
import numpy as np
import pandas as pd
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from ..indicators.engine import IndicatorResult, Panel
from ..narrative.base import Narrator
from .changes import template_wow, template_yoy

TPL = Path(__file__).parent / "templates"
SPARK = re.compile(r"\s?⟦spark:([a-z0-9_]+)⟧")


def _pct(s: pd.Series, n: int):
    s = s.dropna()
    return None if len(s) <= n else (s.iloc[-1] / s.iloc[-1 - n] - 1) * 100


def basket_table(cfg, panel: Panel) -> list[dict]:
    rows = []
    series = {k: (b.label, panel.baskets[k]) for k, b in cfg.universe.baskets.items()}
    series |= {t: (f"{t} — {lbl}", panel.px.get(t, pd.Series(dtype=float))) for t, lbl in cfg.universe.benchmarks.items()}
    spy = panel.px.get("SPY", pd.Series(dtype=float))
    f = lambda x, sign=True: "n/a" if x is None or pd.isna(x) else (f"{x:+.1f}%" if sign else f"{x:.1f}%")
    for k, (label, s) in series.items():
        if s is None or s.dropna().empty:
            rows.append({"label": label + " (no members/data)", **{c: "n/a" for c in
                         ("r1w", "r1m", "r3m", "r12m", "rel3m", "vol", "dd")}})
            continue
        r3, sp3 = _pct(s, 63), _pct(spy, 63)
        vol = np.log(s).diff().tail(21).std() * np.sqrt(252) * 100
        dd = (s.iloc[-1] / s.tail(252).max() - 1) * 100
        rows.append({"label": label, "r1w": f(_pct(s, 5)), "r1m": f(_pct(s, 21)), "r3m": f(r3),
                     "r12m": f(_pct(s, 252)), "rel3m": f(None if r3 is None or sp3 is None else r3 - sp3),
                     "vol": f(vol, False), "dd": f(dd)})
    return rows


def factor_text(payload: dict) -> dict[str, str]:
    out = {}
    ind = payload["indicators"]
    for k, f in payload["factors"].items():
        if not f["components"]:
            out[k] = "Not scored: required data not yet ingested."
            continue
        bits = []
        for c in f["components"]:
            disp = ind[c["indicator"]]["display"]
            sc = "n/a" if c["score"] is None else f"{c['score']:+d}"
            bits.append(f"{c['label']} {disp} ({sc}{', stale' if c['stale'] and c['score'] is not None else ''})")
        text = "; ".join(bits) + "."
        if f["warnings"]:
            text += " **Warning:** " + "; ".join(f["warnings"]) + "."
        out[k] = text
    return out


def sparkline(h: pd.Series, n: int = 130, w: int = 90, ht: int = 18) -> str:
    h = pd.to_numeric(h, errors="coerce").dropna().tail(n)
    if len(h) < 5:
        return ""
    y = h.values
    lo, hi = float(y.min()), float(y.max())
    rng = hi - lo or 1.0
    pts = " ".join(f"{i * w / (len(y) - 1):.1f},{ht - 2 - (v - lo) / rng * (ht - 4):.1f}" for i, v in enumerate(y))
    return (f'<svg class="spark" width="{w}" height="{ht}" viewBox="0 0 {w} {ht}" aria-hidden="true">'
            f'<polyline fill="none" stroke="currentColor" stroke-width="1.2" points="{pts}"/></svg>')


def narrative_sections(payload: dict, narrator: Narrator) -> dict[str, str]:
    es = payload["executive_summary"]
    direction = (f"On balance the environment is **{es['overall']}**: {es['improving']} factor(s) improving and "
                 f"{es['deteriorating']} deteriorating over 20 trading days.")
    if es["critical_warnings"]:
        direction += " Critical warnings are active regardless of the overall balance."
    sub = {k: payload[k] for k in ("factors", "alerts", "scenarios", "credit", "ydg", "rates_text")}
    ch = payload["changes"]
    slim = lambda tag: {
        "horizon": "one week" if tag == "1w" else "one year", "as_of": ch["as_of"],
        "compared_with": ch["week_ago"] if tag == "1w" else ch["year_ago"],
        "indicators": [{"label": r["label"], "group": r["group"], "now": r["now_display"],
                        "then": r[tag]["display"], "change": r[tag]["delta_display"], "z": r[tag]["z"]}
                       for r in ch["indicators"]],
        "equity_returns_pct": {b["label"]: b[tag] for b in ch["baskets"]},
        "factor_scores": {f["label"]: {"now": f["now"]["score"], "then": f[tag]["score"]} for f in ch["factors"].values()},
        "scenario_net_evidence": {s["title"]: {"now": s["now"]["balance"], "then": s[tag]["balance"],
                                               "supporting_now": s["now"]["supporting"],
                                               "supporting_then": s[tag]["supporting"]} for s in ch["scenarios"].values()},
        "alerts": [{"title": a["title"], "triggered_by": {payload["indicators"][k]["label"]: payload["indicators"][k]["display"]
                                                          for k in a["triggered_by"] if k in payload["indicators"]}}
                   for a in payload["alerts"]],
        "new_releases_this_week": ch["new_releases_this_week"] if tag == "1w" else [],
    }
    return {
        "wow": narrator.write("week_over_week: explain how conditions changed over the past week and what drove it",
                              slim("1w"), template_wow(ch), 260),
        "yoy": narrator.write("year_over_year: explain how the macro and AI-economy regime has shifted over the past year",
                              slim("1y"), template_yoy(ch), 300),
        "direction": narrator.write("direction", {"executive_summary": es, "factors": payload["factors"]}, direction, 80),
        "top": narrator.write("most_important", {"executive_summary": es, "alerts": payload["alerts"]}, es["most_important"], 80),
        "credit": narrator.write("credit", {"credit": payload["credit"], "indicators": {k: v for k, v in payload["indicators"].items() if "oas" in k or k in ("nfci", "vix")}}, "", 120),
        "sovereign": narrator.write("sovereign", sub, "", 150),
    }


def render_weekly(payload: dict, baskets: list[dict], ind: dict[str, IndicatorResult], narrator: Narrator) -> tuple[str, str]:
    env = Environment(loader=FileSystemLoader(TPL), undefined=StrictUndefined, trim_blocks=False, lstrip_blocks=False)
    md = env.get_template("weekly.md.j2").render(
        p=payload, es=payload["executive_summary"], ind=payload["indicators"], baskets=baskets,
        factor_text=factor_text(payload), narrative=narrative_sections(payload, narrator), narrator=narrator.name)
    md = re.sub(r"\n{3,}", "\n\n", md)
    html_body = markdown.markdown(md, extensions=["tables", "sane_lists"])
    html_body = SPARK.sub(lambda m: " " + sparkline(ind[m.group(1)].history) if m.group(1) in ind else "", html_body)
    html = env.get_template("page.html.j2").render(title=f"Weekly report {payload['as_of']}", body=html_body,
                                                   synthetic=payload["synthetic"])
    return SPARK.sub("", md), html


def render_daily(as_of, alerts, moves: list[tuple[str, str]], synthetic: bool, display: dict[str, str],
                 labels: dict[str, str]) -> str:
    """Short note: what happened, why it matters, confirmation, what to watch next."""
    show = lambda k, v: display.get(k, f"{v}")
    lines = [f"# Daily monitor — {as_of}", ""]
    if synthetic:
        lines += ["> **ILLUSTRATIVE DATA — NOT REAL MARKET OBSERVATIONS.**", ""]
    for a in alerts:
        what = ", ".join(f"{labels.get(k, k)} {show(k, v)}" for k, v in a.triggered_by.items())
        conf = "; ".join(f"{c['label']} {show(c['id'], c['value'])}" for c in a.confirmations) or "n/a"
        lines += [f"## {a.severity.upper()}: {a.title}", "", f"- **What happened:** {what}",
                  f"- **Why it matters:** {a.why}", f"- **Confirming / disconfirming indicators:** {conf}",
                  f"- **Watch next:** {a.next}", ""]
    if moves:
        lines += ["## Notable moves", ""] + [f"- {k}: {v}" for k, v in moves]
    return "\n".join(lines) + "\n"
