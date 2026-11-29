import datetime as dt

import numpy as np
import pandas as pd
import pytest

from macromon.config import Band, Component, IndicatorDef, Member, load_config
from macromon.indicators.engine import apply_transform, basket_index, classify_ydg
from macromon.signals.scoring import round_score, score_value


def s(vals, start="2026-01-01", freq="B"):
    return pd.Series(vals, index=pd.date_range(start, periods=len(vals), freq=freq), dtype=float)


def d(**kw):
    return IndicatorDef(unit="x", label="x", input="fred:X", **kw)


def test_diff_and_pct_change():
    x = s([100, 101, 103, 106, 110, 115])
    assert apply_transform(x, d(transform="diff", window=5)).iloc[-1] == 15
    assert apply_transform(x, d(transform="pct_change", window=2)).iloc[-1] == pytest.approx((115 / 106 - 1) * 100)


def test_annualized_change():
    x = s([100, 101, 102, 103], freq="MS")
    got = apply_transform(x, d(transform="ann_change", window=3, periods_per_year=12)).iloc[-1]
    assert got == pytest.approx(((103 / 100) ** 4 - 1) * 100)


def test_drawdown_and_pctrank():
    x = s([100, 120, 90, 110])
    assert apply_transform(x, d(transform="drawdown", window=252)).iloc[-1] == pytest.approx((110 / 120 - 1) * 100)
    y = s(list(range(1, 41)))
    assert apply_transform(y, d(transform="pctrank", window=40)).iloc[-1] == 100


def test_realized_vol_constant_returns_is_zero():
    x = s(100 * np.cumprod(np.full(30, 1.01)))
    assert apply_transform(x, d(transform="vol", window=21)).iloc[-1] == pytest.approx(0, abs=1e-9)


def test_basket_equal_weight_respects_membership():
    idx = pd.date_range("2026-01-01", periods=4, freq="B")
    a = pd.Series([100, 110, 110, 110], index=idx, dtype=float)   # +10% on day 2
    b = pd.Series([100, 100, 120, 120], index=idx, dtype=float)   # +20% on day 3
    # B joins the basket only from day 3 -> day-2 return is A alone (10%), day-3 is mean(0, 20%) = 10%
    members = [Member(ticker="A", start=dt.date(2025, 1, 1)), Member(ticker="B", start=idx[2].date())]
    out = basket_index(members, {"A": a, "B": b})
    assert out.iloc[0] == pytest.approx(110)
    assert out.iloc[1] == pytest.approx(121)


def test_basket_member_removal_has_no_lookahead():
    idx = pd.date_range("2026-01-01", periods=3, freq="B")
    a = pd.Series([100, 100, 100], index=idx, dtype=float)
    b = pd.Series([100, 50, 25], index=idx, dtype=float)
    members = [Member(ticker="A", start=dt.date(2025, 1, 1)),
               Member(ticker="B", start=dt.date(2025, 1, 1), end=idx[2].date())]
    out = basket_index(members, {"A": a, "B": b})
    assert out.iloc[0] == pytest.approx(75)   # day 2: mean(0, -50%)
    assert out.iloc[1] == pytest.approx(75)   # day 3: B removed, A flat


def test_band_scoring_and_rounding():
    c = Component(indicator="hy_oas", method="heuristic", bands=[
        Band(max=350, score=1), Band(max=550, score=0), Band(max=750, score=-1), Band(max=None, score=-2)])
    assert [score_value(c, v) for v in (300, 350, 549, 700, 900)] == [1, 0, 0, -1, -2]
    assert score_value(c, None) is None
    assert round_score(0.5) == 1 and round_score(-0.5) == -1 and round_score(0.49) == 0 and round_score(-3) == -2


def test_map_scoring():
    c = Component(indicator="ydg_regime", method="heuristic", map={"sovereign_confidence": -2, "mixed": 0})
    assert score_value(c, "sovereign_confidence") == -2


@pytest.mark.parametrize("dy,dd,dg,dc,expected", [
    (0.3, -2, 3, 0, "sovereign_confidence"), (0.3, -2, 0, 0, "yields_up_dollar_down"),
    (0.3, 2, 0, 0, "tightening_or_growth"), (-0.3, 0, 0, 40, "falling_yields_wider_credit"),
    (-0.3, 2, 0, 0, "yields_down_dollar_up"), (0.05, 0, 0, 0, "mixed")])
def test_yield_dollar_gold_classifier(dy, dd, dg, dc, expected):
    th = {"yield_move_pct": 0.15, "dollar_move_pct": 1.0, "gold_move_pct": 2.0}
    assert classify_ydg(dy, dd, dg, dc, th) == expected


def test_config_loads_and_cross_validates():
    cfg = load_config()
    assert "corporate_credit" in cfg.settings.factors
    assert cfg.universe.baskets["model_providers"].members == []


def test_change_view_units_and_zscores():
    import datetime as dt
    from macromon.indicators.engine import IndicatorResult
    from macromon.report.changes import change_mode, indicator_changes
    cfg = load_config()
    idx = pd.bdate_range("2024-01-01", "2026-11-27")
    rng = np.random.default_rng(0)
    mk = lambda k, unit, vals: IndicatorResult(k, k, unit, float(vals[-1]), idx[-1].date(), 0, False, [], "level",
                                                pd.Series(vals, index=idx))
    hy = 300 + np.cumsum(rng.normal(0, 3, len(idx)))
    ten = 4 + np.cumsum(rng.normal(0, 0.03, len(idx)))
    ind = {k: mk(k, "x", np.ones(len(idx))) for k in cfg.indicators}
    ind["hy_oas"], ind["ust_10y"] = mk("hy_oas", "bps", hy), mk("ust_10y", "pct", ten)
    assert change_mode(cfg, ind["hy_oas"]) == "bp_native" and change_mode(cfg, ind["ust_10y"]) == "bp"
    rows = {r["id"]: r for r in indicator_changes(cfg, ind, dt.date(2026, 11, 27))}
    wk = pd.Timestamp("2026-11-20")
    assert rows["hy_oas"]["1w"]["delta"] == pytest.approx(hy[-1] - hy[idx <= wk][-1], abs=1e-3)
    assert rows["ust_10y"]["1w"]["delta"] == pytest.approx((ten[-1] - ten[idx <= wk][-1]) * 100, abs=1e-3)
    assert rows["hy_oas"]["1w"]["z"] is not None
