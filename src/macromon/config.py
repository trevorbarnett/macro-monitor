"""Typed configuration loaded from the YAML files in ./config (pydantic data contracts)."""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel as _Base, ConfigDict, Field, model_validator


class BaseModel(_Base):
    model_config = ConfigDict(extra="forbid")  # typos and YAML flow-mapping comma splits fail loudly

ROOT = Path(os.environ.get("MACROMON_ROOT", Path(__file__).resolve().parents[2]))
CONFIG_DIR = Path(os.environ.get("MACROMON_CONFIG", ROOT / "config"))


# ---------------------------------------------------------------- universe
class Member(BaseModel):
    ticker: str
    start: dt.date
    end: dt.date | None = None  # exclusive

    def active(self, d: dt.date) -> bool:
        return self.start <= d and (self.end is None or d < self.end)


class Basket(BaseModel):
    label: str
    weighting: Literal["equal"] = "equal"
    members: list[Member] = Field(default_factory=list)


class Universe(BaseModel):
    baskets: dict[str, Basket]
    benchmarks: dict[str, str]
    proxies: dict[str, str] = Field(default_factory=dict)

    def all_tickers(self) -> list[str]:
        t = {m.ticker for b in self.baskets.values() for m in b.members}
        t |= set(self.benchmarks) | set(self.proxies)
        return sorted(t)


# ---------------------------------------------------------------- series
class FredSeries(BaseModel):
    name: str
    unit: str
    scale: float = 1.0
    freq: Literal["daily", "weekly", "monthly", "quarterly"]
    max_age_days: int
    category: str


class SeriesConfig(BaseModel):
    fred: dict[str, FredSeries]
    watchlist_release_series: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- indicators
class IndicatorDef(BaseModel):
    input: str
    transform: Literal["level", "diff", "pct_change", "yoy", "ann_change", "pctrank",
                       "rel_return", "vol", "drawdown"]
    window: int | None = None
    periods_per_year: int | None = None
    benchmark: str | None = None
    unit: str
    label: str

    @property
    def source(self) -> str:
        return self.input.split(":", 1)[0]

    @property
    def ref(self) -> str:
        return self.input.split(":", 1)[1]


# ---------------------------------------------------------------- scoring
class Band(BaseModel):
    max: float | None
    score: int = Field(ge=-2, le=2)


class Component(BaseModel):
    indicator: str
    method: Literal["heuristic", "percentile", "calibrated"]
    critical: bool = False
    bands: list[Band] | None = None
    map: dict[str, int] | None = None

    @model_validator(mode="after")
    def _one_rule(self):
        if (self.bands is None) == (self.map is None):
            raise ValueError(f"{self.indicator}: give exactly one of bands/map")
        if self.bands and self.bands[-1].max is not None:
            raise ValueError(f"{self.indicator}: last band must have max: null")
        return self


class Factor(BaseModel):
    label: str
    note: str | None = None
    max_confidence: Literal["low", "medium", "high"] = "high"
    components: list[Component] = Field(default_factory=list)


class AlertRule(BaseModel):
    id: str
    title: str
    when: str
    severity: dict[Literal["warning", "critical"], str]
    why: str
    confirm: list[str] = Field(default_factory=list)
    next: str


class AlertsConfig(BaseModel):
    cooldown_days: int = 5
    rules: list[AlertRule]


class Settings(BaseModel):
    history_start: dt.date
    direction_lookback_days: int = 20
    regimes: dict[str, dict[str, float]]
    factors: dict[str, Factor]
    alerts: AlertsConfig
    daily_digest: dict[str, Any]
    narrative: dict[str, Any] = Field(default_factory=lambda: {"provider": "template"})
    change_view: dict[str, list[str]] = Field(default_factory=dict)


# ---------------------------------------------------------------- scenarios
class EvidenceRule(BaseModel):
    when: str
    text: str


class Scenario(BaseModel):
    title: str
    supports: list[EvidenceRule]
    contradicts: list[EvidenceRule]
    leading_indicators: list[str]
    catalysts: list[str]
    invalidation: str


class AppConfig(BaseModel):
    universe: Universe
    series: SeriesConfig
    indicators: dict[str, IndicatorDef]
    settings: Settings
    scenarios: dict[str, Scenario]

    @model_validator(mode="after")
    def _cross_check(self):
        ind = set(self.indicators)
        for f in self.settings.factors.values():
            for c in f.components:
                if c.indicator not in ind:
                    raise ValueError(f"factor component references unknown indicator {c.indicator}")
        for grp, ids in self.settings.change_view.items():
            for i in ids:
                if i not in ind:
                    raise ValueError(f"change_view group {grp!r} references unknown indicator {i}")
        for k, d in self.indicators.items():
            if d.source == "fred" and d.ref not in self.series.fred:
                raise ValueError(f"indicator {k} uses FRED series {d.ref} not listed in series.yaml")
        return self


def _load(name: str) -> dict:
    with open(CONFIG_DIR / name) as fh:
        return yaml.safe_load(fh)


def load_config() -> AppConfig:
    return AppConfig(
        universe=Universe(**_load("universe.yaml")),
        series=SeriesConfig(**_load("series.yaml")),
        indicators=_load("indicators.yaml")["indicators"],
        settings=Settings(**_load("settings.yaml")),
        scenarios=_load("scenarios.yaml")["scenarios"],
    )
