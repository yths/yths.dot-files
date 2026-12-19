"""The window a desktop widget draws in: under every window, the wallpaper showing through.

``DesktopWidget`` is what a module under ``desktop/`` subclasses. It owns everything that is
the same for all of them: a window qtile does not manage, kept at the bottom of the stack; a
copy of the wallpaper painted behind what the widget draws; the theme's colours, read again
when the theme changes; and which of its three modes the widget is in, from the pointer,
from the condition it was given and from the switch that calls for every widget at once.
The rules for the modes and the colours are in ``shared.desktop_mode``. A subclass says
what it measures and how that is drawn.

The switch is a property on the root window, ``CALLED``. A widget is a program of its own,
so what all of them are to follow has to be somewhere all of them look, and each already
listens to the root window for a new wallpaper: a change of the property reaches every
widget at once, as an event. One started later reads it and is in step, and it is gone
with the X server, so no session opens with yesterday's switch. ``toggle_called`` is what
the key in ``config.py`` runs.
"""

import contextlib
import ctypes
import os
import select
import time
from collections import deque
from dataclasses import dataclass

import cairocffi as cairo
import shared.session
import shared.state
import xcffib
from shared import desktop_mode
from xcffib import xproto

#: How much of the wallpaper the card behind a focused or pinned widget hides.
CARD_ALPHA = 0.8

#: The longest, in seconds, a widget goes without looking at the pointer and the theme,
#: however far apart its samples are: a widget that samples once a minute must not take a
#: minute to follow a theme switch.
HOUSEKEEPING = 2.0

#: ``prctl``'s request to set the name of the calling thread, from ``linux/prctl.h``.
PR_SET_NAME = 15

#: The property on the root window that calls for every widget at once: a CARDINAL that is
#: not zero while they are all to be drawn focused, and absent otherwise.
CALLED = "_YTHS_DESKTOP_WIDGETS_CALLED"


@dataclass(frozen=True)
class Rect:
    """Where a widget is, in pixels from the top left of the whole desktop."""

    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class Display:
    """The server a widget is on: its connection, and what was asked of it once."""

    conn: xcffib.Connection
    setup: xproto.Setup
    root: int
    #: The property the wallpaper's pixmap is left in, ``_XROOTPMAP_ID``.
    pixmap_atom: int
    #: The property that calls for every widget, ``CALLED``.
    called_atom: int


def intern_atom(conn: xcffib.Connection, name: str) -> int:
    return conn.core.InternAtom(False, len(name), name).reply().atom


def create_window(conn: xcffib.Connection, screen: xproto.SCREEN, rect: Rect) -> int:
    """Make the window and map it at the bottom of the stack; returns its id."""
    wid = conn.generate_id()

    # Values go on the wire in ascending order of their mask bit:
    # BackPixmap 0x1, OverrideRedirect 0x200, EventMask 0x800.
    #
    # ParentRelative has the server itself fill a freshly uncovered part with the root's
    # background, which is the wallpaper, so nothing flashes before the repaint lands.
    #
    # OverrideRedirect keeps qtile's hands off the window. Qtile manages a
    # _NET_WM_WINDOW_TYPE_DESKTOP window like any other client (tiles it, focuses it,
    # ties it to one group); only an unmanaged window stays put on every group.
    #
    # The root's own visual and depth: the window shows a copy of the wallpaper, so it
    # needs no alpha channel and no compositor.
    conn.core.CreateWindow(
        screen.root_depth,
        wid,
        screen.root,
        rect.x,
        rect.y,
        rect.width,
        rect.height,
        0,
        xproto.WindowClass.InputOutput,
        screen.root_visual,
        xproto.CW.BackPixmap | xproto.CW.OverrideRedirect | xproto.CW.EventMask,
        [
            xproto.BackPixmap.ParentRelative,
            1,
            xproto.EventMask.Exposure | xproto.EventMask.EnterWindow | xproto.EventMask.LeaveWindow,
        ],
    )

    # Qtile never sees this window, but a compositor reads the type for its per-type
    # rules (no shadow, no fade on a desktop window)
    conn.core.ChangeProperty(
        xproto.PropMode.Replace,
        wid,
        intern_atom(conn, "_NET_WM_WINDOW_TYPE"),
        xproto.Atom.ATOM,
        32,
        1,
        [intern_atom(conn, "_NET_WM_WINDOW_TYPE_DESKTOP")],
    )

    # Bottom of the stack, set before mapping so it never flashes on top. Qtile only
    # restacks its own windows relative to each other, so this holds.
    conn.core.ConfigureWindow(wid, xproto.ConfigWindow.StackMode, [xproto.StackMode.Below])
    conn.core.MapWindow(wid)
    conn.flush()
    return wid


