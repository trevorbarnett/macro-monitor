"""FRED ingestion (https://fred.stlouisfed.org/docs/api/fred/). Requires FRED_API_KEY (free).

Note: since April 2026 FRED serves only ~3 years of ICE BofA spread history (and some other
licensed series such as EIA spot prices). Percentile scoring windows are sized accordingly.
"""
from __future__ import annotations

import datetime as dt
import logging
import os

import pandas as pd

from ..config import AppConfig
from .base import CachedHttp

log = logging.getLogger(__name__)
API = "https://api.stlouisfed.org/fred"


class FredClient:
    def __init__(self, http: CachedHttp, api_key: str | None = None):
        self.http = http
        self.key = api_key or os.environ.get("FRED_API_KEY")
        if not self.key:
            raise RuntimeError("FRED_API_KEY is not set (free key: https://fred.stlouisfed.org/docs/api/api_key.html)")

    def _get(self, path: str, **params) -> dict:
        return self.http.get_json(f"{API}/{path}", {**params, "api_key": self.key, "file_type": "json"})

    def observations(self, series_id: str, start: dt.date) -> pd.DataFrame:
        js = self._get("series/observations", series_id=series_id, observation_start=start.isoformat())
        df = pd.DataFrame(js.get("observations", []))
        if df.empty:
            return df
        df["value"] = pd.to_numeric(df["value"].replace(".", None), errors="coerce")
        df = df.dropna(subset=["value"])
        df["date"] = pd.to_datetime(df["date"]).dt.date
        df["realtime_start"] = pd.to_datetime(df["realtime_start"]).dt.date
        return df[["date", "value", "realtime_start"]]

    def meta(self, series_id: str) -> dict:
        s = self._get("series", series_id=series_id)["seriess"][0]
        return {"title": s["title"], "units": s["units"], "frequency": s["frequency"],
                "last_updated": s["last_updated"], "observation_end": s["observation_end"]}

    def upcoming_release_dates(self, series_id: str, start: dt.date, days: int = 14) -> list[dict]:
        rel = self._get("series/release", series_id=series_id)["releases"][0]
        js = self._get("release/dates", release_id=rel["id"], realtime_start=start.isoformat(),
                       realtime_end=(start + dt.timedelta(days=days)).isoformat(),
                       include_release_dates_with_no_data="true", sort_order="asc")
        return [{"date": d["date"], "release": rel["name"], "link": rel.get("link")}
                for d in js.get("release_dates", []) if d["date"] >= start.isoformat()]


def ingest_fred(cfg: AppConfig, client: FredClient, ingested_at: dt.datetime) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Returns (observations, meta, errors). A failure on one series never aborts the run."""
    obs, meta, errors = [], [], []
    for sid, s in cfg.series.fred.items():
        try:
            df = client.observations(sid, cfg.settings.history_start)
            df["value"] = df["value"] * s.scale
            df["series_id"] = sid
            obs.append(df)
            meta.append({"series_id": sid, **client.meta(sid)})
        except Exception as e:  # noqa: BLE001 - record and continue
            log.warning("FRED %s failed: %s", sid, e)
            errors.append(f"fred:{sid}: {e}")
    o = pd.concat(obs, ignore_index=True) if obs else pd.DataFrame()
    if not o.empty:
        o["source"], o["ingested_at"], o["is_synthetic"] = "fred", ingested_at, False
    m = pd.DataFrame(meta)
    if not m.empty:
        m["source"], m["ingested_at"] = "fred", ingested_at
    return o, m, errors
