"""Match an arbitrary colour to the nearest palette token, perceptually.

Two patchers resolve colours rather than being told which token to use: VSCode recolours a
stock theme, and qutebrowser recolours its stock defaults. Both ask the same question -- of
the colours this theme has, which is this one closest to? -- and "closest" means
CAM16-UCS ΔE rather than anything in RGB, because RGB distance says a dark blue and a dark
green are neighbours and the eye does not.

There is one copy of the algorithm, here. :func:`nearest` returns the token's label, its
colour and the distance, so a patcher that wants a colour and a report that wants a number
ask the same function and cannot come to describe different comparisons.

Named colours resolve through ``colour.notation.CSS_COLOR_3`` -- 147 entries, which covers
every name qutebrowser's stock configuration uses -- rather than a table written out here
that would have to be kept true.
"""

from collections.abc import Callable, Iterable
from typing import Any, NamedTuple

import colour
import palette_tokens

#: CSS/Qt colour names, lowercased. Qt's named colours are the SVG set, which is this one.
NAMED: dict[str, str] = {
    name.lower(): value for name, value in colour.notation.CSS_COLOR_3.items()
}

#: Keys whose *background* is a highlight drawn over the editor rather than the editor's own
#: surface. Matching one of these to the background token paints a selection in the colour it
#: is selecting against, which is invisible.
HIGHLIGHT_KEY_MARKERS = (
    "selection",
    "highlight",
    "hover",
    "focus",
    "drop",
    "match",
    "range",
)

#: The token dropped from the candidates for those keys.
HIGHLIGHT_EXCLUDED_LABELS = frozenset({"background"})


class Match(NamedTuple):
    """The palette token nearest a colour, and how far away it was.

    ``delta`` is the reason this is a NamedTuple rather than a bare string: a patcher uses
    ``hex``, and the report in ``helper/list_color_distance.py`` uses ``delta``, and they must
    be describing the same comparison or the report is about a replacement that did not happen.
    """

    label: str
    hex: str
    delta: float


