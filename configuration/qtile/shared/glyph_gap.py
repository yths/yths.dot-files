"""An even gap after an icon, whatever the icon's own width.

A Nerd Font icon does not fill its cell the way a letter does. In the bar's monospace face
every glyph advances by one cell, but the Material Design icons are drawn up to half a cell
*past* theirs -- the keyboard overhangs by a third of a cell, the mouse by a twentieth -- and
the stock bluetooth rune stops short of it. Follow each with the same space character and the
distance from ink to whatever comes next differs by icon: measured in Atkinson Mono NF, from
0.55 of a cell after a gamepad to 1.08 after the bluetooth rune.

So the space is sized per icon: where its ink ends is measured (``glyph_ink.py``), and the
space after it is scaled so the ink-to-neighbour distance comes to :data:`GAP` of a cell for
every icon.
"""

import shared.glyph_ink

#: The clear distance wanted between an icon's ink and what follows, in cells. Half a cell
#: is the width of a word space in a proportional face, which is what this stands in for.
GAP = 0.5


def overhang(glyph: str, family: str, size: int) -> float | None:
    """How far ``glyph``'s ink runs past its advance, in cells; negative when it stops short.

    ``None`` when nothing was drawn -- a glyph the face lacks and no fallback supplies.
    """
    ink = shared.glyph_ink.box(glyph, family, size)
    return None if ink is None else (ink.right - ink.advance) / ink.advance


def blank(cells: float) -> str:
    """Pango markup for ``cells`` cells of space.

    Whole cells are plain spaces and only the remainder is a scaled one. A space larger than
    the text around it would make the line taller, and move everything on it.
    """
    whole, part = divmod(round(cells * 100), 100)
    if whole < 0:
        return ""
    return " " * whole + (f"<span font_size='{part}%'> </span>" if part else "")


def after(glyph: str, family: str | None, size: int | None, gap: float = GAP) -> str:
    """Pango markup for the space that follows ``glyph``, sized to leave ``gap`` cells clear.

    Plain spaces when there is nothing to measure: no font yet, a multi-character ASCII
    stand-in whose letters fill their cells, or a glyph that could not be drawn.
    """
    unmeasured = " " * max(round(gap), 1)
    if not family or not size or len(glyph) != 1:
        return unmeasured
    past = overhang(glyph, family, int(size))
    if past is None:
        return unmeasured
    return blank(gap + past)
