"""Orchestration: ingest -> panel -> indicators -> scores -> alerts/scenarios -> report."""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

import markdown
import pandas as pd

from .config import ROOT, AppConfig, load_config
from .delivery import email
from .indicators.engine import compute_all, load_panel
from .narrative.base import get_narrator
from .report.build import build_payload
from .report.changes import build_changes
from .report.render import basket_table, render_daily, render_weekly
from .scenarios.engine import assess
from .signals.alerts import evaluate_alerts
from .signals.scoring import score_all, score_value
from .storage import Store

log = logging.getLogger(__name__)


@dataclass
class Paths:
    data: Path
    reports: Path

    @property
    def store(self):
        return Store(self.data / "store")

    @property
    def state(self):
        p = self.data / "state"
        p.mkdir(parents=True, exist_ok=True)
        return p


def get_paths(demo: bool) -> Paths:
    mode = "demo" if demo else "live"
    return Paths(Path(os.environ.get("MACROMON_DATA", ROOT / "data")) / mode,
                 Path(os.environ.get("MACROMON_REPORTS", ROOT / "reports")) / mode)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)


# ------------------------------------------------------------------ ingest
def ingest(cfg: AppConfig, paths: Paths, as_of: dt.date, demo: bool) -> list[str]:
    ts, store, errors = _now(), paths.store, []
    batch = ts.strftime("%Y%m%dT%H%M%S")
    if demo:
        from .ingest.synthetic import generate
        o, p, m = generate(cfg, cfg.settings.history_start, as_of, ts)
        store.append("observations", o, batch)
        store.append("prices", p, batch)
        store.append("series_meta", m, batch)
    else:
        from .ingest.base import CachedHttp
        from .ingest.equities import YahooProvider, ingest_prices
        from .ingest.fred import FredClient, ingest_fred
        http = CachedHttp(paths.data / "cache")
        try:
            o, m, e = ingest_fred(cfg, FredClient(http), ts)
            n = store.append_changes("observations", o, batch, ["value"])
            store.append_changes("series_meta", m, batch, ["last_updated"])
            log.info("FRED: %d new or revised observations", n)
            errors += e
        except RuntimeError as e:
            errors.append(str(e))
        p, e = ingest_prices(YahooProvider(), cfg.universe.all_tickers(), cfg.settings.history_start, as_of, ts)
        n = store.append_changes("prices", p, batch, ["adj_close", "close"])
        log.info("prices: %d new or revised rows (adjusted history changes after dividends/splits)", n)
        errors += e
    (paths.state / "last_ingest.json").write_text(json.dumps({"at": ts.isoformat(), "errors": errors}, indent=2))
    return errors


def _last_errors(paths: Paths) -> list[str]:
    f = paths.state / "last_ingest.json"
    return json.loads(f.read_text())["errors"] if f.exists() else ["no ingest has run"]


def _previous(paths: Paths, as_of: dt.date) -> dict | None:
    files = sorted(f for f in (paths.reports / "weekly").glob("*.json") if f.stem < as_of.isoformat())
    return json.loads(files[-1].read_text()) if files else None


def _watchlist(cfg: AppConfig, paths: Paths, as_of: dt.date, demo: bool) -> list[dict]:
    if demo or not os.environ.get("FRED_API_KEY"):
        return []
    from .ingest.base import CachedHttp
    from .ingest.fred import FredClient
    client, seen, out = FredClient(CachedHttp(paths.data / "cache", ttl_seconds=12 * 3600)), set(), []
    for sid in cfg.series.watchlist_release_series:
        try:
            for r in client.upcoming_release_dates(sid, as_of + dt.timedelta(days=1)):
                if (r["date"], r["release"]) not in seen:
                    seen.add((r["date"], r["release"]))
                    out.append(r)
        except Exception as e:  # noqa: BLE001
            log.warning("release calendar %s: %s", sid, e)
    return sorted(out, key=lambda r: r["date"])


def _sources(cfg: AppConfig, store: Store, panel) -> list[dict]:
    meta = store.latest("series_meta")
    meta = {r.series_id: r for r in meta.itertuples()} if not meta.empty else {}
    used = sorted({d.ref for d in cfg.indicators.values() if d.source == "fred"} |
                  {"A091RC1Q027SBEA", "FGRECPT", "MTSDS133FMS", "DGS10", "BAMLH0A0HYM2"})
    out = []
    for sid in used:
        s = panel.fred.get(sid)
        out.append({"id": sid, "name": cfg.series.fred[sid].name, "url": f"https://fred.stlouisfed.org/series/{sid}",
                    "last_obs": str(s.index[-1].date()) if s is not None and len(s) else "unavailable",
                    "last_updated": getattr(meta.get(sid), "last_updated", "unknown")})
    return out


