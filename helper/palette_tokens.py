"""The palette's vocabulary: the tokens a theme sets, in the order ``palette.json`` holds them.

A palette is ``{"light": {token: hex}, "dark": {token: hex}}``. Each mode holds every role
token in ``TOKENS``, and after them the data colours the bundle carries, if it carries any:
``categorical_1`` up to ``categorical_6``, then ``sequential_1`` to ``sequential_9``, then
``diverging_1`` to ``diverging_11``. :func:`file_keys` is that sequence for one mode and
:func:`violations` is what a file breaks of it. chromalytica writes the file and holds the
same names in its ``vocabulary``, with a test that reads this repository's tracked bundle and
fails if the two disagree; ``tests/test_palette_tokens.py`` holds the bundle to them from
this side. What each token means is in docs/palette-semantics.md.

A new role goes to the end of ``TOKENS``, so the keys a file already has keep their order,
and a bundle exported before a role lacks it. For the three greys in ``DERIVED`` such a
bundle is given stand-ins: :func:`complete` mixes each from the greys the bundle does have,
so an older theme keeps working until it is exported again. ``highlight_variant``, the last
role, has none. The generator picks it from the palette by what text reads on it and by
being told from ``highlight``, which a mix of two neighbours does not promise, and nothing
in this repository draws in it.

No third-party import: qtile's ``config.py`` and every patcher load this, and
``patch_configurations`` keeps ``colour`` off the path of the patchers that do not need it.
"""

import re
from collections.abc import Mapping

#: Every role token, in file order, and every palette carries all of them. The order is part
#: of the format: an exported palette is diffed against the one it replaces, and a reordered
#: file is a diff of every line.
TOKENS: tuple[str, ...] = (
    "background",
    "foreground",
    "highlight",
    "success",
    "failure",
    "notification",
    "red",
    "green",
    "blue",
    "cyan",
    "magenta",
    "yellow",
    "warning",
    "red_variant",
    "green_variant",
    "blue_variant",
    "cyan_variant",
    "magenta_variant",
    "yellow_variant",
    "neutral",
    "foreground_variant",
    "surface",
    "surface_variant",
    "foreground_muted",
    "highlight_variant",
)

#: The colours of unordered categories: one series of a chart each. A palette carries the
#: first n of them, with n from none to all six and the same n in both modes. The number is
#: a name and not a rank.
CATEGORICAL: tuple[str, ...] = tuple(f"categorical_{step}" for step in range(1, 7))

#: The scale for a quantity that runs from low to high, step 1 the low end. A palette
#: carries all nine steps or none, and the same in both modes.
SEQUENTIAL: tuple[str, ...] = tuple(f"sequential_{step}" for step in range(1, 10))

#: The scale for a quantity that runs both ways from a reference value, which is step 6.
#: A palette carries all eleven steps or none, and the same in both modes.
DIVERGING: tuple[str, ...] = tuple(f"diverging_{step}" for step in range(1, 12))

#: Every data colour, in file order: what a palette may carry after ``TOKENS``. They colour
#: the marks of a chart and nothing of an interface, so no patcher is handed one and the two
#: matchers never choose one; :func:`roles` is a mode without them.
DATA_TOKENS: tuple[str, ...] = CATEGORICAL + SEQUENTIAL + DIVERGING

#: The greys, from the background outward. Nothing chromatic: these are what a surface or a
#: run of text may be without saying anything.
GREYS: tuple[str, ...] = (
    "background",
    "surface",
    "surface_variant",
    "neutral",
    "foreground_muted",
    "foreground",
    "foreground_variant",
)

#: The greys text may be drawn in. ``surface`` and ``surface_variant`` are absent because
#: they are a step off the background by design, which is what makes them unreadable on it.
TEXT_GREYS: frozenset[str] = frozenset(
    {"background", "neutral", "foreground_muted", "foreground", "foreground_variant"}
)

#: The greys a raised surface may be drawn in: a cell, a hovered row, an inactive selection.
SURFACE_GREYS: frozenset[str] = frozenset({"surface", "surface_variant"})

#: The fills of a state: what a filled block is drawn in while the pointer is on it or it is
#: pressed. A consumer draws one because it knows the state, and a colour of a stock theme
#: says nothing of one, so the two matchers never choose one; :func:`matchable` is a mode
#: without them.
STATE_FILLS: frozenset[str] = frozenset({"highlight_variant"})

#: How :func:`complete` makes each grey a bundle may predate: (from, toward, weight). A
#: quarter of the way from ``background`` to ``neutral`` shows a cell's edges against the bar
#: and keeps ``foreground`` text above 4.5:1 on it; twice that is the next step out; and
#: muted text sits halfway between the border grey and the text grey.
DERIVED: dict[str, tuple[str, str, float]] = {
    "surface": ("background", "neutral", 0.25),
    "surface_variant": ("background", "neutral", 0.5),
    "foreground_muted": ("neutral", "foreground", 0.5),
}


_SCALES = {"sequential": SEQUENTIAL, "diverging": DIVERGING}
_DATA = {"categorical": CATEGORICAL, **_SCALES}
_FILE_ORDER = {token: index for index, token in enumerate(TOKENS + DATA_TOKENS)}
_HEX = re.compile(r"#[0-9a-f]{6}")