def to_rgb(value: object) -> tuple[float, float, float] | None:
    """A colour as an 0..1 RGB triple, or ``None`` if this is not one.

    Accepts ``#rrggbb``, ``#rrggbbaa`` (alpha ignored -- it is not a perceptual dimension and
    CAM16-UCS has nowhere to put it) and any CSS colour name. Everything else is something the
    caller must leave alone: a gradient, an enum, a number, ``None``.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text.startswith("#"):
        text = NAMED.get(text.lower(), "")
        if not text:
            return None
    if len(text) not in (7, 9):
        return None
    try:
        red, green, blue = (int(text[index : index + 2], 16) / 255 for index in (1, 3, 5))
    except ValueError:
        return None
    return red, green, blue


def _cam16(rgb: tuple[float, float, float]) -> Any:
    return colour.XYZ_to_CAM16UCS(colour.sRGB_to_XYZ(rgb))


def _token_rgb(label: str, hex_value: str) -> tuple[float, float, float]:
    rgb = to_rgb(hex_value)
    if rgb is None:
        raise ValueError(f"the palette's {label!r} is not a colour: {hex_value!r}")
    return rgb


def build_palette_map(palette: dict[str, dict[str, str]]) -> dict[str, list[dict[str, Any]]]:
    """Precompute each role colour's CAM16-UCS coordinates, per mode.

    Done once up front because the search compares every candidate against every colour it is
    asked about, and the conversion is the expensive half of that. The data colours a palette
    may carry are not candidates: they are for the marks of a chart, and one that happened to
    lie nearest a stock theme's colour would otherwise become a border or a keyword. Nor is
    the fill of a state, for the same reason: see ``palette_tokens.matchable``.
    """
    return {
        mode: [
            {"label": label, "hex": hex_value, "cam16": _cam16(_token_rgb(label, hex_value))}
            for label, hex_value in palette_tokens.matchable(colours).items()
        ]
        for mode, colours in palette.items()
    }


def excludes_background(key: str | None) -> bool:
    """Whether this key names a highlight surface rather than a background."""
    if not key:
        return False
    lowered = key.lower()
    if "background" not in lowered:
        return False
    return any(marker in lowered for marker in HIGHLIGHT_KEY_MARKERS)


def is_selection(key: str | None) -> bool:
    """Whether this key names what is selected, where the selecting is happening.

    That is the focal accent, not a wash, so the matcher keeps it a colour. Which colour is
    not something nearness can say -- a stock theme's selection is as often a pale grey as
    its accent -- so a patcher that knows which of its keys these are declares them, as
    ``patch_vsc.selection_settings`` does. A selection left behind in a list that lost focus
    is named ``inactiveSelection`` and is a wash again.
    """
    lowered = (key or "").lower()
    return "selection" in lowered and "inactive" not in lowered


def filter_candidates(key: str | None, candidates: list) -> list:
    """The palette a key may be matched against.

    A wash -- a hover, a match, a selection that lost focus -- may be anything but the
    background it has to show against. Everything else may be anything but the two surface
    greys: they sit a step off the background so a wash can be seen without being a colour,
    which is exactly what makes them wrong for text, and a side bar or a status bar matched
    onto one stops being part of the surface the editor is. A live selection is refused
    both, so it stays a colour.
    """
    if not excludes_background(key):
        excluded = SURFACE_LABELS
    elif is_selection(key):
        excluded = HIGHLIGHT_EXCLUDED_LABELS | SURFACE_LABELS
    else:
        excluded = HIGHLIGHT_EXCLUDED_LABELS
    return [c for c in candidates if c["label"] not in excluded]


def nearest(value: str, candidates: list, lookup: list | None = None) -> Match | None:
    """The closest candidate to ``value``, or ``None`` if ``value`` is not a colour.

    ``lookup`` is the indirection behind ``patch_vsc``'s ``reference`` method: the winner is
    chosen in ``candidates`` and then read back out of ``lookup`` *by label*, so a light theme
    can be matched against the light palette and written in the dark one's colours.
    """
    rgb = to_rgb(value)
    if rgb is None or not candidates:
        return None
    target = _cam16(rgb)
    best = min(
        candidates,
        key=lambda candidate: float(
            colour.delta_E(target, candidate["cam16"], method="CAM16-UCS")
        ),
    )
    delta = float(colour.delta_E(target, best["cam16"], method="CAM16-UCS"))
    if lookup is not None:
        for entry in lookup:
            if entry["label"] == best["label"]:
                return Match(best["label"], entry["hex"], delta)
    return Match(best["label"], best["hex"], delta)


def replace(value: str, candidates: list, lookup: list | None = None) -> str:
    """``value`` recoloured to the nearest candidate, keeping any alpha it carried.

    VSCode writes eight-digit hex for translucent surfaces; dropping the alpha would turn a
    wash over the editor into a solid block. A value that is not a colour comes back unchanged,
    which is what lets a caller hand this every string it finds.
    """
    # Hex only. A named colour can be nine characters long too -- `darkgreen`, `lightpink` --
    # and slicing an "alpha" off one of those appends `en` to the colour that replaces it.
    hexed = isinstance(value, str) and value.startswith("#")
    alpha = value[7:9] if hexed and len(value) == 9 else ""
    found = nearest(value, candidates, lookup)
    return value if found is None else found.hex + alpha


#: WCAG 2's minimum contrast ratio for body text.
MIN_TEXT_CONTRAST = 4.5

#: The palette tokens text may be re-picked from: the greys, per docs/palette-semantics.md.
#: A chromatic token reads, but a side bar of teal file names is not what a grey label meant.
TEXT_LABELS = palette_tokens.TEXT_GREYS

#: The tokens a row's wash may be re-picked from: the greys a step off the background.
SURFACE_LABELS = palette_tokens.SURFACE_GREYS


def _luminance(rgb: tuple[float, float, float]) -> float:
    """WCAG relative luminance of an sRGB colour with channels in 0..1."""
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first: str, second: str) -> float | None:
    """The WCAG contrast ratio between two colours, or ``None`` if either is not one."""
    first_rgb, second_rgb = to_rgb(first), to_rgb(second)
    if first_rgb is None or second_rgb is None:
        return None
    lighter, darker = sorted((_luminance(first_rgb), _luminance(second_rgb)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def legible(value: str, background: str, candidates: list) -> str | None:
    """The candidate nearest ``value`` that reads as text on ``background``.

    Matching every colour on its own can land a text colour and the surface under it on one
    token -- a palette with few greys has nowhere else to put a mid-grey label and a tinted
    selection. This is the second look at the pair: among the candidates that reach
    ``MIN_TEXT_CONTRAST`` against the background, the one nearest the colour the text was
    meant to be; failing that, whichever contrasts most. ``None`` if ``value`` is not a colour.
    """
    candidates = [candidate for candidate in candidates if candidate["label"] in TEXT_LABELS]
    if to_rgb(value) is None or to_rgb(background) is None or not candidates:
        return None
    readable = [
        candidate for candidate in candidates
        if (contrast(candidate["hex"], background) or 0) >= MIN_TEXT_CONTRAST
    ]
    if readable:
        found = nearest(value, readable)
        return found.hex if found else None
    return max(candidates, key=lambda candidate: contrast(candidate["hex"], background) or 0)["hex"]


#: The smallest difference an eye reliably notices, as a CAM16-UCS distance.
JUST_NOTICEABLE = 2.0


def nearest_in_hue(value: str, candidates: list) -> Match | None:
    """The candidate closest to ``value`` in hue and chroma, whatever its lightness.

    For a colour whose lightness is the thing that has to change. :func:`nearest` weighs
    lightness with the rest, so of the dark colours a light page can carry, the nearest to a
    pale yellow is a grey: nothing dark is near it, and a grey is at least not a different
    hue. Measured in the chroma plane alone, the nearest is the dark yellow.

    Candidates no further apart there than an eye can tell are one hue, and of those the
    nearest in lightness wins -- which is what picks, for a grey, the grey most like it.
    ``delta`` is the distance in the plane. ``None`` if ``value`` is not a colour.
    """
    rgb = to_rgb(value)
    if rgb is None or not candidates:
        return None
    target = _cam16(rgb)

    def apart(candidate: dict[str, Any]) -> float:
        there = candidate["cam16"]
        return float(((target[1] - there[1]) ** 2 + (target[2] - there[2]) ** 2) ** 0.5)

    closest = min(apart(candidate) for candidate in candidates)
    best = min(
        (c for c in candidates if apart(c) <= closest + JUST_NOTICEABLE),
        key=lambda candidate: abs(float(target[0] - candidate["cam16"][0])),
    )
    return Match(best["label"], best["hex"], apart(best))


def legible_colour(
    value: str, background: str, candidates: list, floor: float = MIN_TEXT_CONTRAST
) -> str | None:
    """The candidate of ``value``'s hue that reads as text on ``background``.

    :func:`legible` re-picks a label from the greys, because a label that was grey means
    nothing by being teal. Code is the other case: a syntax colour means what it does by its
    hue. So this keeps the hue and lets the lightness go: among the candidates that reach
    ``floor`` against the background, :func:`nearest_in_hue`; failing any, whichever
    contrasts most. ``None`` if ``value`` or ``background`` is not a colour.
    """
    if to_rgb(value) is None or to_rgb(background) is None or not candidates:
        return None
    readable = [
        candidate for candidate in candidates
        if (contrast(candidate["hex"], background) or 0) >= floor
    ]
    if readable:
        found = nearest_in_hue(value, readable)
        return found.hex if found else None
    return max(candidates, key=lambda candidate: contrast(candidate["hex"], background) or 0)["hex"]


def with_legible_text(
    colours: dict[str, Any],
    originals: dict[str, Any],
    candidates: list,
    surface_of: Callable[[str], str | None],
) -> dict[str, Any]:
    """``colours`` with every text colour that vanished into its own surface re-picked.

    Each colour is matched on its own, so a text colour and the surface it sits on can land
    on one token. ``surface_of`` names the key of the surface a text key is drawn on, by the
    application's own naming, or ``None`` for a key that is not text. A text colour that no
    longer reads on that surface is re-picked by :func:`legible`, starting from the colour
    in ``originals``: the one the application meant. Translucent values are left alone --
    what they read against depends on what is underneath, which a key pair cannot say.
    """
    result = dict(colours)
    for key, value in colours.items():
        surface = colours.get(surface_of(key) or "")
        if not (isinstance(value, str) and isinstance(surface, str)):
            continue
        if _translucent(value) or _translucent(surface):
            continue
        ratio = contrast(value, surface)
        if ratio is None or ratio >= MIN_TEXT_CONTRAST:
            continue
        replacement = legible(originals.get(key, value), surface, candidates)
        if replacement is not None:
            result[key] = replacement
    return result


def _translucent(value: str) -> bool:
    return value.startswith("#") and len(value) == 9


def over(top: str, bottom: str) -> str | None:
    """``top`` painted over ``bottom``, as the opaque colour that results.

    ``top``'s alpha, where it carries one, is how much of it shows; ``bottom`` is taken as
    opaque. Mixed channel by channel in sRGB, which is how a browser composites and so what
    VSCode puts on screen for a translucent colour. ``None`` if either is not a colour.
    """
    top_rgb, bottom_rgb = to_rgb(top), to_rgb(bottom)
    if top_rgb is None or bottom_rgb is None:
        return None
    alpha = int(top[7:9], 16) / 255 if _translucent(top) else 1.0
    mixed = (alpha * above + (1 - alpha) * below for above, below in zip(top_rgb, bottom_rgb, strict=True))
    return "#" + "".join(f"{round(channel * 255):02x}" for channel in mixed)


def wash(
    colour: str,
    surface: str,
    step: float,
    texts: Iterable[tuple[str, float]] = (),
    least: float = 1.0,
) -> str | None:
    """``colour`` thinned until it stands ``step`` off ``surface``, as ``#rrggbbaa``.

    For a highlight laid under text that keeps its own colours -- a selection in an editor --
    where the full colour would swallow what it marks. ``step`` is the contrast the wash has
    against the bare surface: how visible it is. ``texts`` is what is read on it, each colour
    with the contrast it must keep; the wash stops short of ``step`` at the strength where
    the first of them would lose that. A text that does not reach its contrast on the bare
    surface is not held to it: no wash took that from it, and none can give it back.

    ``least`` is the step the wash is never fainter than, whatever the texts ask: a mark
    nobody can see protects nothing. A ``colour`` that cannot reach it comes back whole.
    ``None`` if either colour is not one.
    """
    rgb = to_rgb(colour)
    if rgb is None or to_rgb(surface) is None:
        return None
    base = "#" + "".join(f"{round(channel * 255):02x}" for channel in rgb)
    held = [(text, floor) for text, floor in texts if (contrast(text, surface) or 0) >= floor]
    washes = [over(f"{base}{alpha:02x}", surface) or surface for alpha in range(256)]
    steps = [contrast(washed, surface) or 1.0 for washed in washes]
    strongest = 0
    for alpha in range(1, 256):
        if steps[alpha] > step:
            break
        if any((contrast(text, washes[alpha]) or 0) < floor for text, floor in held):
            break
        strongest = alpha
    visible = next((alpha for alpha in range(256) if steps[alpha] >= least), 255)
    alpha = max(strongest, visible)
    return base if alpha == 255 else f"{base}{alpha:02x}"
