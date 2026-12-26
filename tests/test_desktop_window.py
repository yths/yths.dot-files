"""The switch that calls for every desktop widget at once: a property on the root window,
what flips it, and what a widget makes of hearing that it changed."""

import types
from typing import Any

import pytest
import xcffib
from shared import desktop_mode, desktop_window
from shared.desktop_window import DesktopWidget, Display, Rect
from xcffib import xproto

ROOT = 500
PIXMAP, CALLED, OTHER = 71, 72, 73


class Server:
    """Stands in for the X server: the properties of one window, and nothing else."""

    def __init__(self) -> None:
        self.core = self
        self.pref_screen = 0
        self.properties: dict[int, tuple[int, int, list[int]]] = {}
        self.atoms: dict[str, int] = {}
        self.gone = False
        self.closed = False

    def get_setup(self) -> Any:
        return types.SimpleNamespace(roots=[types.SimpleNamespace(root=ROOT)])

    def InternAtom(self, only_if_exists: bool, length: int, name: str) -> Any:
        atom = self.atoms.setdefault(name, CALLED + len(self.atoms))
        return types.SimpleNamespace(reply=lambda: types.SimpleNamespace(atom=atom))

    def GetProperty(self, *asked: int) -> Any:
        """Asked as xcffib asks: delete, window, property, type, offset, length."""
        _delete, _window, atom, kind, *_ = asked
        if self.gone:
            raise xcffib.ConnectionException(1)
        stored, shape, values = self.properties.get(atom, (0, 0, []))
        # Asked for as another type than it has, a property comes back with no value
        values = values if stored == kind else []
        reply = types.SimpleNamespace(
            format=shape, value_len=len(values), value=types.SimpleNamespace(to_atoms=lambda: values)
        )
        return types.SimpleNamespace(reply=lambda: reply)

    def ChangeProperty(self, *given: Any) -> None:
        """Given as xcffib gives it: mode, window, property, type, format, length, data."""
        _mode, _window, atom, kind, shape, _length, data = given
        self.properties[atom] = (kind, shape, list(data))

    def DeleteProperty(self, window: int, atom: int) -> None:
        self.properties.pop(atom, None)

    def flush(self) -> None:
        pass

    def disconnect(self) -> None:
        self.closed = True


def display(server: Any) -> Display:
    return Display(server, server.get_setup(), ROOT, PIXMAP, CALLED)


def test_calling_is_heard_and_stopping_leaves_nothing_behind() -> None:
    server: Any = Server()
    assert not desktop_window.is_called(server, ROOT, CALLED)

    desktop_window.call(server, ROOT, CALLED, True)
    assert desktop_window.is_called(server, ROOT, CALLED)

    desktop_window.call(server, ROOT, CALLED, False)
    assert not desktop_window.is_called(server, ROOT, CALLED)
    assert server.properties == {}


# The property is on the root window, where anything may write: `xprop -set` with the
# wrong format, or a zero somebody meant as off. Neither is to light every widget.
@pytest.mark.parametrize(
    "stored",
    [(xproto.Atom.CARDINAL, 32, [0]), (xproto.Atom.STRING, 8, [49]), (xproto.Atom.CARDINAL, 32, [])],
)
def test_a_property_that_is_not_the_switch_set_on_counts_as_off(stored: tuple) -> None:
    server: Any = Server()
    server.properties[CALLED] = stored

    assert not desktop_window.is_called(server, ROOT, CALLED)


def test_the_key_flips_the_switch_each_time(monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server()
    monkeypatch.setattr(desktop_window.xcffib, "connect", lambda: server)

    assert desktop_window.toggle_called() is True
    assert desktop_window.toggle_called() is False
    assert desktop_window.toggle_called() is True
    assert server.closed
    assert list(server.atoms) == [desktop_window.CALLED]


# The key is pressed in qtile, which may be running on Wayland, where there is no X
# server to connect to. An exception there is one in qtile's own key handler.
def test_without_an_x_server_the_key_does_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_server() -> None:
        raise xcffib.ConnectionException(1)

    monkeypatch.setattr(desktop_window.xcffib, "connect", no_server)

    assert desktop_window.toggle_called() is None


# ...and one that goes away between the connecting and the asking is closed all the same.
def test_a_server_that_goes_away_is_closed_and_nothing_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server()
    server.gone = True
    monkeypatch.setattr(desktop_window.xcffib, "connect", lambda: server)

    assert desktop_window.toggle_called() is None
    assert server.closed


def widget() -> DesktopWidget:
    return DesktopWidget(Rect(0, 0, 10, 10))


def changed(atom: int, window: int = ROOT) -> xcffib.Event:
    return xproto.PropertyNotifyEvent.synthetic(window, atom, 0, xproto.Property.NewValue)


def test_a_widget_that_hears_the_switch_is_focused_and_painted_again() -> None:
    server: Any = Server()
    shown = widget()
    assert shown.mode is desktop_mode.Mode.UNFOCUSED

    desktop_window.call(server, ROOT, CALLED, True)
    assert shown.hear(changed(CALLED), display(server))
    assert shown.mode is desktop_mode.Mode.FOCUSED

    desktop_window.call(server, ROOT, CALLED, False)
    assert shown.hear(changed(CALLED), display(server))
    assert shown.mode is desktop_mode.Mode.UNFOCUSED


# The root window's properties change all day: every program that sets one is heard here.
# A widget that repainted for each, or took one for the switch, would flicker with the clock.
def test_another_property_or_another_window_is_not_the_switch() -> None:
    server: Any = Server()
    desktop_window.call(server, ROOT, CALLED, True)
    shown = widget()

    assert not shown.hear(changed(OTHER), display(server))
    assert not shown.hear(changed(CALLED, window=ROOT + 1), display(server))
    assert not shown.called


# The pointer leaving a widget unfocuses it. Called for, it has to stay lit when the pointer
# crosses it and goes: the switch is what holds it, not the pointer.
def test_a_called_widget_stays_focused_when_the_pointer_leaves() -> None:
    server: Any = Server()
    desktop_window.call(server, ROOT, CALLED, True)
    shown = widget()
    shown.hear(changed(CALLED), display(server))

    assert shown.hear(xproto.EnterNotifyEvent.__new__(xproto.EnterNotifyEvent), display(server))
    assert shown.hear(xproto.LeaveNotifyEvent.__new__(xproto.LeaveNotifyEvent), display(server))

    assert not shown.hovered
    assert shown.mode is desktop_mode.Mode.FOCUSED
