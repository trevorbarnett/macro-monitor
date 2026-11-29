"""Assemble the structured report payload and the deterministic narrative fallbacks.
Everything here is rules over computed indicators - reproducible and testable."""
from __future__ import annotations

import datetime as dt

from ..config import AppConfig
from ..indicators.engine import IndicatorResult
from ..scenarios.engine import ScenarioAssessment
from ..signals.alerts import Alert
from ..signals.scoring import FactorScore

CHANGE_TRANSFORMS = {"diff", "pct_change", "yoy", "ann_change", "rel_return"}


def fmt(r: IndicatorResult | None, v=None) -> str:
    if r is None:
        return "n/a"
    v = r.value if v is None else v
    if v is None:
        return "n/a"
    if isinstance(v, str):
        return v.replace("_", " ")
    signed = r.transform in CHANGE_TRANSFORMS or r.id.endswith(("_vs_semis_1m", "_vs_semis_3m", "_vs_cw_3m"))
    s = "+" if signed and v > 0 else ""
    u = r.unit
    if u == "bps":
        return f"{s}{v:,.0f} bp"
    if u == "pct" and r.transform == "diff":
        return f"{s}{v * 100:,.0f} bp"
    if u == "pct":
        return f"{s}{v:,.2f}%" if not signed else f"{s}{v:,.1f}%"
    if u == "pctile":
        return f"{v:,.0f}th pctile"
    if u == "pp":
        return f"{s}{v:,.1f} pp"
    neg = "-" if v < 0 else s
    if u == "usd":
        return f"{neg}${abs(v):,.2f}"
    if u == "usd_bn":
        return f"{neg}${abs(v):,.0f}bn"
    return f"{s}{v:,.2f}"


def _v(ind, k):
    r = ind.get(k)
    return None if r is None else r.value


def classify_rotation(ind) -> tuple[str, str]:
    spy1m, hy20, br = _v(ind, "spy_ret_1m"), _v(ind, "hy_oas_chg20d"), _v(ind, "breadth_50d")
    se, sw, rel = _v(ind, "semis_ret_1m"), _v(ind, "software_ret_1m"), _v(ind, "sw_vs_semis_1m")
    if None in (spy1m, se, sw):
        return "insufficient data", "Equity data unavailable."
    if spy1m < -5 and (hy20 or 0) > 25 and (br is None or br < 40):
        return "broad risk-off", "Market-wide decline with widening credit spreads and weak breadth."
    if se < -5 and sw < -5 and spy1m > -3:
        return ("AI-specific de-rating",
                "Both AI layers fell while the broad market held up. Without revision data (Phase 2) this "
                "cannot yet be split into valuation compression versus earnings downgrades.")
    if rel is not None and abs(rel) > 5 and abs(spy1m) < 3:
        lead = "software" if rel > 0 else "semiconductors"
        return "rotation", f"Relative move of {rel:+.1f}% toward {lead} with a stable broad market."
    return "no clear pattern", "Moves are within normal ranges for rotation analysis."


def classify_credit(ind) -> tuple[str, str]:
    hy, hy20, ig20, vix = (_v(ind, k) for k in ("hy_oas", "hy_oas_chg20d", "ig_oas_chg20d", "vix"))
    if hy is None or hy20 is None:
        return "insufficient data", "HY spread data unavailable."
    band = "benign" if hy < 350 else "caution" if hy < 550 else "elevated stress" if hy < 750 else "severe stress"
    if hy20 > 25 and (ig20 or 0) > 10 and (vix or 0) > 22:
        state = "spreading"
    elif hy20 > 25:
        state = "emerging"
    elif hy20 < -25:
        state = "receding"
    else:
        state = "stable"
    return state, f"HY OAS {hy:,.0f} bp ({band} band, heuristic), {hy20:+,.0f} bp over 20 trading days."


def rates_decomposition(ind) -> str:
    d10, d2, tp = _v(ind, "ust_10y_chg20d"), _v(ind, "ust_2y_chg5d"), _v(ind, "term_prem_chg60d")
    r10 = _v(ind, "real_10y_chg20d")
    if d10 is None:
        return "Treasury data unavailable."
    parts = [f"10Y moved {d10 * 100:+.0f} bp over 20 trading days"]
    if r10 is not None:
        parts.append(f"of which the real-yield component moved {r10 * 100:+.0f} bp")
    if tp is not None:
        parts.append(f"the Kim-Wright term premium moved {tp * 100:+.0f} bp over 60 days")
    return ("; ".join(parts) + ". A rise led by term premium rather than the expected policy path is the "
            "more relevant signal for sovereign financing; term-premium models disagree, so treat this as indicative.")


