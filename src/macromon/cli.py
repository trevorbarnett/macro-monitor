"""Command line: macromon {ingest,daily,weekly,score-history,registry} [--demo] [--as-of DATE]"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys

import pandas as pd


def last_business_day(d: dt.date) -> dt.date:
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def main(argv=None):
    ap = argparse.ArgumentParser(prog="macromon")
    ap.add_argument("command", choices=["ingest", "daily", "weekly", "score-history", "registry"])
    ap.add_argument("--demo", action="store_true", help="use the deterministic ILLUSTRATIVE dataset")
    ap.add_argument("--as-of", type=dt.date.fromisoformat, default=None)
    ap.add_argument("--no-ingest", action="store_true", help="reuse stored data")
    ap.add_argument("--deliver", action="store_true", help="email if SMTP is configured")
    ap.add_argument("--start", type=dt.date.fromisoformat, default=dt.date(2018, 1, 1))
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    as_of = a.as_of or last_business_day(dt.date.today())

    from . import pipeline
    from .config import load_config

    if a.command == "ingest":
        errs = pipeline.ingest(load_config(), pipeline.get_paths(a.demo), as_of, a.demo)
        print("\n".join(errs) or "ingest ok")
    elif a.command == "weekly":
        files = pipeline.run_weekly(as_of, a.demo, not a.no_ingest, a.deliver)
        print("\n".join(str(f) for f in files.values()))
    elif a.command == "daily":
        f = pipeline.run_daily(as_of, a.demo, not a.no_ingest, a.deliver)
        print(f or "no meaningful changes - no daily note")
    elif a.command == "score-history":
        df = pipeline.score_history(a.start, as_of, a.demo)
        out = pipeline.get_paths(a.demo).reports / "score_history.csv"
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out, index=False)
        print(out)
    elif a.command == "registry":
        cfg = load_config()
        rows = [{"id": k, "label": d.label, "input": d.input, "transform": d.transform,
                 "window": d.window or "", "unit": d.unit} for k, d in cfg.indicators.items()]
        print(pd.DataFrame(rows).to_markdown(index=False) if _has_tabulate() else pd.DataFrame(rows).to_string())
    return 0


def _has_tabulate():
    try:
        import tabulate  # noqa: F401
        return True
    except ImportError:
        return False


if __name__ == "__main__":
    sys.exit(main())
