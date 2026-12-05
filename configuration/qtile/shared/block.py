"""A block behind a text cell, drawn the way the task list draws an inactive window's.

A cell mixes this in ahead of its ``libqtile.widget.base`` class and sets ``surface_color``.
The block is as wide as the cell and as tall as the task list's blocks, with the same
rounded corners, so the two read as one kind of thing along the bar. An empty cell has no
width and so no block.

The cell's padding becomes the block's: the distance from its edge to the text. That is
also room for the ink of a last icon that overruns its advance, so a cell on a block ends
its text without the blank it would otherwise leave for that; the blank would put the text
off-centre.

Without a ``surface_color`` the cell is drawn exactly as its base class draws it. So is a
cell in a vertical bar, which no screen here has.
"""

from typing import Any

#: Pixels of bar left above and below the block: ``TaskList``'s default ``margin_y``, which
#: is what the task list's blocks are drawn with.
MARGIN = 3

#: The padding either side of the text, in font sizes. Less than the whole font size a
#: window title gets: these cells are a few icons wide, and that much on both sides of
#: three icons is more block than content.
PADDING = 0.65


def extent(bar_size: int, line_height: int) -> tuple[int, int]:
    """``(top, height)`` of the block in a bar ``bar_size`` tall around a ``line_height`` line.

    The arithmetic ``CentredTaskList`` pads its blocks with, so that an odd pixel is lost
    on the same side in both.
    """
    spare = max(bar_size - line_height - 2 * MARGIN, 0)
    return MARGIN, line_height + 2 * (spare // 2)


class Block:
    surface_color: str | None = None

    def _has_block(self) -> bool:
        this: Any = self
        return bool(self.surface_color and this.text and this.bar.horizontal)

    def _configure(self, qtile: Any, bar: Any) -> None:
        this: Any = self
        following: Any = super()
        following._configure(qtile, bar)
        if self.surface_color:
            this.padding = round(this.fontsize * PADDING)

    def draw(self) -> None:
        this: Any = self
        if not this.can_draw() or not self._has_block():
            following: Any = super()
            following.draw()
            return

        this.drawer.clear(this.background or this.bar.background)
        top, height = extent(this.bar.size, this.layout.height)
        this.drawer.set_source_rgb(self.surface_color)
        # The call the task list's blocks are filled with, so the corners are its corners.
        this.drawer.rounded_fillrect(0, top, this.length, height, 0)

        # Where the base class puts a line: centred, one pixel down.
        this.layout.draw(this.padding, (this.bar.size - this.layout.height) / 2 + 1)
        this.draw_at_default_position()
