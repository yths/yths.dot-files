"""The sun on the desktop: the position taken from the stream's entries, the length of a
day worked out from it, and what is said beside the two times."""

import datetime
import json
from typing import Any

import pytest
from desktop import sun
from desktop.sun import Position
from shared import desktop_mode
from shared.desktop_window import Rect

INK = desktop_mode.ink(desktop_mode.Theme({}), desktop_mode.Mode.FOCUSED)

DAY = datetime.date(2026, 12, 19)
HERE = datetime.timezone(datetime.timedelta(hours=1))
NOW = datetime.datetime(2026, 12, 19, 12, 0, tzinfo=HERE)

#: What the stream had for Mannheim on the shortest days of 2026.
ENTRY = {
    "latitude": 49.4891,
    "longitude": 8.4669,
    "timezone": "Europe/Berlin",
    "sunrise": "08:15:52",
    "sunset": "16:30:30",
    "vpn": False,
}
MANNHEIM = Position(49.4891, datetime.time(8, 15, 52), datetime.time(16, 30, 30), "Europe/Berlin")


def ago(**duration: float) -> int:
    return int((NOW - datetime.timedelta(**duration)).timestamp() * 1000)


def clock(text: str) -> datetime.time:
    return datetime.time.fromisoformat(text)


def test_a_reading_is_the_latitude_and_the_two_times() -> None:
    assert sun.reading(ENTRY) == MANNHEIM


# The entries from before the backend knew of the tunnel have no such key at all, and they
# are most of a stream's first weeks.
def test_an_entry_that_does_not_say_whether_a_vpn_was_up_is_the_machines_own() -> None:
    assert sun.reading({name: value for name, value in ENTRY.items() if name != "vpn"}) == MANNHEIM


# Behind a tunnel the position is the exit server's: the stream had Barcelona's sunset, an
# hour after Mannheim's, on a day spent in Mannheim.
def test_an_entry_looked_up_through_a_vpn_is_passed_over() -> None:
    assert sun.reading({**ENTRY, "vpn": True}) is None


# The headline is two times and the chart a latitude. An entry short of either has
# nothing to show, and must leave the one before it standing and not raise.
@pytest.mark.parametrize(
    "changed",
    [
        {"sunrise": None},
        {"sunset": "n/a"},
        {"sunrise": 815},
        {"latitude": None},
        {"latitude": "n/a"},
        {"latitude": 123.4},
    ],
)
def test_an_entry_without_a_latitude_and_both_times_is_not_a_reading(changed: dict) -> None:
    assert sun.reading({**ENTRY, **changed}) is None


def test_an_entry_without_a_timezone_still_has_its_times() -> None:
    taken = sun.reading({**ENTRY, "timezone": None})

    assert taken is not None
    assert taken.timezone is None


# Checked against an almanac and not against the code: Mannheim has about 8 h 10 min on
# the shortest day and 16 h 15 min on the longest.
def test_the_length_of_a_day_is_what_an_almanac_has() -> None:
    assert sun.daylight(49.4891, datetime.date(2026, 12, 21)) == pytest.approx(8 + 10 / 60, abs=0.1)
    assert sun.daylight(49.4891, datetime.date(2026, 6, 21)) == pytest.approx(16 + 15 / 60, abs=0.1)
    assert sun.daylight(0.0, datetime.date(2026, 3, 20)) == pytest.approx(12.1, abs=0.1)


# South of the equator the long days are in December.
def test_the_seasons_are_the_other_way_round_in_the_south() -> None:
    assert sun.daylight(-33.9, datetime.date(2026, 12, 21)) > 14
    assert sun.daylight(-33.9, datetime.date(2026, 6, 21)) < 10.5


# Past the polar circle the sun does not cross the horizon for weeks, and the angle it
# would cross at has no cosine: the widget died on the first sample, north of Tromsø.
@pytest.mark.parametrize("latitude", [69.65, 80.0, 90.0])
def test_a_day_the_sun_does_not_rise_or_set_on_has_a_length(latitude: float) -> None:
    assert sun.daylight(latitude, datetime.date(2026, 12, 21)) == 0.0
    assert sun.daylight(latitude, datetime.date(2026, 6, 21)) == 24.0
    assert sun.daylight(-latitude, datetime.date(2026, 12, 21)) == 24.0


