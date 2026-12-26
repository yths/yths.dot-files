"""Where a piece of text's ink is, read off the pixels.

The text is laid out once, off screen, by the same Pango the bar draws with, and the rows
and columns its ink covers are read from the result. Nothing is looked up in the font file
and nothing is tabulated by glyph, so a different face, size or symbol is measured the same
way the first time it is drawn. ``glyph_gap.py`` and ``glyph_centre.py`` are the two readers.
"""

import functools
from typing import NamedTuple

import cairocffi
from libqtile import pangocffi

#: Columns of canvas either side of the text's advance, in font sizes: wider than any icon
#: overhangs, so ink outside the advance is still seen.
_MARGIN = 2


class Ink(NamedTuple):
    """The box the ink covers, in pixels from the text's origin; ``right`` and ``bottom``
    are the first column and row past it. ``advance`` is the width the text is given."""

    left: int
    top: int
    right: int
    bottom: int
    advance: int


def _layout(context: cairocffi.Context, family: str, size: int, text: str) -> pangocffi.PangoLayout:
    layout = pangocffi.create_layout(context)
    layout.set_font_description(pangocffi.FontDescription.from_string(f"{family} {size}px"))
    layout.set_text(text)
    return layout


@functools.cache
def box(text: str, family: str, size: int) -> Ink | None:
    """The ink of ``text`` in ``family`` at ``size`` pixels.

    ``None`` when nothing was drawn: blank text, or a glyph the face lacks and no fallback
    supplies.
    """
    probe = cairocffi.Context(cairocffi.ImageSurface(cairocffi.FORMAT_A8, 1, 1))
    advance, height = _layout(probe, family, size, text).get_pixel_size()
    if advance <= 0 or height <= 0:
        return None

    origin = _MARGIN * size
    surface = cairocffi.ImageSurface(cairocffi.FORMAT_A8, advance + 2 * origin, height)
    context = cairocffi.Context(surface)
    context.move_to(origin, 0)
    pangocffi.show_layout(context, _layout(context, family, size, text))
    surface.flush()
    data, stride, width = bytes(surface.get_data()), surface.get_stride(), surface.get_width()
    lines = [data[row * stride : row * stride + width] for row in range(height)]
    rows = [row for row, line in enumerate(lines) if any(value > 127 for value in line)]
    if not rows:
        return None
    columns = [
        column for column in range(width) if any(lines[row][column] > 127 for row in rows)
    ]
    return Ink(columns[0] - origin, rows[0], columns[-1] + 1 - origin, rows[-1] + 1, advance)
