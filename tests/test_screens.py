"""Which group each monitor shows, and the reload a change of monitors asks for.

Measured on eridu, whose dock resets its display link every time its monitors wake: qtile
started with one screen and three monitors recorded, and the hook that placed the groups
raised on the second. The monitors then came up showing the first monitor's second and third
groups. And twice in a day's hundred reloads, the reload itself raised inside libqtile and
left qtile with no key bindings.
"""

from typing import Any

import shared.screens


class FakeGroup:
    def __init__(self, name: str, manager: FakeManager) -> None:
        self.name = name
        self.manager = manager

    def toscreen(self, screen: int, /) -> None:
        self.manager.screens[screen].group = self
        self.manager.placed.append((self.name, screen))


class FakeScreen:
    def __init__(self, group: FakeGroup) -> None:
        self.group = group


class FakeManager:
    """A qtile with ``monitors`` monitors' worth of groups, showing ``showing`` on its screens.

    ``failures`` reloads raise before one works, the way a reload that meets a resetting
    dock does; a reload that works leaves the screens showing ``after``.
    """

    def __init__(
        self, showing: list[str], monitors: int = 3, failures: int = 0,
        after: list[str] | None = None,
    ) -> None:
        self.groups_map = {str(n): FakeGroup(str(n), self) for n in range(1, monitors * 4 + 1)}
        self.screens = [FakeScreen(self.groups_map[name]) for name in showing]
        self.placed: list[tuple[str, int]] = []
        self.failures = failures
        self.after = after
        self.reloads = 0
        self.later: list[tuple[float, Any, tuple[Any, ...]]] = []

    def reload_config(self) -> None:
        self.reloads += 1
        if self.reloads <= self.failures:
            self.screens = []
            raise IndexError("list index out of range")
        if self.after is not None:
            self.screens = [FakeScreen(self.groups_map[name]) for name in self.after]

    def call_later(self, delay: float, func: Any, /, *args: Any) -> None:
        self.later.append((delay, func, args))

    def run_later(self) -> None:
        """Run what was scheduled, as the event loop would once the delay has passed."""
        while self.later:
            _, func, args = self.later.pop(0)
            func(*args)

    def showing(self) -> list[str]:
        return [screen.group.name for screen in self.screens]


def test_a_monitor_owns_the_groups_numbered_on_from_the_one_before() -> None:
    assert shared.screens.own(0, 4) == ["1", "2", "3", "4"]
    assert shared.screens.own(2, 4) == ["9", "10", "11", "12"]


# ------------------------------------------------------------------------- at startup


def test_startup_leaves_every_screen_on_its_first_group() -> None:
    manager = FakeManager(["3", "1", "2"])
    shared.screens.reset_groups(manager, 3, 4)
    assert manager.showing() == ["1", "5", "9"]


def test_startup_shows_each_group_on_its_monitor_once() -> None:
    """Which lays its windows out for that monitor, wherever a restart restored them."""
    manager = FakeManager(["1"], monitors=1)
    shared.screens.reset_groups(manager, 1, 4)
    assert manager.placed == [("1", 0), ("2", 0), ("3", 0), ("4", 0), ("1", 0)]


def test_a_monitor_that_is_recorded_and_not_lit_is_left_out() -> None:
    """The dock's monitors are recorded from the session before, and qtile starts with the
    panel alone. Asking for the second screen raised, and nothing after it was placed."""
    manager = FakeManager(["2"])
    shared.screens.reset_groups(manager, 3, 4)
    assert manager.showing() == ["1"]


def test_a_screen_no_monitor_is_recorded_for_is_left_as_it_is() -> None:
    manager = FakeManager(["1", "2"])
    shared.screens.reset_groups(manager, 1, 4)
    assert manager.showing() == ["1", "2"]


# ------------------------------------------------------------- when the monitors change


def test_a_monitor_that_came_back_shows_its_own_first_group() -> None:
    """qtile hands a new screen the first group no screen shows: the first monitor's next."""
    manager = FakeManager(["1", "2", "3"])
    shared.screens.place_groups(manager, 3, 4)
    assert manager.showing() == ["1", "5", "9"]


def test_a_screen_showing_one_of_its_own_groups_keeps_it() -> None:
    """The dock resets after every screen lock; that must not send every monitor home."""
    manager = FakeManager(["3", "6", "12"])
    shared.screens.place_groups(manager, 3, 4)
    assert manager.showing() == ["3", "6", "12"]
    assert manager.placed == []


def test_a_screen_is_given_back_the_group_it_showed_before() -> None:
    manager = FakeManager(["1", "2", "3"])
    shared.screens.place_groups(manager, 3, 4, shown=["3", "7", "12"])
    assert manager.showing() == ["1", "7", "12"], "the first already shows one of its own"


def test_what_a_screen_showed_before_is_ignored_if_it_was_not_its_own() -> None:
    manager = FakeManager(["1", "2"])
    shared.screens.place_groups(manager, 3, 4, shown=["1", "3"])
    assert manager.showing() == ["1", "5"]


# -------------------------------------------------------------------------- the reload


def _reload(manager: FakeManager, attempts: int = 5, shown: tuple[str, ...] = ()) -> None:
    shared.screens.reload(manager, lambda: (3, 4), shown, attempts=attempts, delay=1.0)


def test_a_reload_that_works_places_the_groups_for_the_new_screens() -> None:
    manager = FakeManager(["1"], after=["1", "2", "3"])
    _reload(manager)
    assert manager.reloads == 1
    assert manager.showing() == ["1", "5", "9"]
    assert manager.later == []


def test_a_reload_that_fails_is_tried_again_after_the_delay() -> None:
    manager = FakeManager(["1", "6"], failures=2, after=["1", "2"])
    _reload(manager, shown=("1", "6"))
    assert manager.reloads == 1
    assert [delay for delay, _, _ in manager.later] == [1.0], "not at once: the dock is mid-reset"
    manager.run_later()
    assert manager.reloads == 3
    assert manager.showing() == ["1", "6"], "and the screens get back what they showed"


def test_the_layout_is_asked_for_only_after_the_reload() -> None:
    """It is the reloaded configuration's: a monitor has just been added to it."""
    manager = FakeManager(["1"], after=["1", "2"])
    asked: list[int] = []

    def layout() -> tuple[int, int]:
        asked.append(manager.reloads)
        return 2, 4

    shared.screens.reload(manager, layout, (), attempts=5, delay=1.0)
    assert asked == [1]


def test_a_reload_that_keeps_failing_is_given_up_on() -> None:
    manager = FakeManager(["1"], failures=99)
    _reload(manager, attempts=3)
    manager.run_later()
    assert manager.reloads == 3
    assert manager.later == []
    assert manager.placed == [], "there are no screens to place a group on"
