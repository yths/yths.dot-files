"""What the desktop measures on each screen, in millimetres, drawn over the screens themselves.

A bar that is 35 pixels tall on one monitor and 52 on another is the same bar if both come to
8.4 mm, and nothing on the screen says whether they do. This draws, on every screen, a ruler
down and a ruler across with the bars and the window gaps marked on them, a list of the sizes
in pixels and millimetres, and a rectangle the size of a bank card. The card is the check on
all the rest: millimetres are worked out from the size a monitor claims to have, and a real
card held against the rectangle shows whether it is telling the truth.

It is a program of its own, ``python -m shared.size_overlay SCREENS``, so that nothing it does
can take the bar down. ``command`` builds the line and the key in ``config.py`` runs it. Run
while it is showing, it takes the overlay away: whoever shows it owns a selection, and a
second one clears that and leaves. With ``--again`` it is the other way round: an overlay
that is showing is replaced, for sizes that have just changed, and none is put up where
there was none. It also goes when the monitors change, because its
millimetres were the old ones'. The pointer passes through its windows.
"""

import dataclasses
import json
import sys
from collections.abc import Callable, Iterator, Sequence

import cairocffi as cairo
import shared.state
import xcffib
import xcffib.shape
from shared import desktop_mode
from shared.desktop_window import Rect, intern_atom, show
from xcffib import xproto

#: A bank card, by ISO/IEC 7810 ID-1, in millimetres.
CARD = (85.6, 53.98)

#: The selection owned by the overlay that is showing.
SHOWN = "_YTHS_SIZE_OVERLAY"

#: Across a ruler, its text, and the space around the list, in millimetres.
RULER = 12.0
TEXT = 3.4
LINE = 5.6
LIST_WIDTH = 100.0

#: The size of text most programs start from, in points.
PROGRAM_POINTS = 12

POINTS_PER_INCH = 72


@dataclasses.dataclass(frozen=True)
class Screen:
    """One screen: where it is, how large it says it is, and what is laid out on it.

    ``bars`` is what the bars and the outline keep from the windows and ``gaps`` what a
    window keeps from those, both in pixels and as top, right, bottom, left. ``font`` is the
    size the bar is written in.
    """

    name: str
    x: int
    y: int
    width: int
    height: int
    width_mm: float
    height_mm: float
    bars: Sequence[int]
    gaps: Sequence[int]
    font: int
    #: How much larger than life things are on it, by choice.
    scale: float = 1.0

    def across(self, mm: float) -> int:
        """``mm`` from left to right, in pixels."""
        return round(mm * self.width / self.width_mm)

    def down(self, mm: float) -> int:
        """``mm`` from top to bottom, in pixels."""
        return round(mm * self.height / self.height_mm)

    def mm_across(self, pixels: float) -> float:
        return pixels * self.width_mm / self.width

    def mm_down(self, pixels: float) -> float:
        return pixels * self.height_mm / self.height


def command(screens: Sequence[Screen], *, again: bool = False) -> list[str]:
    """The command line that shows the overlay for ``screens``, or takes it away.

    With ``again`` it brings one that is showing up to date, and otherwise does nothing.
    """
    described = json.dumps([dataclasses.asdict(screen) for screen in screens])
    return [sys.executable, "-m", "shared.size_overlay", described, *(["--again"] if again else [])]


def rows(screen: Screen, program_dpi: float | None) -> list[tuple[str, str, str]]:
    """The list: what it is, its pixels, its millimetres.

    ``program_dpi`` is the density X tells programs to scale their text by. There is one for
    all the screens, so what they make of it is a different size on each.
    """
    top, right, bottom, left = screen.bars
    above, _, below, beside = screen.gaps
    sizes = [
        ("Bar and outline, top", top, screen.mm_down(top)),
        ("Bar and outline, bottom", bottom, screen.mm_down(bottom)),
        ("Outline, sides", max(left, right), screen.mm_across(max(left, right))),
        ("Bar text", screen.font, screen.mm_down(screen.font)),
        ("Gap above windows", above, screen.mm_down(above)),
        ("Gap beside windows", beside, screen.mm_across(beside)),
        ("Gap below windows", below, screen.mm_down(below)),
    ]
    if program_dpi:
        pixels = round(PROGRAM_POINTS * program_dpi / POINTS_PER_INCH)
        sizes.append((f"{PROGRAM_POINTS} pt text in programs", pixels, screen.mm_down(pixels)))
    return [(name, f"{pixels} px", f"{mm:.1f} mm") for name, pixels, mm in sizes]


def spans(length: int, start: Sequence[int], end: Sequence[int]) -> list[tuple[int, int, bool]]:
    """What is marked along a ruler ``length`` long: from, how long, and whether it is a gap.

    ``start`` is the bar and the gap at its beginning, ``end`` those at its end.
    """
    marked = [
        (0, start[0], False),
        (start[0], start[1], True),
        (length - end[0] - end[1], end[1], True),
        (length - end[0], end[0], False),
    ]
    return [span for span in marked if span[1] > 0]


