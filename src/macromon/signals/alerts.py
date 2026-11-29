"""Event-driven alerts with severity, confirmation, cooldown and de-duplication."""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from ..config import AppConfig
from .expr import MissingValue, evaluate, names

SEV_RANK = {"warning": 1, "critical": 2}


@dataclass
class Alert:
    id: str
    title: str
    severity: str
    triggered_by: dict
    why: str
    confirmations: list[dict]
    next: str
    suppressed: bool = False
    suppress_reason: str | None = None

    def to_dict(self):
        return asdict(self)


def evaluate_alerts(cfg: AppConfig, values: dict, labels: dict, as_of: dt.date,
                    state_path: Path | None, update_state: bool = True) -> tuple[list[Alert], list[str]]:
    """Returns (alerts, unevaluable_rule_ids). Suppressed alerts are returned flagged so the
    weekly report can still list them; delivery skips them."""
    state = json.loads(state_path.read_text()) if state_path and state_path.exists() else {}
    update_state = update_state and state_path is not None
    alerts, unevaluable = [], []
    for rule in cfg.settings.alerts.rules:
        try:
            if not evaluate(rule.when, values):
                continue
            sev = "critical" if evaluate(rule.severity.get("critical", "False"), values) else "warning"
        except MissingValue:
            unevaluable.append(rule.id)
            continue
        trig = {n: values.get(n) for n in sorted(names(rule.when))}
        conf = [{"id": c, "label": labels.get(c, c), "value": values.get(c)} for c in rule.confirm]
        a = Alert(rule.id, rule.title, sev, trig, rule.why, conf, rule.next)
        last = state.get(rule.id)
        if last:
            days = (as_of - dt.date.fromisoformat(last["date"])).days
            if 0 <= days < cfg.settings.alerts.cooldown_days and SEV_RANK[sev] <= SEV_RANK[last["severity"]]:
                a.suppressed, a.suppress_reason = True, f"cooldown: fired {days}d ago at {last['severity']}"
        if not a.suppressed and update_state:
            state[rule.id] = {"date": as_of.isoformat(), "severity": sev}
        alerts.append(a)
    if update_state:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, indent=2))
    alerts.sort(key=lambda a: -SEV_RANK[a.severity])
    return alerts, unevaluable
