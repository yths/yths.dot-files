"""The block behind a cell: the task list's block, and absent whenever the cell has nothing
in it or was given no colour for it."""

from typing import Any

import pytest
import shared.block
import symbols
from widgets.power_supply import WidgetPowerSupply

SURFACE, BACKGROUND = "#e3dfde", "#fffaf9"


class Drawer:
    def __init__(self, calls: list[tuple[Any, ...]]) -> None:
        self.calls = calls

    def clear(self, colour: str) -> None:
        self.calls.append(("clear", colour))

    def set_source_rgb(self, colour: str) -> None:
        self.calls.append(("colour", colour))

    def rounded_fillrect(self, x: int, y: int, width: int, height: int, linewidth: int) -> None:
        self.calls.append(("block", x, y, width, height, linewidth))


class Layout:
    height = 17

    def __init__(self, calls: list[tuple[Any, ...]]) -> None:
        self.calls = calls

    def draw(self, x: float, y: float) -> None:
        self.calls.append(("text", x, y))


class Base:
    """What ``libqtile.widget.base._TextBox`` gives the mixin, with its drawing recorded."""

    def __init__(self, text: str, length: int, surface_color: str | None) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.text, self.length, self.surface_color = text, length, surface_color
        self.fontsize, self.padding, self.background = 13, 3, None
        self.bar = type("Bar", (), {"size": 35, "horizontal": True, "background": BACKGROUND})()
        self.drawer, self.layout = Drawer(self.calls), Layout(self.calls)

    def _configure(self, qtile: Any, bar: Any) -> None:
        self.calls.append(("configured",))

    def can_draw(self) -> bool:
        return True

    def draw(self) -> None:
        self.calls.append(("plain",))

    def draw_at_default_position(self) -> None:
        self.calls.append(("shown",))


class Cell(shared.block.Block, Base):
    pass


# Measured on the running bar: 35 pixels tall, a 17-pixel line, the task list's blocks on
# rows 3 to 31.
def test_the_block_is_as_tall_as_a_task_list_block() -> None:
    assert shared.block.extent(35, 17) == (3, 29)
    # An odd pixel goes below the block, where the task list loses it too.
    assert shared.block.extent(36, 17) == (3, 29)
    assert shared.block.extent(18, 17) == (3, 17)


def test_the_block_is_drawn_under_the_text_and_spans_the_cell() -> None:
    cell = Cell("icons", length=80, surface_color=SURFACE)
    cell.draw()
    assert cell.calls == [
        ("clear", BACKGROUND),
        ("colour", SURFACE),
        ("block", 0, 3, 80, 29, 0),
        ("text", cell.padding, 10.0),
        ("shown",),
    ]


@pytest.mark.parametrize(
    ("text", "surface_color"), [("", SURFACE), ("icons", None)], ids=["empty", "no colour"]
)
def test_an_empty_cell_or_one_without_a_colour_is_drawn_as_before(
    text: str, surface_color: str | None
) -> None:
    cell = Cell(text, length=80, surface_color=surface_color)
    cell.draw()
    assert cell.calls == [("plain",)]


def test_the_block_sets_the_padding_only_where_there_is_one() -> None:
    cell = Cell("icons", length=80, surface_color=SURFACE)
    cell._configure(None, None)
    assert cell.padding == round(13 * shared.block.PADDING)

    plain = Cell("icons", length=80, surface_color=None)
    plain._configure(None, None)
    assert plain.padding == 3


# The blank that makes room for the last glyph's overhang is what the block's padding is.
def test_the_battery_cell_drops_its_trailing_blank_on_a_block() -> None:
    widget = WidgetPowerSupply.__new__(WidgetPowerSupply)
    widget.symbols, widget.strings = symbols.SYMBOLS, symbols.STRINGS
    widget.highlight_color = "#ff0000"
    widget.expanded = False
    widget.measurement = {"grid": True, "batteries": {"BAT0": {"capacity": "84"}}}

    assert widget._render().endswith(" ")
    widget.surface_color = SURFACE
    assert not widget._render().endswith(" ")