def test_the_year_is_a_value_per_day_and_ends_today() -> None:
    year = sun.series(49.4891, DAY, sun.DAYS)

    assert len(year.values) == sun.DAYS + 1
    assert year.values[-1] == sun.daylight(49.4891, DAY)
    assert year.values[0] == sun.daylight(49.4891, DAY - datetime.timedelta(days=sun.DAYS))
    # Half a year back is midsummer, and the middle of the line
    assert max(year.values) == pytest.approx(year.values[len(year.values) // 2], abs=0.01)


def test_the_time_between_the_two_times_is_the_daylight() -> None:
    assert MANNHEIM.daylight == pytest.approx(8 + 14 / 60 + 38 / 3600)


# North of the polar circle in summer the sun sets after midnight, which is before it rose
# on the clock: the day came out as a negative length.
def test_a_sunset_after_midnight_is_still_after_the_sunrise() -> None:
    assert Position(68.0, clock("02:30:00"), clock("00:45:00"), None).daylight == pytest.approx(22.25)


def test_a_length_of_time_is_said_in_hours_and_minutes() -> None:
    assert sun.duration(8 + 14 / 60 + 38 / 3600) == "8 h 15 min"
    assert sun.duration(5.0) == "5 h"
    assert sun.duration(0.5) == "30 min"
    assert sun.duration(0.0) == "0 min"


# Rounded part by part, a minute short of the hour came out as "4 h 60 min".
def test_minutes_that_round_up_to_an_hour_are_an_hour() -> None:
    assert sun.duration(4.9999) == "5 h"
    assert sun.duration(0.9999) == "1 h"


def test_the_headline_is_the_two_times_as_a_clock_shows_them() -> None:
    assert sun.headline(MANNHEIM) == "Sun 08:15 – 16:30"
    assert sun.headline(None) == "Sun"


def test_a_sunrise_or_a_sunset_is_near_for_the_minutes_before_it() -> None:
    assert sun.near(clock("16:00:30"), MANNHEIM, 30)
    assert sun.near(clock("07:50:00"), MANNHEIM, 30)
    assert not sun.near(clock("15:59:00"), MANNHEIM, 30)
    assert not sun.near(clock("12:00:00"), MANNHEIM, 30)


# Counted either way, the widget stayed lit for the half hour after the sun had set, when
# there was nothing left to wait for.
def test_the_minutes_after_a_sunset_are_not_near_it() -> None:
    assert not sun.near(clock("16:31:00"), MANNHEIM, 30)


# In a northern summer the sun rises soon after midnight; a quarter to, it is half an hour
# away and not twenty-three and a half behind.
def test_a_sunrise_after_midnight_is_near_before_midnight() -> None:
    summer = Position(60.0, clock("00:15:00"), clock("23:10:00"), None)

    assert sun.near(clock("23:50:00"), summer, 30)


def test_a_current_position_has_nothing_said_about_its_age() -> None:
    assert sun.age(ago(minutes=50), NOW) == ""
    assert sun.age(ago(hours=23), NOW) == ""


# The backend writes nothing while it cannot look the position up, and no entry counts
# while a VPN is up. Unsaid, the times of the day the tunnel came up read as today's.
def test_an_old_position_says_which_day_its_times_are_of() -> None:
    assert sun.age(ago(days=3), NOW) == "as of 16 Dec"
    assert sun.age(None, NOW) == "no position yet"


# An unknown zone is a system without that part of tzdata, or a name the lookup made up.
# The widget is to keep its times and judge them by the machine's clock.
def test_a_zone_the_system_does_not_know_falls_back_to_the_machines_clock() -> None:
    assert sun.clock("Nowhere/At_All").tzinfo is not None
    assert sun.clock(None).tzinfo is not None
    assert str(sun.clock("Europe/Berlin").tzinfo) == "Europe/Berlin"


class Recorder:
    """A drawing context that keeps the text it is asked to show, and nothing else."""

    def __init__(self) -> None:
        self.shown: list[str] = []

    def show_text(self, text: str) -> None:
        self.shown.append(text)

    def text_extents(self, text: str) -> tuple[float, ...]:
        return (0.0, 0.0, 0.0, 0.0, 7.0 * len(text), 0.0)

    def __getattr__(self, name: str) -> object:
        return lambda *arguments: None


def texts(widget: sun.Sun, ink: desktop_mode.Ink = INK) -> list[str]:
    recorder: Any = Recorder()
    widget.draw(recorder, ink)
    return recorder.shown


def current() -> sun.Sun:
    widget = sun.Sun(Rect(0, 0, 880, 600))
    widget.position = MANNHEIM
    widget.written = int(datetime.datetime.now(tz=datetime.UTC).timestamp() * 1000)
    widget.series = sun.series(MANNHEIM.latitude, DAY, sun.DAYS)
    return widget


def test_the_times_and_what_they_come_to_are_on_the_card() -> None:
    shown = texts(current())

    assert "Sun 08:15 – 16:30" in shown
    assert "8 h 15 min of daylight" in shown


# The values are hours. Written as the other charts write theirs, half an hour beside the
# bars was "0.5", with no unit and not a length of time anybody says.
def test_the_scales_are_in_hours_and_minutes() -> None:
    shown = texts(current())

    assert "5 h" in shown
    assert "30 min" in shown


def test_an_old_position_says_so_in_place_of_the_daylight() -> None:
    widget = current()
    widget.written = int((datetime.datetime.now(tz=datetime.UTC) - datetime.timedelta(days=400)).timestamp() * 1000)

    shown = texts(widget)

    assert [text for text in shown if text.startswith("as of ")]
    assert not [text for text in shown if "of daylight" in text]


# The times, the daylight and an old position's day are all text, and an unfocused widget
# has none: each was written by the widget itself, past the chart's own rule.
def test_unfocused_it_has_no_text() -> None:
    unfocused = desktop_mode.ink(desktop_mode.Theme({}), desktop_mode.Mode.UNFOCUSED)
    old = current()
    old.written = 0

    assert texts(current(), unfocused) == []
    assert texts(old, unfocused) == []


def test_without_a_position_it_draws_and_says_that_there_is_none() -> None:
    assert texts(sun.Sun(Rect(0, 0, 880, 600))) == ["Sun", "no position yet"]


class Stream:
    """Stands in for Redis: a stream's entries, handed out after the id asked for."""

    def __init__(self, *measurements: dict) -> None:
        self.entries = [
            (f"{1797600000000 + index}-0".encode(), {b"measurement": json.dumps(measurement).encode()})
            for index, measurement in enumerate(measurements)
        ]

    def xrange(self, name: str, min: str = "-", max: str = "+", count: int | None = None) -> list:
        after = min.removeprefix("(").encode()
        return [entry for entry in self.entries if min == "-" or entry[0] > after]


# The newest entry is the exit server's for as long as a tunnel is up, which is a working
# day. The position has to stay the last one that was the machine's, and keep that one's age.
def test_a_vpn_entry_leaves_the_position_before_it_standing() -> None:
    widget = sun.Sun(Rect(0, 0, 880, 600))
    barcelona = {**ENTRY, "latitude": 41.3888, "sunrise": "08:09:47", "sunset": "17:24:05", "vpn": True}
    widget.redis = Stream(ENTRY, barcelona)  # ty: ignore[invalid-assignment]

    widget.take_sample()

    assert widget.position == MANNHEIM
    assert widget.written == 1797600000000
    assert len(widget.series.values) == sun.DAYS + 1
    assert widget.after == "1797600000001-0"


def test_it_is_focused_while_a_sunrise_or_a_sunset_is_near(monkeypatch: pytest.MonkeyPatch) -> None:
    widget = sun.Sun(Rect(0, 0, 880, 600), focus_near=30)
    widget.redis = Stream(ENTRY)  # ty: ignore[invalid-assignment]
    at = datetime.datetime(2026, 12, 19, 16, 10, tzinfo=HERE)
    monkeypatch.setattr(sun, "clock", lambda _timezone: at)

    widget.take_sample()
    assert widget.alert

    at = datetime.datetime(2026, 12, 19, 16, 40, tzinfo=HERE)
    widget.take_sample()
    assert not widget.alert
