"""Which group each monitor shows.

Every monitor has groups of its own -- so many each, numbered on from the monitor before --
and the keys that switch groups only ever put a monitor's own on it. qtile knows nothing of
that. A screen that appears is given the first group no screen is showing, which is the
second group of the first monitor; and a monitor recorded in ``config.json`` is not a screen
qtile has, until its output is lit.

So the placing is done here, at startup and again whenever the monitors have changed, and
only ever for the screens qtile has at that moment. The reload that a change of monitors
calls for is here too, because it is the one reload that runs while the outputs are still
moving, and has to survive that. ``Changes`` decides when that reload is due, and ``reload``
carries it out.
"""

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from libqtile.log_utils import logger


class Group(Protocol):
    """What is asked of a qtile group: its name, and to be shown on a screen."""

    @property
    def name(self) -> str: ...

    def toscreen(self, screen: int, /) -> Any: ...


class Screen(Protocol):
    """What is asked of a qtile screen: the group it is showing."""

    @property
    def group(self) -> Group: ...


class Manager(Protocol):
    """What is asked of qtile itself: its screens, in monitor order, and its groups by name."""

    @property
    def screens(self) -> Sequence[Screen]: ...

    @property
    def groups_map(self) -> Mapping[str, Group]: ...


class Reloadable(Manager, Protocol):
    """A qtile that can also read its configuration again, and call back later."""

    def reload_config(self) -> Any: ...

    def call_later(self, delay: float, func: Callable[..., Any], /, *args: Any) -> Any: ...


def own(monitor: int, per_monitor: int) -> list[str]:
    """The names of the groups that belong to the monitor at index ``monitor``."""
    first = 1 + monitor * per_monitor
    return [str(number) for number in range(first, first + per_monitor)]


def _screens(manager: Manager, monitors: int) -> range:
    """The monitors that are screens: recorded, and lit."""
    return range(min(monitors, len(manager.screens)))


def reset_groups(manager: Manager, monitors: int, per_monitor: int) -> None:
    """Start every screen on its monitor's first group.

    Each of the monitor's groups is shown on it once on the way, which lays its windows out
    for that monitor and not for whichever one a restart happened to restore them on.
    """
    for monitor in _screens(manager, monitors):
        names = own(monitor, per_monitor)
        for name in [*names, names[0]]:
            manager.groups_map[name].toscreen(monitor)


def place_groups(
    manager: Manager, monitors: int, per_monitor: int, shown: Sequence[str] = ()
) -> None:
    """Have every screen show a group of its own monitor, changing as little as that takes.

    A screen that shows one of its own keeps it. One that does not -- a monitor that has
    just come back and was handed the first group free -- shows what ``shown`` names for
    it, if that is its own: the group it had before a reload lost track. Failing that, its
    first.
    """
    for monitor in _screens(manager, monitors):
        names = own(monitor, per_monitor)
        if manager.screens[monitor].group.name in names:
            continue
        before = shown[monitor] if monitor < len(shown) else None
        manager.groups_map[before if before in names else names[0]].toscreen(monitor)


def reload(
    manager: Reloadable,
    layout: Callable[[], tuple[int, int]],
    shown: Sequence[str],
    attempts: int,
    delay: float,
) -> None:
    """Reload the configuration for new monitors, and again ``delay`` later if that fails.

    It can: libqtile asks X for an output's CRTC and then for that CRTC's first output, and
    a dock that is resetting empties the list between the two. The reload then stops where
    it stands -- after the keys were ungrabbed and the screens forgotten, before either is
    put back -- and qtile answers no shortcut until something reloads it again. Nothing
    would, if that was the last change the dock made. So whatever the reload raises, it is
    logged and the reload tried again, ``attempts`` times in all.

    ``layout`` gives the number of monitors and of groups each has, and is asked only after
    the reload, for the configuration that came of it. ``shown`` is the group each screen
    had before the first attempt: a reload that works restores those itself, and one that
    follows a failure has nothing left to restore them from.
    """
    try:
        manager.reload_config()
    except Exception:
        if attempts > 1:
            logger.exception("Reloading for the new monitor layout failed; trying again.")
            manager.call_later(delay, reload, manager, layout, shown, attempts - 1, delay)
        else:
            logger.exception(
                "Reloading for the new monitor layout failed for the last time. qtile has "
                "no key bindings until it is restarted: qtile cmd-obj -o cmd -f restart"
            )
        return
    place_groups(manager, *layout(), shown)


@dataclasses.dataclass
class Changes:
    """What follows a change of monitors: one reload, once the outputs have settled.

    A hotplug raises several screen-change events in quick succession as its outputs
    settle, and each reload tears the bar down and builds it again. So the first event
    starts a wait of ``settle`` seconds, the events that arrive during the wait are part of
    it, and one look at the monitors follows.

    ``changed`` records the monitors there are now and says whether they differ from those
    recorded before. The event also fires for changes that are not a plug or an unplug, and
    reloading for those would drop the bar every time a resolution was queried. ``rescale``
    starts whatever else has to follow the new monitors. ``layout`` and ``attempts`` are
    ``reload``'s.

    qtile is an argument of each call and not a field: the configuration that builds this
    is read once before there is a qtile to hand over.
    """

    changed: Callable[[], bool]
    rescale: Callable[[], Any]
    layout: Callable[[], tuple[int, int]]
    settle: float
    attempts: int
    pending: bool = False

    def notice(self, manager: Reloadable) -> None:
        """Take in one screen-change event."""
        if self.pending:
            return
        self.pending = True
        manager.call_later(self.settle, self.apply, manager)

    def apply(self, manager: Reloadable) -> None:
        """Record the new monitors and rebuild against them, if they are new."""
        self.pending = False
        if not self.changed():
            return
        self.rescale()
        logger.warning("Monitor layout changed; reloading the configuration.")
        reload(
            manager,
            self.layout,
            [screen.group.name for screen in manager.screens],
            attempts=self.attempts,
            delay=self.settle,
        )