YDG_TEXT = {
    "sovereign_confidence": "Rising yields, weaker dollar and rising gold - the pattern associated with sovereign-confidence concerns.",
    "yields_up_dollar_down": "Rising yields with a weaker dollar - possibly softer demand for dollar assets.",
    "tightening_or_growth": "Rising yields with a stronger dollar - consistent with tightening or stronger growth/inflation expectations.",
    "falling_yields_wider_credit": "Falling yields with wider credit spreads - consistent with growth fears or deleveraging.",
    "yields_down_dollar_up": "Falling yields with a stronger dollar - consistent with safe-haven demand.",
    "mixed": "No clear yield-dollar-gold pattern over 20 trading days.",
}
YDG_CAVEAT = ("Diagnostic only: the same pattern can come from hedging flows, relative policy "
              "expectations or commodity demand. Confirm with auctions, TIC flows and term premium.")


def build_payload(cfg: AppConfig, as_of: dt.date, ind: dict[str, IndicatorResult],
                  factors: dict[str, FactorScore], alerts: list[Alert], unevaluable: list[str],
                  scen: dict[str, ScenarioAssessment], watchlist: list[dict], sources: list[dict],
                  errors: list[str], synthetic: bool, price_source: str, previous: dict | None) -> dict:
    active = [a for a in alerts if not a.suppressed]
    # --- what changed
    changed = [f"ALERT ({a.severity}): {a.title}" for a in active]
    for f in factors.values():
        ref = f.previous_report_score
        if f.score is not None and ref is not None and f.score != ref:
            changed.append(f"{f.label} score {ref:+d} -> {f.score:+d}")
        elif f.direction in ("improving", "deteriorating"):
            changed.append(f"{f.label} {f.direction} over {cfg.settings.direction_lookback_days} trading days")
    for s in scen.values():
        if s.gained or s.lost:
            changed.append(f"Scenario {s.key[0]} ({s.title}): +{len(s.gained)} / -{len(s.lost)} evidence items")
    dirs = [f.direction for f in factors.values()]
    imp, det = dirs.count("improving"), dirs.count("deteriorating")
    overall = ("deteriorating" if det > imp else "improving" if imp > det else "mixed")
    critical = [w for f in factors.values() for w in f.warnings]
    if active:
        top = f"{active[0].title}: {active[0].why}"
    elif det:
        worst = min((f for f in factors.values() if f.raw is not None and f.prior_raw is not None),
                    key=lambda f: f.raw - f.prior_raw)
        top = f"{worst.label} deteriorated the most of the six factors."
    else:
        top = "No single dominant development this week."

    rot_state, rot_text = classify_rotation(ind)
    cr_state, cr_text = classify_credit(ind)
    ranked = sorted((s for s in scen.values()), key=lambda s: -s.balance)
    dominant = ranked[0] if ranked and ranked[0].balance > 0 else None
    contrarian = []
    if dominant:
        contrarian += [f"Directly contradicts it: {x}" for x in dominant.contradicting] or \
                      ["None of its configured contradicting conditions are currently met."]
        contrarian += [f"Cannot be checked yet (missing data): {x}" for x in dominant.unevaluable]
        for s in ranked[1:]:
            if s.supporting:
                contrarian.append(f"Competing reading - {s.title} (net {s.balance:+d}): " + "; ".join(s.supporting))
    exec_summary = {
        "changed": changed or ["No material changes against configured thresholds."],
        "overall": overall, "improving": imp, "deteriorating": det, "most_important": top,
        "critical_warnings": critical,
        "next_week": [f"{w['date']}: {w['release']}" for w in watchlist[:6]] or
                     ["Release calendar unavailable (requires FRED API)."],
    }
    return {
        "as_of": str(as_of), "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "synthetic": synthetic, "price_source": price_source,
        "previous_report": (previous or {}).get("as_of"),
        "executive_summary": exec_summary,
        "factors": {k: f.to_dict() for k, f in factors.items()},
        "alerts": [a.to_dict() for a in alerts], "unevaluable_alerts": unevaluable,
        "rotation": {"state": rot_state, "text": rot_text},
        "credit": {"state": cr_state, "text": cr_text},
        "rates_text": rates_decomposition(ind),
        "ydg": {"regime": _v(ind, "ydg_regime"), "text": YDG_TEXT.get(_v(ind, "ydg_regime"), "Unavailable."),
                "caveat": YDG_CAVEAT},
        "scenarios": {k: s.to_dict() for k, s in scen.items()},
        "dominant_scenario": dominant.title if dominant else None,
        "contrarian": contrarian or ["No scenario currently has net supporting evidence; no dominant narrative to challenge."],
        "watchlist": watchlist,
        "indicators": {k: {**r.to_dict(), "display": fmt(r)} for k, r in ind.items()},
        "sources": sources,
        "data_quality": {
            "unavailable": [r.id for r in ind.values() if r.value is None],
            "stale": [r.id for r in ind.values() if r.value is not None and r.stale],
            "ingest_errors": errors,
        },
    }
