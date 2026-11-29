"""Append-only Parquet store with DuckDB queries.

Every ingest *appends* rows stamped with `ingested_at`; nothing is overwritten. Reads take the
latest row per key that was ingested at or before a cutoff, so any past report can be
reproduced from the data that was known when it ran (point-in-time by ingestion). FRED's
`realtime_start` (vintage date) is stored too, for ALFRED-based point-in-time work in Phase 4.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb
import pandas as pd

TABLES = {
    "observations": ["source", "series_id", "date", "value", "realtime_start", "ingested_at", "is_synthetic"],
    "prices": ["ticker", "date", "close", "adj_close", "volume", "source", "ingested_at", "is_synthetic"],
    "series_meta": ["source", "series_id", "title", "units", "frequency", "last_updated",
                    "observation_end", "ingested_at"],
}
KEYS = {"observations": ["source", "series_id", "date"], "prices": ["ticker", "date"],
        "series_meta": ["source", "series_id"]}


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _dir(self, table: str) -> Path:
        p = self.root / table
        p.mkdir(parents=True, exist_ok=True)
        return p

    def append(self, table: str, df: pd.DataFrame, batch: str) -> Path | None:
        """Write one immutable Parquet batch file. Returns the file path."""
        if df.empty:
            return None
        missing = set(TABLES[table]) - set(df.columns)
        if missing:
            raise ValueError(f"{table}: missing columns {missing}")
        path = self._dir(table) / f"{batch}.parquet"
        df[TABLES[table]].to_parquet(path, index=False)
        return path

    def append_changes(self, table: str, df: pd.DataFrame, batch: str, value_cols: list[str]) -> int:
        """Append only rows that are new or whose values changed (revisions). Keeps the store
        small for daily full-history pulls while preserving every vintage we have seen."""
        if df.empty:
            return 0
        cur = self.latest(table)
        if not cur.empty:
            keys = KEYS[table]
            left, right = df.copy(), cur[keys + value_cols].copy()
            if "date" in keys:  # normalise date dtypes (python date vs datetime64) before joining
                left["date"], right["date"] = pd.to_datetime(left["date"]), pd.to_datetime(right["date"])
            m = left.merge(right, on=keys, how="left", suffixes=("", "_old"), indicator=True)
            changed = m["_merge"] == "left_only"
            for c in value_cols:
                old, new = m[f"{c}_old"], m[c]
                if pd.api.types.is_numeric_dtype(new):
                    changed |= ~((new - old).abs() <= 1e-6 * new.abs().clip(lower=1))  # ignore float noise in re-served history
                else:
                    changed |= new.astype(str) != old.astype(str)
            df = df[changed.values]
        self.append(table, df, batch)
        return len(df)

    def latest(self, table: str, as_of_ingest: dt.datetime | None = None, where: str = "") -> pd.DataFrame:
        files = list(self._dir(table).glob("*.parquet"))
        if not files:
            return pd.DataFrame(columns=TABLES[table])
        keys = ", ".join(KEYS[table])
        conds = []
        if as_of_ingest is not None:
            conds.append(f"ingested_at <= TIMESTAMP '{as_of_ingest:%Y-%m-%d %H:%M:%S}'")
        if where:
            conds.append(where)
        filt = ("WHERE " + " AND ".join(conds)) if conds else ""
        sql = f"""
            SELECT * EXCLUDE (rn) FROM (
              SELECT *, row_number() OVER (PARTITION BY {keys} ORDER BY ingested_at DESC) rn
              FROM read_parquet('{self._dir(table)}/*.parquet', union_by_name=true) {filt}
            ) WHERE rn = 1 ORDER BY {keys}"""
        return duckdb.sql(sql).df()

    def query(self, sql: str) -> pd.DataFrame:
        """Ad-hoc analytics: tables are exposed as DuckDB views named after the table."""
        con = duckdb.connect()
        for t in TABLES:
            if list(self._dir(t).glob("*.parquet")):
                con.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{self._dir(t)}/*.parquet', union_by_name=true)")
        return con.execute(sql).df()
