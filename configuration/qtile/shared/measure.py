"""Reading the values of a measurement: a number that may not be one, and a level on a ramp.

The backend publishes JSON, so a figure can arrive as a number, as a string holding one, or
as something else entirely -- ``"Unknown"``, ``null``, a boolean. A cell asks here and
draws nothing for what is not a number.
"""

from typing import Any


def number(value: Any) -> float | None:
    """``value`` as a float, or ``None`` for anything that is not a number."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def rung(percent: float, rungs: int) -> int:
    """The index on a ramp of ``rungs`` steps that ``percent`` (clamped to 0-100) falls on.

    Rounded from a real division, so the steps are evenly wide and both ends are reached
    over a range and not at one value.
    """
    return round(min(max(percent, 0), 100) * (rungs - 1) / 100)