def grab_wallpaper(
    conn: xcffib.Connection, setup: xproto.Setup, root: int, pixmap_atom: int, rect: Rect
) -> cairo.ImageSurface | None:
    """The piece of the wallpaper that lies under ``rect``, as a cairo image.

    Whoever sets the wallpaper (qtile here) leaves the pixmap it painted in
    ``_XROOTPMAP_ID`` on the root window. Returns None when there is no such pixmap or it
    cannot be read as plain 32-bit pixels; the widget is then drawn on a plain ground.
    """
    try:
        prop = conn.core.GetProperty(False, root, pixmap_atom, xproto.Atom.PIXMAP, 0, 1).reply()
        if prop.format != 32 or prop.value_len != 1:
            return None
        pixmap = prop.value.to_atoms()[0]

        geometry = conn.core.GetGeometry(pixmap).reply()
        bits_per_pixel = next(
            (f.bits_per_pixel for f in setup.pixmap_formats if f.depth == geometry.depth),
            None,
        )
        if (
            geometry.depth != 24
            or bits_per_pixel != 32
            or setup.image_byte_order != xproto.ImageOrder.LSBFirst
            or geometry.width < rect.x + rect.width
            or geometry.height < rect.y + rect.height
        ):
            return None

        image = conn.core.GetImage(
            xproto.ImageFormat.ZPixmap, pixmap, rect.x, rect.y, rect.width, rect.height, 0xFFFFFFFF
        ).reply()
    except xcffib.Error:
        # The pixmap was freed between reading the property and reading the pixels: a
        # new wallpaper is on its way, and its PropertyNotify with it.
        return None

    data = bytearray(image.data.buf())
    if len(data) != rect.width * rect.height * 4:
        return None
    return cairo.ImageSurface.create_for_data(
        data, cairo.FORMAT_RGB24, rect.width, rect.height, rect.width * 4
    )


def pointer_is_over(conn: xcffib.Connection, root: int, wid: int) -> bool:
    """Whether the pointer is on ``wid`` itself, and not on a window covering it.

    The server answers with the root's child the pointer is in, which is the topmost one at
    that spot, so a widget lying under another window is not counted as pointed at.
    """
    return conn.core.QueryPointer(root).reply().child == wid


def is_called(conn: xcffib.Connection, root: int, called_atom: int) -> bool:
    """Whether every widget is called for: ``CALLED`` is on the root window and not zero.

    A property of another type or shape is somebody else's, or half written, and counts as
    absent; so does one the server cannot be asked for.
    """
    try:
        prop = conn.core.GetProperty(False, root, called_atom, xproto.Atom.CARDINAL, 0, 1).reply()
    except xcffib.Error:
        return False
    return prop.format == 32 and prop.value_len == 1 and prop.value.to_atoms()[0] != 0


def call(conn: xcffib.Connection, root: int, called_atom: int, called: bool) -> None:
    """Call for every widget, or stop calling. Each widget hears of it as an event.

    Stopping deletes the property: nothing is then left on the root window that says a
    switch was ever there.
    """
    if called:
        conn.core.ChangeProperty(xproto.PropMode.Replace, root, called_atom, xproto.Atom.CARDINAL, 32, 1, [1])
    else:
        conn.core.DeleteProperty(root, called_atom)
    conn.flush()


def toggle_called() -> bool | None:
    """Flip the switch, and return what it is now; None where there is no X server to ask.

    For whoever is not a widget, which is qtile at the press of a key. It opens a
    connection of its own and closes it, and so needs nothing of qtile's.
    """
    try:
        conn = xcffib.connect()
    except xcffib.ConnectionException:
        return None
    try:
        root = conn.get_setup().roots[conn.pref_screen].root
        called_atom = intern_atom(conn, CALLED)
        call(conn, root, called_atom, not is_called(conn, root, called_atom))
        # Asked again, and not only to say what it is: the answer is the server having
        # done it. A connection closed straight after the request lost the deletion, and
        # the key lit the widgets and never put them out.
        return is_called(conn, root, called_atom)
    except (xcffib.Error, xcffib.ConnectionException):
        return None
    finally:
        conn.disconnect()


