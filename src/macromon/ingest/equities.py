"""Equity / ETF prices. Provider interface so Yahoo can be swapped for Tiingo, Polygon, etc.

`adj_close` must be adjusted for splits and dividends (total-return basis); returns are always
computed from it. `close` is kept for reference.
"""
from __future__ import annotations

import datetime as dt
import logging
from typing import Protocol

import pandas as pd

log = logging.getLogger(__name__)


class PriceProvider(Protocol):
    name: str

    def history(self, tickers: list[str], start: dt.date, end: dt.date) -> pd.DataFrame:
        """Long frame: ticker, date, close, adj_close, volume."""


class YahooProvider:
    """yfinance - free, unofficial Yahoo endpoint. Personal/research use per Yahoo's terms;
    may break without notice. Use a licensed provider for anything beyond personal research."""

    name = "yahoo"

    def history(self, tickers, start, end, _retry: bool = True):
        import tempfile

        import yfinance as yf

        # yfinance keeps a SQLite timezone cache; with threaded downloads it can fail with
        # "database is locked" and silently drop tickers. Use a private cache and no threads,
        # then retry anything still missing one ticker at a time.
        yf.set_tz_cache_location(tempfile.mkdtemp(prefix="yf-tz-"))
        raw = yf.download(tickers, start=start.isoformat(), end=(end + dt.timedelta(days=1)).isoformat(),
                          auto_adjust=False, actions=False, group_by="ticker", progress=False, threads=False)
        frames = []
        for t in tickers:
            try:
                sub = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
                sub = sub.dropna(subset=["Adj Close"])
            except KeyError:
                log.warning("no data for %s", t)
                continue
            frames.append(pd.DataFrame({
                "ticker": t, "date": sub.index.date, "close": sub["Close"].values,
                "adj_close": sub["Adj Close"].values, "volume": sub["Volume"].values}))
        out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        missing = [t for t in tickers if out.empty or t not in set(out["ticker"])]
        if missing and _retry:
            log.warning("retrying tickers individually: %s", missing)
            retried = [self.history([t], start, end, _retry=False) for t in missing]
            out = pd.concat([out, *[r for r in retried if not r.empty]], ignore_index=True)
        return out


def ingest_prices(provider: PriceProvider, tickers: list[str], start: dt.date, end: dt.date,
                  ingested_at: dt.datetime) -> tuple[pd.DataFrame, list[str]]:
    errors = []
    try:
        df = provider.history(tickers, start, end)
    except Exception as e:  # noqa: BLE001
        return pd.DataFrame(), [f"prices:{provider.name}: {e}"]
    got = set(df["ticker"]) if not df.empty else set()
    errors += [f"prices:{t}: no data" for t in tickers if t not in got]
    if not df.empty:
        df["source"], df["ingested_at"], df["is_synthetic"] = provider.name, ingested_at, False
    return df, errors
