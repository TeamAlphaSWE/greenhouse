"""Resolves the {{temp:VALUE}} placeholders an AI-generated reply uses in
place of a unit-labeled number (see report_prompt.py's SYSTEM_PROMPT) into
the unit the caller actually wants. One function, so every AI-facing prompt
that adopts this convention - report summaries, Ask Sprout, alert
explanations - routes through the same Celsius-to-Fahrenheit math and
placeholder syntax instead of each reimplementing it.
"""
from __future__ import annotations

import re

CELSIUS = "°C"
FAHRENHEIT = "°F"
VALID_UNITS = {CELSIUS, FAHRENHEIT}

_PLACEHOLDER = re.compile(r"\{\{temp:(-?\d+(?:\.\d+)?)\}\}")


def c_to_f(celsius: float) -> float:
    return celsius * 9 / 5 + 32


def resolve_temperature_placeholders(text: str, unit: str = CELSIUS) -> str:
    """Every {{temp:VALUE}} in text (VALUE always Celsius) is replaced with
    VALUE converted to `unit`, formatted to one decimal with a trailing
    zero dropped, and that unit's degree symbol."""

    def replace(match):
        celsius = float(match.group(1))
        value = c_to_f(celsius) if unit == FAHRENHEIT else celsius
        formatted = f"{value:.1f}".rstrip("0").rstrip(".")
        return f"{formatted}{unit}"

    return _PLACEHOLDER.sub(replace, text)
