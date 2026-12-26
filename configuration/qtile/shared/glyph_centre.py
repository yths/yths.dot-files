"""A glyph on the bar's centre line, whatever height its font draws it at.

qtile centres a cell's *line*: it puts the font's line box in the middle of the bar, one
pixel down, which suits capitals and digits. Where a glyph sits inside that box is the font's
business. A middle dot rides at about half the x-height, and the x-height differs per face:
measured in the bar, the same dot is 0.7px below centre in Iosevka NF and 1.8px below in
Atkinson Mono NF. A Nerd Font icon is centred in the box, so it lands on qtile's one pixel
down and on a half pixel more whenever the line height and the bar disagree about parity.
None of that shows in a row of digits. It shows in a cell that is one small dot.

So the line is placed by its ink: the rows it covers are measured (``glyph_ink.py``), and
the line's top is chosen so the middle of those rows is the middle of the bar. See
``glyph_gap.py`` for the horizontal twin.
"""

import math

import shared.glyph_ink


def ink_centre(text: str, family: str, size: int) -> float | None:
    """The middle of the rows ``text``'s ink covers, in pixels below the top of its line.

    ``None`` when nothing was drawn: blank text, or a glyph the face lacks and no fallback
    supplies.
    """
    ink = shared.glyph_ink.box(text, family, size)
    return None if ink is None else (ink.top + ink.bottom) / 2


def top(text: str, family: str | None, size: float | None, height: int) -> int | None:
    """Where the top of ``text``'s line goes so its ink is centred in ``height`` pixels.

    A whole pixel, because that is where the off-screen measurement drew it: half a pixel
    here would be rasterised differently and move the ink the measurement just placed. An
    exact tie goes down, the way qtile's own one pixel does. ``None`` when there is nothing
    to measure -- no font yet, or no ink -- and the caller keeps qtile's position.
    """
    if not family or not size:
        return None
    centre = ink_centre(text, family, int(size))
    if centre is None:
        return None
    return math.floor(height / 2 - centre + 0.5)
