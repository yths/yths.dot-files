"""``color_match`` asked about values the test knows to be colours.

``nearest`` and ``contrast`` answer ``None`` for a value that is not a colour. A test that
passes one it wrote itself has no such answer to handle, and says so here, once.
"""

import color_match


def nearest(value: str, candidates: list, lookup: list | None = None) -> color_match.Match:
    found = color_match.nearest(value, candidates, lookup)
    assert found is not None, f"{value!r} is not a colour, or there is nothing to match it to"
    return found


def contrast(first: str, second: str) -> float:
    ratio = color_match.contrast(first, second)
    assert ratio is not None, f"{first!r} or {second!r} is not a colour"
    return ratio