def ticks(length_mm: float) -> Iterator[tuple[int, float]]:
    """Every millimetre of a ruler, and how much of its width the tick for it takes."""
    for mm in range(int(length_mm) + 1):
        yield mm, 0.5 if mm % 10 == 0 else 0.35 if mm % 5 == 0 else 0.2


def program_dpi(resources: str) -> float | None:
    """``Xft.dpi`` in the X server's resources, or None where it is not a number."""
    for line in resources.splitlines():
        name, _, value = line.partition(":")
        if name.strip() == "Xft.dpi":
            try:
                return float(value)
            except ValueError:
                return None
    return None


@dataclasses.dataclass(frozen=True)
class Axis:
    """What a ruler runs along: its length, and the bar and the gap at either end in pixels."""

    pixels: int
    mm: float
    start: Sequence[int]
    end: Sequence[int]


class Pen:
    """Draws the parts on one screen, in the theme's colours and in that screen's millimetres."""

    def __init__(self, screen: Screen, ink: desktop_mode.Ink, family: str, dpi: float | None) -> None:
        self.screen = screen
        self.ink = ink
        self.family = family
        self.dpi = dpi

    def _ground(self, ctx: cairo.Context) -> None:
        ctx.set_source_rgb(*self.ink.background)
        ctx.paint()
        ctx.select_font_face(self.family)
        ctx.set_font_size(self.screen.down(TEXT))

    def _ruler(self, ctx: cairo.Context, axis: Axis, place: Callable[[int, float, int, float], None]) -> None:
        """Marks and ticks. ``place`` fills from, across from, long, across: across in 0 to 1."""
        for begin, long, gap in spans(axis.pixels, axis.start, axis.end):
            ctx.set_source_rgba(*self.ink.highlight, 0.45 if gap else 1.0)
            place(begin, 0.75, long, 0.25)
        ctx.set_source_rgb(*self.ink.text)
        for mm, share in ticks(axis.mm):
            place(round(mm * axis.pixels / axis.mm), 0, 1, share)

    def down(self, ctx: cairo.Context, rect: Rect) -> None:
        """The ruler from the top of the screen to the bottom."""
        screen = self.screen
        self._ground(ctx)

        def place(begin: int, across: float, long: int, share: float) -> None:
            ctx.rectangle(across * rect.width, begin, share * rect.width, long)
            ctx.fill()

        ends = (screen.bars[0], screen.gaps[0]), (screen.bars[2], screen.gaps[2])
        self._ruler(ctx, Axis(rect.height, screen.height_mm, *ends), place)
        for mm in range(10, int(screen.height_mm), 10):
            ctx.move_to(0.3 * rect.width, screen.down(mm) - 2)
            ctx.show_text(str(mm))

    def along(self, ctx: cairo.Context, rect: Rect) -> None:
        """The ruler from the left of the screen to the right."""
        screen = self.screen
        self._ground(ctx)

        def place(begin: int, across: float, long: int, share: float) -> None:
            ctx.rectangle(begin, across * rect.height, long, share * rect.height)
            ctx.fill()

        ends = (screen.bars[3], screen.gaps[3]), (screen.bars[1], screen.gaps[1])
        self._ruler(ctx, Axis(rect.width, screen.width_mm, *ends), place)
        for mm in range(10, int(screen.width_mm), 10):
            ctx.move_to(screen.across(mm) + 2, 0.62 * rect.height)
            ctx.show_text(str(mm))

    def sizes(self, ctx: cairo.Context, rect: Rect) -> None:
        """The list of sizes."""
        screen = self.screen
        self._ground(ctx)
        ctx.set_source_rgb(*self.ink.highlight)
        dpi = screen.width / screen.width_mm * 25.4
        y = screen.down(LINE)
        ctx.move_to(screen.across(3), y)
        size = f"{screen.width_mm:.0f} × {screen.height_mm:.0f} mm"
        ctx.show_text(f"{screen.name}  {size}  {dpi:.0f} dpi  {screen.scale:.0%}")
        ctx.set_source_rgb(*self.ink.text)
        for name, pixels, mm in rows(screen, self.dpi):
            y += screen.down(LINE)
            ctx.move_to(screen.across(3), y)
            ctx.show_text(name)
            for text, right in ((pixels, 78), (mm, LIST_WIDTH - 3)):
                ctx.move_to(screen.across(right) - ctx.text_extents(text)[4], y)
                ctx.show_text(text)

    def card(self, ctx: cairo.Context, rect: Rect) -> None:
        """The bank card: the whole window is one."""
        screen = self.screen
        self._ground(ctx)
        ctx.set_source_rgb(*self.ink.highlight)
        ctx.paint()
        ctx.set_source_rgb(*self.ink.background)
        for line, text in enumerate(("Bank card, 85.6 × 54 mm", "Hold a real one against it")):
            ctx.move_to(screen.across(5), screen.down(10 + line * LINE))
            ctx.show_text(text)


