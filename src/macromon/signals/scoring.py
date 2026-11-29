"""Transparent factor scoring on a -2..+2 scale. Scores are computed from configured bands
over indicator values - never assigned by an LLM. Each factor reports current level,
direction, freshness, confidence and any critical warnings separately (no single composite)."""
from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass, field

import pandas as pd

from ..config import AppConfig, Component, Factor
from ..indicators.engine import IndicatorResult

CONF_ORDER = ["low", "medium", "high"]
LABELS = {-2: "Material stress", -1: "Deteriorating", 0: "Neutral / mixed", 1: "Improving", 2: "Strong"}


def score_value(c: Component, v) -> int | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if c.map is not None:
        return c.map.get(str(v))
    for b in c.bands:
        if b.max is None or v < b.max:
            return b.score
    return None


def round_score(x: float) -> int:
    return int(max(-2, min(2, (abs(x) + 0.5) // 1 * (1 if x >= 0 else -1))))


@dataclass
class ComponentScore:
    indicator: str
    label: str
    value: object
    unit: str
    score: int | None
    prior_score: int | None
    method: str
    critical: bool
    stale: bool
    obs_date: str | None


@dataclass
class FactorScore:
    key: str
    label: str
    score: int | None
    raw: float | None
    prior_raw: float | None
    previous_report_score: int | None
    direction: str
    freshness: str
    confidence: str
    methods: dict
    warnings: list[str]
    note: str | None
    components: list[ComponentScore] = field(default_factory=list)

    @property
    def score_label(self):
        return LABELS.get(self.score, "Insufficient data")

    def to_dict(self):
        d = asdict(self)
        d["score_label"] = self.score_label
        return d


def score_factor(key: str, f: Factor, ind: dict[str, IndicatorResult], prior_date: dt.date,
                 previous: dict | None) -> FactorScore:
    comps = []
    for c in f.components:
        r = ind[c.indicator]
        comps.append(ComponentScore(c.indicator, r.label, r.value, r.unit, score_value(c, r.value),
                                    score_value(c, r.value_at(prior_date)) if r.value is not None else None,
                                    c.method, c.critical, r.stale, str(r.obs_date) if r.obs_date else None))
    have = [x for x in comps if x.score is not None]
    prior = [x.prior_score for x in comps if x.prior_score is not None]
    raw = sum(x.score for x in have) / len(have) if have else None
    prior_raw = sum(prior) / len(prior) if prior else None
    score = round_score(raw) if raw is not None else None

    if raw is None or prior_raw is None:
        direction = "n/a"
    elif raw - prior_raw >= 0.25:
        direction = "improving"
    elif raw - prior_raw <= -0.25:
        direction = "deteriorating"
    else:
        direction = "stable"

    total = len(comps)
    fresh = sum(1 for x in have if not x.stale)
    freshness = "no data" if not have else ("fresh" if fresh == len(have) else f"{len(have) - fresh} of {len(have)} stale")
    coverage = len(have) / total if total else 0
    if coverage < 0.5:
        conf = "low"
    elif coverage < 0.8 or fresh < len(have):
        conf = "medium"
    else:
        conf = "high"
    methods = {m: sum(1 for x in have if x.method == m) for m in ("heuristic", "percentile", "calibrated")}
    if methods["calibrated"] == 0:  # nothing backtested yet -> cap confidence
        conf = min(conf, "medium", key=CONF_ORDER.index)
    conf = min(conf, f.max_confidence, key=CONF_ORDER.index)

    warnings = [f"{x.label} at material-stress level" for x in have if x.critical and x.score == -2]
    prev = (previous or {}).get("factors", {}).get(key, {}).get("score")
    return FactorScore(key, f.label, score, raw, prior_raw, prev, direction, freshness, conf, methods,
                       warnings, f.note, comps)


def score_all(cfg: AppConfig, ind: dict[str, IndicatorResult], as_of: dt.date,
              previous: dict | None) -> dict[str, FactorScore]:
    prior_date = (pd.Timestamp(as_of) - pd.tseries.offsets.BDay(cfg.settings.direction_lookback_days)).date()
    return {k: score_factor(k, f, ind, prior_date, previous) for k, f in cfg.settings.factors.items()}
