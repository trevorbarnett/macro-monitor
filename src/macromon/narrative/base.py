"""Narrative generation. The deterministic TemplateNarrator always works offline. An LLM
narrator can be swapped in; it only receives structured, already-computed outputs and its
text is rejected (falling back to the template) if it introduces numbers that are not in the
payload - the LLM interprets, it never calculates or invents figures."""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Protocol

log = logging.getLogger(__name__)
NUM = re.compile(r"(?<![\w.])[-+]?\d+(?:,\d{3})*(?:\.\d+)?")

SYSTEM_PROMPT = """You are writing one section of a weekly macro monitoring report.
Rules:
- Use ONLY numbers that appear in the JSON payload; never compute new figures or recall data from memory.
- Separate observed facts, calculated signals and your interpretation; label interpretation as such.
- Treat the scenarios as competing hypotheses; mention evidence against the prevailing reading.
- Political developments only via economic transmission; no partisan commentary.
- No investment recommendations. Plain, precise prose. Max {max_words} words."""


class Narrator(Protocol):
    name: str

    def write(self, section: str, payload: dict, fallback: str, max_words: int = 180) -> str: ...


class TemplateNarrator:
    name = "template (deterministic)"

    def write(self, section, payload, fallback, max_words=180):
        return fallback


def numbers_in(text: str) -> set[float]:
    out = set()
    for m in NUM.findall(text):
        try:
            out.add(round(abs(float(m.replace(",", ""))), 2))
        except ValueError:
            pass
    return out


def unsupported_numbers(text: str, payload: dict, tol: float = 0.051) -> list[float]:
    """Numbers in `text` that don't match (within rounding) any number in the payload.
    Small integers (<= 12) are allowed for ordinals, counts and window names like '5d'."""
    allowed = set()
    for a in numbers_in(json.dumps(payload, default=str)):
        for v in (a, a * 100):  # pct-point -> bp conversions are allowed
            allowed |= {round(v, 0), round(v, 1), round(v, 2)}
    bad = []
    for x in numbers_in(text):
        if x <= 12 or float(x).is_integer() and 1990 <= x <= 2100:
            continue
        if not any(abs(x - a) <= tol for a in allowed):
            bad.append(x)
    return bad


class AnthropicNarrator:
    name = "anthropic"

    def __init__(self, model: str):
        import anthropic  # optional dependency

        self.client = anthropic.Anthropic()
        self.model = model

    def write(self, section, payload, fallback, max_words=180):
        try:
            msg = self.client.messages.create(
                model=self.model, max_tokens=800,
                system=SYSTEM_PROMPT.format(max_words=max_words),
                messages=[{"role": "user", "content":
                           f"Section: {section}\n\nPayload:\n{json.dumps(payload, default=str)}\n\n"
                           f"Deterministic draft for reference:\n{fallback}"}])
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
        except Exception as e:  # noqa: BLE001
            log.warning("LLM call failed for %s: %s - using template", section, e)
            return fallback
        bad = unsupported_numbers(text, payload)
        if bad:
            log.warning("LLM introduced unsupported numbers %s in %s - using template", bad, section)
            return fallback
        return text + "\n\n*Interpretation drafted by LLM from computed signals; numbers verified against source data.*"


def get_narrator(settings: dict) -> Narrator:
    provider = settings.get("provider", "template")
    if provider == "anthropic" and os.environ.get("ANTHROPIC_API_KEY"):
        return AnthropicNarrator(settings.get("model", "claude-sonnet-5-5"))
    return TemplateNarrator()