def parts(screen: Screen, listed: int) -> list[tuple[Rect, str]]:
    """Where each part goes on ``screen``, and which of ``Pen``'s it is. ``listed`` rows."""
    list_x, list_y = round(screen.width * 0.25) + screen.across(RULER + 8), round(screen.height * 0.18)
    card_x = list_x + screen.across(LIST_WIDTH + 8)
    return [
        (Rect(screen.x + round(screen.width * 0.25), screen.y, screen.across(RULER), screen.height), "down"),
        (Rect(screen.x, screen.y + round(screen.height * 0.62), screen.width, screen.down(RULER)), "along"),
        (
            Rect(screen.x + list_x, screen.y + list_y, screen.across(LIST_WIDTH), screen.down(LINE * (listed + 1.6))),
            "sizes",
        ),
        (Rect(screen.x + card_x, screen.y + list_y, screen.across(CARD[0]), screen.down(CARD[1])), "card"),
    ]


def create_window(conn: xcffib.Connection, screen: xproto.SCREEN, rect: Rect) -> int:
    """Map a window over all others that qtile does not manage and the pointer does not see."""
    wid = conn.generate_id()
    conn.core.CreateWindow(
        screen.root_depth, wid, screen.root, rect.x, rect.y, rect.width, rect.height, 0,
        xproto.WindowClass.InputOutput, screen.root_visual,
        xproto.CW.OverrideRedirect | xproto.CW.EventMask, [1, xproto.EventMask.Exposure],
    )
    # An input shape of no rectangles at all: clicks go to what lies under the window.
    conn(xcffib.shape.key).Rectangles(xcffib.shape.SO.Set, xcffib.shape.SK.Input, 0, wid, 0, 0, 0, [])
    conn.core.MapWindow(wid)
    return wid


def take_away(conn: xcffib.Connection, selection: int) -> bool:
    """Tell an overlay that is showing to go. Whether there was one."""
    if not conn.core.GetSelectionOwner(selection).reply().owner:
        return False
    conn.core.SetSelectionOwner(0, selection, 0)
    # Asked for its reply: a connection closed straight after a request can lose it.
    conn.core.GetSelectionOwner(selection).reply()
    return True


def main(described: str, *, again: bool) -> None:
    screens = [Screen(**screen) for screen in json.loads(described)]
    conn = xcffib.connect()
    selection = intern_atom(conn, SHOWN)
    if take_away(conn, selection) != again or not screens:
        conn.disconnect()
        return

    x_screen = conn.get_setup().roots[conn.pref_screen]
    visual = next(v for d in x_screen.allowed_depths for v in d.visuals if v.visual_id == x_screen.root_visual)
    resources = conn.core.GetProperty(
        False, x_screen.root, xproto.Atom.RESOURCE_MANAGER, xproto.Atom.STRING, 0, 1 << 20
    ).reply()
    dpi = program_dpi(resources.value.to_string())
    theme = desktop_mode.theme(shared.state.read_state())
    ink = desktop_mode.ink(theme, desktop_mode.Mode.PINNED)

    windows: dict[int, tuple[Callable[[cairo.Context, Rect], None], Rect, cairo.Surface]] = {}
    for screen in screens:
        pen = Pen(screen, ink, theme.font_family, dpi)
        for rect, part in parts(screen, len(rows(screen, dpi))):
            wid = create_window(conn, x_screen, rect)
            windows[wid] = (getattr(pen, part), rect, cairo.XCBSurface(conn, wid, visual, rect.width, rect.height))
    conn.core.SetSelectionOwner(next(iter(windows)), selection, 0)
    # Hear of the desktop changing size, which is what a change of monitors comes to.
    conn.core.ChangeWindowAttributes(x_screen.root, xproto.CW.EventMask, [xproto.EventMask.StructureNotify])
    conn.flush()

    while True:
        event = conn.wait_for_event()
        if isinstance(event, xproto.SelectionClearEvent):
            break
        if isinstance(event, xproto.ConfigureNotifyEvent) and event.window == x_screen.root:
            break
        if isinstance(event, xproto.ExposeEvent) and event.count == 0:
            draw, rect, window = windows[event.window]
            frame = cairo.ImageSurface(cairo.FORMAT_RGB24, rect.width, rect.height)
            draw(cairo.Context(frame), rect)
            show(conn, window, frame)
    conn.disconnect()


if __name__ == "__main__":
    main(sys.argv[1], again="--again" in sys.argv[2:])