def events_until(conn: xcffib.Connection, deadline: float) -> list[xcffib.Event]:
    """What the server has said, waiting for it until ``deadline``; empty if it said nothing.

    What is already queued is taken first. A reply read earlier may have brought events in
    with it, and those are in the library's queue and not on the socket, where waiting on the
    socket alone would leave them until the next sample.
    """
    events: list[xcffib.Event] = []
    while (event := conn.poll_for_event()) is not None:
        events.append(event)
    if events:
        return events
    timeout = deadline - time.monotonic()
    if timeout > 0 and select.select([conn.get_file_descriptor()], [], [], timeout)[0]:
        while (event := conn.poll_for_event()) is not None:
            events.append(event)
    return events


def show(conn: xcffib.Connection, window: cairo.Surface, frame: cairo.Surface) -> None:
    """Put a finished frame in the window, in one piece."""
    ctx = cairo.Context(window)
    ctx.set_operator(cairo.OPERATOR_SOURCE)
    ctx.set_source_surface(frame)
    ctx.paint()
    window.flush()
    conn.flush()


def configuration_stamp() -> float | None:
    """When ``~/.config/config.json`` was last replaced, or None while there is none."""
    try:
        return os.stat(shared.state.CONFIGURATION_FILE_PATH).st_mtime
    except OSError:
        return None


def name_process(widget: str) -> None:
    """Call this process after the widget ``widget``, where ``ps`` and ``pgrep -x`` look.

    Whoever starts the widgets asks whether one is running before starting it, by name,
    and a module run by Python is otherwise called ``python``. A widget without a name
    keeps that one. So does a kernel or a C library that cannot do this: the widget still
    draws.
    """
    if not widget:
        return
    with contextlib.suppress(OSError, AttributeError):
        ctypes.CDLL(None).prctl(PR_SET_NAME, shared.session.widget_process(widget).encode(), 0, 0, 0)


