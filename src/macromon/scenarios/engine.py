"""Scenario evidence tracking. No probabilities: each scenario lists evidence present,
contradicting evidence present, evidence that could not be evaluated, and changes since the
previous report."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from ..config import AppConfig
from ..signals.expr import MissingValue, evaluate


@dataclass
class ScenarioAssessment:
    key: str
    title: str
    supporting: list[str]
    contradicting: list[str]
    unevaluable: list[str]
    total_rules: int
    balance: int
    prior_balance: int | None
    gained: list[str]
    lost: list[str]
    leading_indicators: list[str]
    catalysts: list[str]
    invalidation: str
    data_quality: str

    def to_dict(self):
        return asdict(self)


def assess(cfg: AppConfig, values: dict, previous: dict | None) -> dict[str, ScenarioAssessment]:
    out = {}
    prev_all = (previous or {}).get("scenarios", {})
    for k, s in cfg.scenarios.items():
        sup, con, une = [], [], []
        for rules, bucket in ((s.supports, sup), (s.contradicts, con)):
            for r in rules:
                try:
                    if evaluate(r.when, values):
                        bucket.append(r.text)
                except MissingValue:
                    une.append(r.text)
        prev = prev_all.get(k)
        prev_items = set(prev["supporting"]) | {"(against) " + x for x in prev["contradicting"]} if prev else set()
        now_items = set(sup) | {"(against) " + x for x in con}
        total = len(s.supports) + len(s.contradicts)
        evaluable = total - len(une)
        dq = "good" if evaluable == total else ("partial" if evaluable >= total / 2 else "poor")
        out[k] = ScenarioAssessment(
            k, s.title, sup, con, une, total, len(sup) - len(con),
            prev["balance"] if prev else None,
            sorted(now_items - prev_items) if prev else [], sorted(prev_items - now_items) if prev else [],
            s.leading_indicators, s.catalysts, s.invalidation, f"{dq} ({evaluable}/{total} rules evaluable)")
    return out