def file_keys(
    categorical: int = 0, *, sequential: bool = False, diverging: bool = False
) -> tuple[str, ...]:
    """The keys of one mode, in file order, for a palette that carries these data colours.

    With no argument that is ``TOKENS``: a palette without data colours. Both modes of a
    palette carry the same, so the keys of a valid file are this sequence twice.
    """
    if not 0 <= categorical <= len(CATEGORICAL):
        raise ValueError(
            f"a palette carries 0 to {len(CATEGORICAL)} categorical colours, not {categorical}"
        )
    return (
        TOKENS
        + CATEGORICAL[:categorical]
        + (SEQUENTIAL if sequential else ())
        + (DIVERGING if diverging else ())
    )


def roles(colours: Mapping[str, str]) -> dict[str, str]:
    """One mode without its data colours: what an interface may be drawn in.

    A data colour is chosen to be told apart from the other marks of a chart, not to mean
    anything, so a matcher that took one as the nearest colour to a stock theme's would
    draw a border in it. Every other key is kept, whether ``TOKENS`` names it or not.
    """
    return {token: value for token, value in colours.items() if token not in DATA_TOKENS}


def matchable(colours: Mapping[str, str]) -> dict[str, str]:
    """The roles of one mode a matcher may choose from: all but the fills of a state.

    A matcher asks which token a stock theme's colour is nearest. ``highlight_variant`` is
    ``highlight`` in a state, which no colour of a stock theme is, and as a candidate it
    wins wherever it lies nearest: a terminal's bright magenta is then printed in the fill
    of a button under the pointer.
    """
    return {token: value for token, value in roles(colours).items() if token not in STATE_FILLS}


def violations(palette: Mapping[str, Mapping[str, object]]) -> list[str]:
    """What ``palette`` breaks of the file format, one line each; nothing for a valid file.

    This is the file as chromalytica writes it, so every role token is required. A bundle
    from before the newest roles is not held to it: the installer does not ask, and
    :func:`complete` is what such a bundle is given instead, for the roles that have a
    stand-in.
    """
    found = []
    if list(palette) != ["light", "dark"]:
        found.append(f"the modes are ['light', 'dark'], in that order; found: {list(palette)}")
    for mode, colours in palette.items():
        found += [f"{mode}: {problem}" for problem in _mode_violations(colours)]
    carried = {
        mode: {name: sum(token in colours for token in group) for name, group in _DATA.items()}
        for mode, colours in palette.items()
    }
    if len({tuple(counts.values()) for counts in carried.values()}) > 1:
        found.append(f"every mode carries the same data colours; found: {carried}")
    return found


def _mode_violations(colours: Mapping[str, object]) -> list[str]:
    found = []
    missing = [token for token in TOKENS if token not in colours]
    if missing:
        found.append(f"missing: {missing}")
    unknown = [token for token in colours if token not in _FILE_ORDER]
    if unknown:
        found.append(f"unknown: {unknown}")
    categorical = [token for token in CATEGORICAL if token in colours]
    if tuple(categorical) != CATEGORICAL[: len(categorical)]:
        found.append(
            f"categorical is numbered from 1 without a gap; found: {_numbers(categorical)}"
        )
    for name, steps in _SCALES.items():
        scale = [token for token in steps if token in colours]
        if scale and len(scale) < len(steps):
            found.append(
                f"{name} has exactly {len(steps)} steps, numbered from 1 to {len(steps)}; "
                f"found: {_numbers(scale)}"
            )
    known = [token for token in colours if token in _FILE_ORDER]
    if known != sorted(known, key=_FILE_ORDER.__getitem__):
        found.append(f"the keys are not in file order: {known}")
    malformed = {
        token: value for token, value in colours.items()
        if not (isinstance(value, str) and _HEX.fullmatch(value))
    }
    if malformed:
        found.append(f"not a lowercase '#rrggbb' string: {malformed}")
    return found


def _numbers(tokens: list[str]) -> list[int]:
    return [int(token.rpartition("_")[2]) for token in tokens]


def mix(first: str, second: str, weight: float) -> str:
    """``first`` moved ``weight`` of the way to ``second``, channel by channel, as a hex."""
    start, end = (
        [int(value.lstrip("#")[index : index + 2], 16) for index in (0, 2, 4)]
        for value in (first, second)
    )
    return "#" + "".join(
        f"{round(a + (b - a) * weight):02x}" for a, b in zip(start, end, strict=True)
    )


def derived(palette: dict[str, dict[str, str]]) -> list[str]:
    """The tokens :func:`complete` would have to make for ``palette``, in file order."""
    return [
        token for token in DERIVED
        if any(token not in colours for colours in palette.values())
    ]


def complete(palette: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """``palette`` with every token in ``DERIVED`` present, in both modes.

    A token the palette already carries is kept as it is: the generator chose it against the
    whole grid, and a mix of two neighbours is only a stand-in for that. A mode missing the
    greys a derivation starts from is left without the token, so the consumer that reads it
    fails on the name it asked for rather than on one invented here.
    """
    completed = {}
    for mode, colours in palette.items():
        filled = dict(colours)
        for token, (start, end, weight) in DERIVED.items():
            if token not in filled and start in filled and end in filled:
                filled[token] = mix(filled[start], filled[end], weight)
        completed[mode] = filled
    return completed
