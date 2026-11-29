"""Deterministic ILLUSTRATIVE data for demos and tests. Never mixed with live data:
rows carry is_synthetic=True, demo runs use a separate store, and reports built from it carry
a banner. Levels are plausible but invented; shocks are engineered so the demo exercises
alerts, regime classification and scenario evidence.
"""
from __future__ import annotations

import datetime as dt
import zlib

import numpy as np
import pandas as pd

from ..config import AppConfig

# daily series: (start/mean level, daily sigma, mean-reversion kappa, [(days_from_end, total_shock)])
DAILY = {
    "BAMLH0A0HYM2": (320, 4.0, 0.02, [(20, 15), (5, 55)]),
    "BAMLC0A0CM": (85, 1.0, 0.02, [(10, 8)]),
    "BAMLC0A4CBBB": (108, 1.3, 0.02, [(10, 12)]),
    "VIXCLS": (16, 1.0, 0.08, [(5, 6)]),
    "DGS3MO": (3.90, 0.01, 0.05, []),
    "DGS2": (3.55, 0.03, 0.02, [(5, 0.04)]),
    "DGS5": (3.75, 0.035, 0.02, [(5, 0.12)]),
    "DGS10": (4.35, 0.04, 0.02, [(20, 0.05), (5, 0.22)]),
    "DGS30": (4.95, 0.04, 0.02, [(20, 0.35)]),
    "DFII10": (1.95, 0.03, 0.02, [(5, 0.12)]),
    "T10YIE": (2.38, 0.015, 0.03, [(5, 0.08)]),
    "T5YIFR": (2.42, 0.015, 0.03, [(10, 0.06)]),
    "THREEFYTP10": (0.75, 0.02, 0.01, [(60, 0.30)]),
    "DFF": (3.88, 0.002, 0.2, []),
    "DTWEXBGS": (121.0, 0.30, 0.01, [(5, -1.8)]),
    "DCOILBRENTEU": (68.0, 1.0, 0.02, [(5, 3.0)]),
    "DHHNGSP": (3.6, 0.08, 0.03, []),
}
WEEKLY = {"NFCI": (-0.45, 0.02, 0.05, [(4, 0.12)]), "WALCL": (6_550_000, 8_000, 0.02, [])}
MONTHLY_GROWTH = {  # index series: (start level, annual growth %, recent 3m annualized %)
    "CPIAUCSL": (240.0, 2.9, 3.1), "CPILFESL": (245.0, 3.0, 3.3), "PCEPI": (110.0, 2.6, 2.8),
    "PCEPILFE": (112.0, 2.8, 3.0), "CES0500000003": (26.0, 3.8, 3.6),
}
QUARTERLY_GROWTH = {
    "OPHNFB": (105.0, 2.1), "ULCNFB": (110.0, 2.4), "GDPC1": (19000.0, 2.0),
    "Y001RC1Q027SBEA": (900.0, 6.5), "A091RC1Q027SBEA": (430.0, 9.5), "FGRECPT": (3300.0, 5.0),
}
PRICES = {  # ticker: (start, annual drift, annual vol, [(days_from_end, total_return)])
    "NVDA": (20, 0.45, 0.50, [(21, -0.12)]), "AMD": (20, 0.30, 0.50, [(21, -0.14)]),
    "AVGO": (30, 0.35, 0.40, [(21, -0.10)]), "TSM": (30, 0.20, 0.35, [(21, -0.09)]),
    "ASML": (100, 0.18, 0.35, [(21, -0.11)]),
    "VRT": (10, 0.40, 0.55, [(21, -0.08)]), "ETN": (60, 0.15, 0.25, [(21, -0.04)]),
    "GEV": (150, 0.50, 0.45, [(21, -0.07)]),
    "MSFT": (45, 0.18, 0.25, [(21, -0.03)]), "AMZN": (300, 0.15, 0.30, [(21, -0.04)]),
    "GOOGL": (500, 0.15, 0.28, [(21, -0.02)]), "META": (80, 0.20, 0.35, [(21, -0.05)]),
    "ORCL": (40, 0.15, 0.35, [(21, -0.09)]),
    "CRM": (60, 0.12, 0.32, [(21, -0.03)]), "NOW": (80, 0.20, 0.35, [(21, -0.02)]),
    "ADBE": (75, 0.12, 0.30, [(21, -0.05)]), "PLTR": (9, 0.45, 0.60, [(21, -0.06)]),
    "SNOW": (240, 0.00, 0.50, [(21, -0.04)]),
    "SPY": (200, 0.11, 0.16, [(5, -0.025)]), "RSP": (75, 0.08, 0.17, [(5, -0.02)]),
    "EFA": (60, 0.05, 0.16, []), "EEM": (40, 0.03, 0.20, []),
    "GLD": (115, 0.08, 0.14, [(20, 0.03), (5, 0.035)]), "UUP": (25, 0.0, 0.07, [(5, -0.013)]),
}