class DesktopWidget:
    """One thing drawn on the desktop. Subclass it, give ``sample`` and ``draw``, call ``run``."""

    #: The name of the widget's module under ``desktop/``. Its process is named after it,
    #: which is how qtile finds a widget that is already running.
    name = ""

    def __init__(
        self,
        rect: Rect,
        *,
        interval: float = 2.0,
        history: int = 60,
        focus_when: desktop_mode.Condition | None = None,
        pinned: bool = False,
    ) -> None:
        """``rect`` is where it goes, and ``interval`` how many seconds lie between samples.

        ``history`` is how many samples are kept. ``focus_when`` is the condition that
        focuses the widget whatever the pointer is doing, for as long as it holds:
        ``desktop_mode.above`` and ``below`` for a level somebody chose,
        ``desktop_mode.unusual`` for one worked out from what the widget has been showing.
        ``pinned`` draws it focused always.
        """
        self.rect = rect
        self.interval = interval
        self.focus_when = focus_when
        self.pinned = pinned
        #: What ``sample`` has returned, oldest first, at most ``history`` of them.
        self.values: deque[float] = deque(maxlen=history)
        #: Whether ``focus_when`` holds for the newest value. A widget reads this to say
        #: *why* it is lit: the same graph is worth knowing under the pointer, and what to
        #: look at now once its condition is met.
        self.alert = False
        self.hovered = False
        #: Whether every widget is called for at once: the switch on the root window.
        self.called = False
        #: The piece of the wallpaper under the widget, once there is a window; None
        #: where there is no wallpaper to read.
        self.backdrop: cairo.ImageSurface | None = None

    def sample(self) -> float | None:
        """The value to show next, or None when there is no reading to add this time."""
        raise NotImplementedError

    def draw(self, ctx: cairo.Context, ink: desktop_mode.Ink) -> None:
        """Draw ``self.values`` with ``ink``, on a ground that is already painted."""
        raise NotImplementedError

    @property
    def mode(self) -> desktop_mode.Mode:
        return desktop_mode.mode(pinned=self.pinned, hovered=self.hovered, alert=self.alert, called=self.called)

    def take_sample(self) -> None:
        """Add one reading, and judge it. A missing reading leaves the last verdict standing.

        A widget whose values are a record kept elsewhere overrides this, and brings
        ``values`` and ``alert`` up to date in its own way.
        """
        value = self.sample()
        if value is None:
            return
        self.values.append(value)
        self.alert = self.focus_when is not None and self.focus_when(self.values)

    def paint(
        self, surface: cairo.Surface, backdrop: cairo.ImageSurface | None, theme: desktop_mode.Theme
    ) -> None:
        """One whole frame: the ground for the mode the widget is in, then the widget."""
        ink = desktop_mode.ink(theme, self.mode)
        ctx = cairo.Context(surface)
        if backdrop is None:
            # No wallpaper to show through, so there is nothing to be transparent onto
            ctx.set_source_rgb(*ink.background)
            ctx.paint()
        else:
            # The wallpaper alone is a fully transparent window; with the card over it,
            # a translucent one
            ctx.set_source_surface(backdrop)
            ctx.paint()
            if ink.lit:
                ctx.set_source_rgba(*ink.background, CARD_ALPHA)
                ctx.paint()
        self.draw(ctx, ink)

    def hear(self, event: xcffib.Event, display: Display) -> bool:
        """Take in one thing the server said; whether the widget is to be painted again."""
        if isinstance(event, xproto.ExposeEvent):
            # The server keeps no copy of what was drawn on an uncovered part
            return True
        if isinstance(event, xproto.EnterNotifyEvent):
            self.hovered = True
            return True
        if isinstance(event, xproto.LeaveNotifyEvent):
            self.hovered = False
            return True
        if isinstance(event, xproto.PropertyNotifyEvent) and event.window == display.root:
            if event.atom == display.pixmap_atom:
                self.backdrop = grab_wallpaper(
                    display.conn, display.setup, display.root, display.pixmap_atom, self.rect
                )
                return True
            if event.atom == display.called_atom:
                # Asked for and not taken from the event, which says only that it changed
                self.called = is_called(display.conn, display.root, display.called_atom)
                return True
        return False

    def run(self) -> None:
        """Open the window and keep it painted until the process is killed."""
        name_process(self.name)
        conn = xcffib.connect()
        setup = conn.get_setup()
        screen = setup.roots[conn.pref_screen]
        root = screen.root
        # cairo wants the VISUALTYPE itself, not just its id
        visual = next(v for d in screen.allowed_depths for v in d.visuals if v.visual_id == screen.root_visual)

        wid = create_window(conn, screen, self.rect)

        # Hear about a new wallpaper: the property is rewritten each time one is painted.
        # And about the switch that calls for every widget, which is a property there too.
        display = Display(conn, setup, root, intern_atom(conn, "_XROOTPMAP_ID"), intern_atom(conn, CALLED))
        conn.core.ChangeWindowAttributes(root, xproto.CW.EventMask, [xproto.EventMask.PropertyChange])
        # Listening first and looking second: a switch flipped in between is then an event
        self.called = is_called(conn, root, display.called_atom)

        window = cairo.XCBSurface(conn, wid, visual, self.rect.width, self.rect.height)
        # Each frame is put together off screen and sent in one piece, so the window never
        # shows the bare wallpaper between two frames
        frame = cairo.ImageSurface(cairo.FORMAT_RGB24, self.rect.width, self.rect.height)
        self.backdrop = grab_wallpaper(conn, setup, root, display.pixmap_atom, self.rect)
        stamp = configuration_stamp()
        theme = desktop_mode.theme(shared.state.read_state())
        next_sample = next_look = time.monotonic()
        repaint = True

        while True:
            now = time.monotonic()
            if now >= next_sample:
                self.take_sample()
                next_sample = now + self.interval
                repaint = True
            if now >= next_look:
                next_look = now + min(self.interval, HOUSEKEEPING)
                # Crossing events are what make the widget react at once. This is the
                # backstop for a crossing that was missed or never sent.
                if (hovered := pointer_is_over(conn, root, wid)) != self.hovered:
                    self.hovered = hovered
                    repaint = True
                # A theme switch replaces the file; so does an install.
                if (current := configuration_stamp()) != stamp:
                    stamp = current
                    theme = desktop_mode.theme(shared.state.read_state())
                    repaint = True

            if repaint:
                self.paint(frame, self.backdrop, theme)
                show(conn, window, frame)
                repaint = False

            # Sleep until there is something to do, or a reason to repaint sooner
            wake = min(next_sample, next_look)
            while not repaint and time.monotonic() < wake:
                for event in events_until(conn, wake):
                    repaint = self.hear(event, display) or repaint
