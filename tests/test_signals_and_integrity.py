import datetime as dt
import json

import pandas as pd
import pytest

from macromon.config import load_config
from macromon.narrative.base import unsupported_numbers
from macromon.signals.alerts import evaluate_alerts
from macromon.signals.expr import MissingValue, evaluate
from macromon.storage import Store


def test_expr_evaluator():
    assert evaluate("a > 1 and b < -2", {"a": 2, "b": -3})
    assert evaluate("r == 'mixed' or x >= 5", {"r": "mixed", "x": 0})
    with pytest.raises(MissingValue):
        evaluate("a > 1", {"a": None})


@pytest.mark.parametrize("bad", ["__import__('os')", "a.b > 1", "[1][0] > 0", "f(1) > 0"])
def test_expr_rejects_code(bad):
    with pytest.raises((ValueError, MissingValue, SyntaxError)):
        evaluate(bad, {"a": 1, "f": print})


def test_alert_cooldown_and_escalation(tmp_path):
    cfg = load_config()
    state = tmp_path / "alerts.json"
    vals = {"hy_oas_chg5d": 60}
    d0 = dt.date(2026, 11, 2)
    a1, _ = evaluate_alerts(cfg, vals, {}, d0, state)
    hy = [a for a in a1 if a.id == "hy_widening_5d"][0]
    assert hy.severity == "warning" and not hy.suppressed
    a2, _ = evaluate_alerts(cfg, vals, {}, d0 + dt.timedelta(days=2), state)
    assert [a for a in a2 if a.id == "hy_widening_5d"][0].suppressed
    a3, _ = evaluate_alerts(cfg, {"hy_oas_chg5d": 120}, {}, d0 + dt.timedelta(days=3), state)
    esc = [a for a in a3 if a.id == "hy_widening_5d"][0]
    assert esc.severity == "critical" and not esc.suppressed       # escalation breaks cooldown
    a4, _ = evaluate_alerts(cfg, vals, {}, d0 + dt.timedelta(days=10), state)
    assert not [a for a in a4 if a.id == "hy_widening_5d"][0].suppressed


def test_alert_missing_data_is_reported_not_fired(tmp_path):
    alerts, unevaluable = evaluate_alerts(load_config(), {}, {}, dt.date(2026, 1, 5), None)
    assert alerts == [] and "hy_widening_5d" in unevaluable


def test_llm_number_guard():
    payload = {"hy_oas": 405.2381, "chg": 0.3112}
    assert unsupported_numbers("HY OAS rose to 405 bp, a 31 bp move.", payload) == []
    assert unsupported_numbers("HY OAS rose to 455 bp.", payload) == [455.0]


def test_store_point_in_time(tmp_path):
    st = Store(tmp_path)
    row = lambda v, ts: pd.DataFrame([{"source": "fred", "series_id": "X", "date": dt.date(2026, 1, 1), "value": v,
                                       "realtime_start": dt.date(2026, 1, 2), "ingested_at": ts, "is_synthetic": False}])
    st.append("observations", row(1.0, dt.datetime(2026, 1, 2)), "b1")
    st.append("observations", row(2.0, dt.datetime(2026, 2, 2)), "b2")   # later revision
    assert st.latest("observations")["value"].iat[0] == 2.0
    assert st.latest("observations", dt.datetime(2026, 1, 15))["value"].iat[0] == 1.0


def test_end_to_end_demo(tmp_path, monkeypatch):
    monkeypatch.setenv("MACROMON_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("MACROMON_REPORTS", str(tmp_path / "reports"))
    from macromon import pipeline
    cfg = load_config()
    as_of = dt.date(2026, 11, 27)
    pipeline.ingest(cfg, pipeline.get_paths(True), as_of, demo=True)
    pipeline.run_weekly(dt.date(2026, 11, 20), demo=True, do_ingest=False)
    files = pipeline.run_weekly(as_of, demo=True, do_ingest=False)
    md = files["md"].read_text()
    assert "ILLUSTRATIVE DATA" in md and "ILLUSTRATIVE" in files["html"].read_text()
    for h in ["1. Executive summary", "2. Macro regime scorecard", "7. Scenario assessment", "10. Sources"]:
        assert h in md
    payload = json.loads(files["json"].read_text())
    assert payload["previous_report"] == "2026-11-20"
    assert all(-2 <= f["score"] <= 2 for f in payload["factors"].values() if f["score"] is not None)
    assert payload["factors"]["ai_financing"]["score"] is None          # no fabricated score without data
    # deterministic: re-running yields identical numbers
    again = json.loads(pipeline.run_weekly(as_of, demo=True, do_ingest=False)["json"].read_text())
    strip = lambda p: {k: v for k, v in p.items() if k != "generated_at"}
    assert strip(again) == strip(payload)


def test_append_changes_only_stores_new_or_revised(tmp_path):
    st = Store(tmp_path)
    mk = lambda vals, ts: pd.DataFrame([{"source": "fred", "series_id": "X", "date": dt.date(2026, 1, i + 1),
                                         "value": v, "realtime_start": dt.date(2026, 2, 1), "ingested_at": ts,
                                         "is_synthetic": False} for i, v in enumerate(vals)])
    assert st.append_changes("observations", mk([1.0, 2.0], dt.datetime(2026, 2, 1)), "b1", ["value"]) == 2
    assert st.append_changes("observations", mk([1.0, 2.5, 3.0], dt.datetime(2026, 2, 2)), "b2", ["value"]) == 2
    assert list(st.latest("observations")["value"]) == [1.0, 2.5, 3.0]


def test_partial_email_config_fails_loudly(monkeypatch):
    from macromon.delivery import email
    for k in email.REQUIRED:
        monkeypatch.delenv(k, raising=False)
    assert email.send("s", "<p>x</p>", "x") is False
    for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setenv(k, "x")
    with pytest.raises(RuntimeError, match="REPORT_EMAIL_TO"):
        email.send("s", "<p>x</p>", "x")