def _rng(key: str) -> np.random.Generator:
    return np.random.default_rng(zlib.crc32(key.encode()))


def _ramp(n: int, shocks: list[tuple[int, float]]) -> np.ndarray:
    out = np.zeros(n)
    for days, total in shocks:
        days = min(days, n)
        out[n - days:] += np.linspace(total / days, total, days)
    return out


def _ou(key, dates, mu, sigma, kappa, shocks):
    r, x = _rng(key), np.empty(len(dates))
    x[0] = mu
    for i in range(1, len(dates)):
        x[i] = x[i - 1] + kappa * (mu - x[i - 1]) + sigma * r.standard_normal()
    return x + _ramp(len(dates), shocks)


def generate(cfg: AppConfig, start: dt.date, as_of: dt.date, ingested_at: dt.datetime):
    bdays = pd.bdate_range(start, as_of)
    obs: list[pd.DataFrame] = []

    def add(sid, dates, values):
        obs.append(pd.DataFrame({"series_id": sid, "date": pd.DatetimeIndex(dates).date, "value": values}))

    for sid, (mu, s, k, sh) in DAILY.items():
        add(sid, bdays, _ou(sid, bdays, mu, s, k, sh))
    d = {o.series_id.iat[0]: o.value.values for o in obs}
    add("T10Y2Y", bdays, d["DGS10"] - d["DGS2"])
    add("T10Y3M", bdays, d["DGS10"] - d["DGS3MO"])
    add("DCOILWTICO", bdays, d["DCOILBRENTEU"] - 3.5)

    weeks = pd.date_range(start, as_of, freq="W-WED")
    for sid, (mu, s, k, sh) in WEEKLY.items():
        add(sid, weeks, _ou(sid, weeks, mu, s, k, sh))

    months = pd.date_range(start, as_of, freq="MS")
    months = months[months + pd.Timedelta(days=45) <= pd.Timestamp(as_of)]
    for sid, (lvl, g, recent) in MONTHLY_GROWTH.items():
        r = _rng(sid)
        m = np.full(len(months), g / 12 / 100) + r.normal(0, 0.0012, len(months))
        m[-3:] = recent / 12 / 100
        add(sid, months, lvl * np.cumprod(1 + m))
    r = _rng("MTS")
    add("MTSDS133FMS", months, -160_000 + r.normal(0, 60_000, len(months)))

    quarters = pd.date_range(start, as_of, freq="QS")
    quarters = quarters[quarters + pd.Timedelta(days=120) <= pd.Timestamp(as_of)]
    for sid, (lvl, g) in QUARTERLY_GROWTH.items():
        r = _rng(sid)
        q = np.full(len(quarters), g / 4 / 100) + r.normal(0, 0.003, len(quarters))
        add(sid, quarters, lvl * np.cumprod(1 + q))
    add("GFDEGDQ188S", quarters, np.linspace(101, 123, len(quarters)) + _rng("debt").normal(0, 0.4, len(quarters)))
    add("DRTSCILM", quarters, _ou("sloos", quarters, 5, 4, 0.3, []))

    o = pd.concat(obs, ignore_index=True)
    o = o[o.series_id.isin(cfg.series.fred)]
    o["source"], o["realtime_start"], o["ingested_at"], o["is_synthetic"] = "fred", as_of, ingested_at, True

    px = []
    for t, (p0, mu, vol, sh) in PRICES.items():
        r = _rng(t)
        dret = r.normal(mu / 252, vol / np.sqrt(252), len(bdays))
        for days, total in sh:
            dret[-days:] += np.log1p(total) / days
        path = p0 * np.exp(np.cumsum(dret))
        px.append(pd.DataFrame({"ticker": t, "date": bdays.date, "close": path, "adj_close": path,
                                "volume": 1e6}))
    p = pd.concat(px, ignore_index=True)
    # point-in-time listings: drop rows before a member's start date
    starts = {m.ticker: m.start for b in cfg.universe.baskets.values() for m in b.members}
    p = p[[d >= starts.get(t, start) for t, d in zip(p.ticker, p.date)]]
    p["source"], p["ingested_at"], p["is_synthetic"] = "synthetic", ingested_at, True
    meta = pd.DataFrame([{"source": "fred", "series_id": s, "title": c.name, "units": c.unit,
                          "frequency": c.freq, "last_updated": "synthetic", "observation_end": str(as_of),
                          "ingested_at": ingested_at} for s, c in cfg.series.fred.items()])
    return o, p, meta