# ------------------------------------------------------------------ compute
def compute(cfg, paths, as_of, as_of_ingest=None):
    panel = load_panel(cfg, paths.store, as_of, as_of_ingest)
    ind = compute_all(cfg, panel)
    previous = _previous(paths, as_of)
    factors = score_all(cfg, ind, as_of, previous)
    values = {k: r.value for k, r in ind.items()}
    values["factors_deteriorating"] = sum(f.direction == "deteriorating" for f in factors.values())
    labels = {k: r.label for k, r in ind.items()}
    return panel, ind, previous, factors, values, labels


def run_weekly(as_of: dt.date, demo: bool = False, do_ingest: bool = True, deliver: bool = False) -> dict[str, Path]:
    cfg, paths = load_config(), get_paths(demo)
    errors = ingest(cfg, paths, as_of, demo) if do_ingest else _last_errors(paths)
    panel, ind, previous, factors, values, labels = compute(cfg, paths, as_of)
    alerts, unevaluable = evaluate_alerts(cfg, values, labels, as_of, state_path=None)
    scen = assess(cfg, values, previous)
    changes = build_changes(cfg, ind, panel, scen)
    payload = build_payload(cfg, as_of, ind, factors, alerts, unevaluable, scen,
                            _watchlist(cfg, paths, as_of, demo), _sources(cfg, paths.store, panel),
                            errors, panel.synthetic, panel.price_source, previous)
    payload["changes"] = changes
    md, html = render_weekly(payload, basket_table(cfg, panel), ind, get_narrator(cfg.settings.narrative))
    out = paths.reports / "weekly"
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    for ext, content in (("md", md), ("html", html), ("json", json.dumps(payload, indent=2, default=str))):
        f = out / f"{as_of}.{ext}"
        f.write_text(content)
        files[ext] = f
    if deliver:
        tag = " [ILLUSTRATIVE]" if panel.synthetic else ""
        email.send(f"Weekly macro monitor — {as_of}{tag}", html, md)
    return files


def run_daily(as_of: dt.date, demo: bool = False, do_ingest: bool = True, deliver: bool = False) -> Path | None:
    cfg, paths = load_config(), get_paths(demo)
    if do_ingest:
        ingest(cfg, paths, as_of, demo)
    panel, ind, previous, factors, values, labels = compute(cfg, paths, as_of)
    alerts, _ = evaluate_alerts(cfg, values, labels, as_of, paths.state / "alerts.json")
    active = [a for a in alerts if not a.suppressed]
    moves = []
    for k, th in cfg.settings.daily_digest["notable_moves"].items():
        r = ind.get(k)
        if r is not None and isinstance(r.value, (int, float)) and abs(r.value) >= th and not r.stale:
            from .report.build import fmt  # noqa: PLC0415
            moves.append((r.label, fmt(r)))
    if not active and not moves:
        return None
    from .report.build import fmt
    labels["factors_deteriorating"] = "Factors deteriorating:"
    md = render_daily(as_of, active, moves, panel.synthetic, {k: fmt(r) for k, r in ind.items()}, labels)
    out = paths.reports / "daily"
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"{as_of}.md"
    f.write_text(md)
    if deliver and active:
        email.send(f"Macro alert — {as_of}: {active[0].title}", markdown.markdown(md), md)
    return f


def score_history(start: dt.date, end: dt.date, demo: bool = False) -> pd.DataFrame:
    """Month-end factor scores over history, for backtesting the scoring rules.
    Caveat: uses currently revised data (not vintages) - look-ahead in revised macro series."""
    cfg, paths = load_config(), get_paths(demo)
    panel = load_panel(cfg, paths.store, end)
    ind = compute_all(cfg, panel)
    rows = []
    for d in pd.date_range(start, end, freq="BME"):
        row = {"date": d.date()}
        for k, f in cfg.settings.factors.items():
            sc = [score_value(c, ind[c.indicator].value_at(d.date())) for c in f.components]
            sc = [s for s in sc if s is not None]
            row[k] = round(sum(sc) / len(sc), 2) if sc else None
        rows.append(row)
    return pd.DataFrame(rows)
