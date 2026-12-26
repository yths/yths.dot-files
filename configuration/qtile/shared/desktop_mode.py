"""Which of its three modes a desktop widget is in, and the colours each one draws with.

A widget on the desktop is unfocused until something makes it worth looking at: the pointer
is over it, what it shows has met the condition it was given, or every widget was called
for at once. A pinned widget is drawn as if that were always so. Unfocused it is its marks
alone, in greys, straight onto the wallpaper, and no text; focused or pinned it gets a card
behind it, the theme's attention colours and what it has to say in words.

Nothing here touches the display: ``shared.desktop_window`` asks this module what to draw
with, which is why every rule in it can be tested without one.
"""

import enum
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

RGB = tuple[float, float, float]

#: Decides, from the values a widget has shown (oldest first, newest last), whether the
#: newest one is worth looking at.
Condition = Callable[[Sequence[float]], bool]


class Mode(enum.Enum):
    UNFOCUSED = "unfocused"
    FOCUSED = "focused"
    PINNED = "pinned"


def mode(*, pinned: bool, hovered: bool, alert: bool, called: bool = False) -> Mode:
    """The mode a widget is in, given what is true of it right now.

    ``hovered`` is the pointer being over it, ``alert`` its condition being met and
    ``called`` every widget having been called for at once; any of them focuses it, and it
    falls back as soon as none holds. Pinning wins over all three, so a pinned widget does
    not change when the pointer crosses it.
    """
    if pinned:
        return Mode.PINNED
    if hovered or alert or called:
        return Mode.FOCUSED
    return Mode.UNFOCUSED


def above(threshold: float) -> Condition:
    """Met while the newest value is at or over ``threshold``: a level somebody chose."""
    return lambda values: bool(values) and values[-1] >= threshold


def below(threshold: float) -> Condition:
    """Met while the newest value is at or under ``threshold``."""
    return lambda values: bool(values) and values[-1] <= threshold


def beyond(size: float) -> Condition:
    """Met while the newest value is at least ``size`` from zero, either way: for a change."""
    return lambda values: bool(values) and abs(values[-1]) >= size


def unusual(*, least: float, sigmas: float = 3.0, samples: int = 10) -> Condition:
    """Met while the newest value is far from what the widget has been showing.

    The level is not chosen by anybody: it is ``sigmas`` standard deviations from the mean
    of the values before the newest. ``least`` is the smallest departure that counts, in the
    value's own unit. Without it a quiet history has a deviation near zero, and any change
    at all would be many times that.

    It clears in one of two ways: the value goes back, or it stays, and what was unusual
    becomes the history it is measured against. Nothing is judged before ``samples`` earlier
    values exist.
    """

    def met(values: Sequence[float]) -> bool:
        *earlier, newest = values or [0.0]
        if len(earlier) < samples:
            return False
        departure = abs(newest - statistics.fmean(earlier))
        return departure >= max(least, sigmas * statistics.pstdev(earlier))

    return met


#: What a widget is drawn with when ``~/.config/config.json`` cannot be read or lacks a
#: token: greys only, so it still renders, and nothing in it claims to mean anything.
FALLBACK_PALETTE = {
    "background": "#141414",
    "neutral": "#8c8c8c",
    "foreground_muted": "#adadad",
    "foreground": "#d2d2d2",
    "highlight": "#ffffff",
    "notification": "#d2d2d2",
    "warning": "#ffffff",
    "blue": "#d2d2d2",
    "red_variant": "#8c8c8c",
}

FALLBACK_FONT_FAMILY = "Sans"


@dataclass(frozen=True)
class Theme:
    """The part of ``~/.config/config.json`` a desktop widget draws from."""

    palette: Mapping[str, str]
    font_family: str = FALLBACK_FONT_FAMILY


def theme(configuration: Mapping[str, Any]) -> Theme:
    """The active palette and the font out of a parsed ``~/.config/config.json``.

    Anything missing or of the wrong shape is left out, not raised: this runs in a program
    that outlives installs and theme switches, and has to keep drawing through a file that
    is absent or half-migrated. ``ink`` fills what is left out from ``FALLBACK_PALETTE``.
    """
    state = configuration.get("state")
    variant = state.get("theme") if isinstance(state, Mapping) else None
    palettes = configuration.get("palette")
    palette = palettes.get(variant) if isinstance(palettes, Mapping) else None
    font = configuration.get("font")
    family = font.get("family") if isinstance(font, Mapping) else None
    return Theme(
        palette=palette if isinstance(palette, Mapping) else {},
        font_family=family if isinstance(family, str) and family else FALLBACK_FONT_FAMILY,
    )


def parse_rgb(colour: str) -> RGB:
    """``"#rrggbb"`` as three floats from 0 to 1. Raises ValueError for anything else."""
    if len(colour) != 7 or not colour.startswith("#"):
        raise ValueError(f"not a #rrggbb colour: {colour!r}")
    return (int(colour[1:3], 16) / 255, int(colour[3:5], 16) / 255, int(colour[5:7], 16) / 255)


def rgb(colour: Any) -> RGB | None:
    """``parse_rgb``, for a value out of a file: None for what is not a colour."""
    if not isinstance(colour, str):
        return None
    try:
        return parse_rgb(colour)
    except ValueError:
        return None


@dataclass(frozen=True)
class Ink:
    """What a widget draws with in the mode it is in.

    A widget names what a mark *says* and never a colour: ``highlight`` for what to look at
    now, ``notification`` for what is worth knowing, ``warning`` for what is broken, as
    docs/palette-semantics.md has them. Unfocused, all three come back as the same grey, so
    the widget draws the same marks in every mode and only says something when it is lit.

    ``up`` and ``down`` say a direction and nothing else: not good and bad, which is why
    they are two of the palette's hues, which promise no meaning, and neither of them is an
    attention colour. Unfocused they are one grey as well; a bar's side of its zero line
    already says which way it went.
    """

    #: Whether the widget is focused or pinned: there is a card behind it, the three
    #: attention colours are the theme's and not grey, and its text is written. Unfocused
    #: it has no text at all, which ``level_chart`` sees to for the chart and its notes; a
    #: widget that writes anything itself asks this first.
    lit: bool
    #: The card's colour, and the whole window's when there is no wallpaper to show through.
    background: RGB
    #: Text, and the lines the marks stand on: a zero line, the recent piece of the axis.
    text: RGB
    muted: RGB
    highlight: RGB
    notification: RGB
    warning: RGB
    up: RGB
    down: RGB
    font_family: str


def ink(theme: Theme, mode: Mode) -> Ink:
    """The colours for ``mode``, out of ``theme``."""

    def token(name: str) -> RGB:
        return rgb(theme.palette.get(name)) or parse_rgb(FALLBACK_PALETTE[name])

    if mode is Mode.UNFOCUSED:
        # `foreground_muted` is what is read but not first, here the lines the marks stand
        # on, since no text is written; `neutral` is an inactive label or a border.
        # Together, a widget with nothing to report.
        quiet = token("neutral")
        return Ink(
            lit=False,
            background=token("background"),
            text=token("foreground_muted"),
            muted=quiet,
            highlight=quiet,
            notification=quiet,
            warning=quiet,
            up=quiet,
            down=quiet,
            font_family=theme.font_family,
        )
    return Ink(
        lit=True,
        background=token("background"),
        text=token("foreground"),
        muted=token("foreground_muted"),
        highlight=token("highlight"),
        notification=token("notification"),
        warning=token("warning"),
        # Blue against the palette's nearest to orange, not green against red: a pair the
        # common colour-vision deficiencies still tell apart, and one that differs in
        # lightness as well as hue in either theme.
        up=token("blue"),
        down=token("red_variant"),
        font_family=theme.font_family,
    )
