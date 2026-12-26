"""The body's measurements on the desktop: what is taken from the stream's entries, the
day-by-day record made of them, and what is said about a measure that is not current.

Every figure here is made up."""

import datetime
import os
import time
from collections.abc import Iterator
from typing import Any

import pytest
import shared.stream
from desktop import body
from shared import desktop_mode
from shared.desktop_window import Rect

INK = desktop_mode.ink(desktop_mode.Theme({}), desktop_mode.Mode.FOCUSED)

DAY = datetime.date(2026, 12, 19)
MORNING = datetime.datetime(2026, 12, 19, 6, 30, tzinfo=datetime.UTC)

WEIGHT, FAT, MUSCLE, PULSE = (body.MEASURES[name] for name in ("weight", "fat", "muscle", "pulse"))


def days_ago(count: int) -> datetime.date:
    return DAY - datetime.timedelta(days=count)


def entry(taken: dict[str, tuple[float, datetime.datetime]]) -> dict[str, Any]:
    """An entry as the backend writes it: each metric with its value and its own time."""
    metrics = {name: {"value": value, "measured_at": at.isoformat()} for name, (value, at) in taken.items()}
    return {"available": True, "measured_at": max(at for _, at in taken.values()).isoformat(), "metrics": metrics}


@pytest.fixture
def in_berlin() -> Iterator[None]:
    """The process's timezone set to Berlin's, and put back as it was afterwards."""
    before = os.environ.get("TZ")
    os.environ["TZ"] = "Europe/Berlin"
    time.tzset()
    yield
    if before is None:
        del os.environ["TZ"]
    else:
        os.environ["TZ"] = before
    time.tzset()


def test_a_reading_is_the_metric_and_the_day_it_was_measured() -> None:
    measurement = entry({"weight": (70.4, MORNING), "fat_ratio": (20.5, MORNING)})

    assert body.reading(WEIGHT, measurement) == (DAY, 70.4)
    assert body.reading(FAT, measurement) == (DAY, 20.5)


# The stream has muscle in kilograms, and the widget is asked for the share.
def test_muscle_is_its_share_of_the_weight_it_was_measured_with() -> None:
    measurement = entry({"weight": (70.0, MORNING), "muscle_mass": (31.5, MORNING)})

    assert body.reading(MUSCLE, measurement) == (DAY, pytest.approx(45.0))


# An entry is the state of the account, so after a weigh-in the scale got no composition
# from, it holds the new weight beside last week's muscle. Divided, that was a share nobody
# measured, dated a week before the weight it used.
def test_a_share_is_not_made_of_two_weigh_ins() -> None:
    week_before = MORNING - datetime.timedelta(days=7)
    measurement = entry({"weight": (70.0, MORNING), "muscle_mass": (31.5, week_before)})

    assert body.reading(MUSCLE, measurement) is None
    assert body.reading(WEIGHT, measurement) == (DAY, 70.0)


# An entry that reports a failure carries no measurement, and a metric the account never
# had is not in the entry at all. A time without a zone is no moment: guessed at, it moves
# a weigh-in to another day.
@pytest.mark.parametrize(
    "measurement",
    [
        {"available": False, "reason": "login_required"},
        {"available": True},
        {"available": True, "metrics": {}},
        {"available": True, "metrics": {"weight": {"value": "n/a", "measured_at": MORNING.isoformat()}}},
        {"available": True, "metrics": {"weight": {"value": 70.0}}},
        {"available": True, "metrics": {"weight": {"value": 70.0, "measured_at": "2026-12-19T06:30:00"}}},
        {"metrics": {"weight": {"value": 70.0, "measured_at": MORNING.isoformat()}}},
    ],
)
def test_an_entry_without_the_measurement_is_not_a_reading(measurement: dict) -> None:
    assert body.reading(WEIGHT, measurement) is None


# The backend learns of a weigh-in up to ten minutes after it, and of one that is put in
# afterwards years after it; and a time in UTC just before midnight is tomorrow's here.
@pytest.mark.usefixtures("in_berlin")
def test_a_measurement_belongs_to_the_day_it_was_taken_on_here() -> None:
    late = datetime.datetime(2026, 12, 18, 23, 30, tzinfo=datetime.UTC)

    assert body.reading(WEIGHT, entry({"weight": (70.0, late)})) == (DAY, 70.0)


# A scale is stood on once a week. Held level until the next weigh-in, a week's change
# landed whole on one day, and a bar showed two weigh-ins or none depending on the weekday.
def test_a_day_between_two_measurements_is_on_the_line_between_them() -> None:
    days = {days_ago(4): 70.0, DAY: 72.0}

    assert list(body.series(days, DAY, most=364).values) == pytest.approx([70.0, 70.5, 71.0, 71.5, 72.0])


# Nothing is known of the days since, and the chart has to reach today.
def test_a_day_after_the_newest_measurement_is_worth_the_newest() -> None:
    assert list(body.series({days_ago(3): 70.0}, DAY, most=364).values) == [70.0, 70.0, 70.0, 70.0]


# The record is longer than the chart. Its first day shown is rarely one that was measured,
# and has to be on the line too, not at the first measurement ever taken.
def test_a_record_longer_than_the_chart_is_cut_at_its_old_end() -> None:
    days = {days_ago(10): 0.0, DAY: 10.0}

    assert list(body.series(days, DAY, most=3).values) == pytest.approx([7.0, 8.0, 9.0, 10.0])


def test_no_record_is_no_series() -> None:
    assert list(body.series({}, DAY, most=364).values) == []


# The chart rounds its headline to whole numbers, which is a kilogram either way.
def test_the_headline_is_as_exact_as_the_device() -> None:
    assert body.headline(WEIGHT, 70.44) == "Weight 70.4 kg"
    assert body.headline(MUSCLE, 45.0) == "Muscle 45.0%"
    assert body.headline(PULSE, 57.6) == "Pulse 58 bpm"
    assert body.headline(WEIGHT, None) == "Weight"


def test_a_measure_taken_lately_has_nothing_said_about_it() -> None:
    assert body.age(days_ago(body.STALE_AFTER), DAY) == ""


# The line runs on level to today's edge, so a measure that was given up a year ago looks
# like one that has not moved since.
def test_an_old_measurement_says_when_it_was_taken() -> None:
    assert body.age(days_ago(18), DAY) == "last measured 1 Dec"
    assert body.age(days_ago(400), DAY) == "last measured Nov 2025"
    assert body.age(None, DAY) == "not measured yet"


# The words have to name what mends it.
def test_a_failure_the_backend_reports_is_said_in_words() -> None:
    assert body.problem("login_required") == "sign in again: withings_login.py"
    assert body.problem("a_reason_added_later") == "a reason added later"
    assert body.problem(None) == ""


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


def widget(*names: str, focus_unusual: bool = False) -> body.Body:
    measures = [body.MEASURES[name] for name in names]
    return body.Body(Rect(0, 0, 880, 600 * len(measures)), measures, focus_unusual=focus_unusual)


def weekly(weeks: int, taken: dict[str, float], newest: dict[str, float]) -> list[tuple[int, dict[str, Any]]]:
    """A weigh-in every week up to today as the stream gives them: ``taken``, and ``newest`` today."""
    now = datetime.datetime.now(tz=datetime.UTC)
    entries = []
    for week in range(weeks, -1, -1):
        at = now - datetime.timedelta(weeks=week)
        values = taken if week else newest
        entries.append((int(at.timestamp() * 1000), entry({name: (value, at) for name, value in values.items()})))
    return entries


def sampled(shown: body.Body, entries: list[tuple[int, dict[str, Any]]], monkeypatch: pytest.MonkeyPatch) -> body.Body:
    monkeypatch.setattr(shared.stream, "read_after", lambda *arguments: (entries, "0-0"))
    shown.take_sample()
    return shown


def texts(shown: body.Body) -> list[str]:
    recorder: Any = Recorder()
    shown.draw(recorder, INK)
    return recorder.shown


def test_every_measure_asked_for_has_its_chart(monkeypatch: pytest.MonkeyPatch) -> None:
    steady = {"weight": 70.0, "fat_ratio": 20.5, "muscle_mass": 31.5}

    shown = texts(sampled(widget("weight", "fat", "muscle"), weekly(12, steady, steady), monkeypatch))

    headlines = [text for text in shown if text.split()[0] in ("Weight", "Fat", "Muscle")]
    assert headlines == ["Weight 70.0 kg", "Fat 20.5%", "Muscle 45.0%"]


# The margin left of a scale holds a figure and a short unit. "50 mmHg" ran off the card.
def test_a_long_unit_is_in_the_headline_and_not_beside_the_scales(monkeypatch: pytest.MonkeyPatch) -> None:
    steady = {"systolic": 120.0}

    shown = texts(sampled(widget("systolic"), weekly(12, steady, steady), monkeypatch))

    assert [text for text in shown if "mmHg" in text] == ["Systolic 120 mmHg"]


# One condition for the whole widget lit every line, and the reader had to find the chart.
def test_the_chart_to_look_at_is_the_one_whose_week_was_unusual(monkeypatch: pytest.MonkeyPatch) -> None:
    steady = {"weight": 70.0, "fat_ratio": 20.5}

    entries = weekly(20, steady, steady | {"weight": 75.0})

    shown = sampled(widget("weight", "fat", focus_unusual=True), entries, monkeypatch)

    assert shown.alerts == [True, False]
    assert shown.alert


def test_nothing_is_focused_that_was_not_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    steady = {"weight": 70.0}

    shown = sampled(widget("weight"), weekly(20, steady, {"weight": 75.0}), monkeypatch)

    assert not shown.alert


# The backend's failure is one thing, whatever the number of charts under it.
def test_a_failure_is_said_once_and_until_a_measurement_follows(monkeypatch: pytest.MonkeyPatch) -> None:
    steady = {"weight": 70.0, "fat_ratio": 20.5}
    entries = weekly(12, steady, steady)
    failed = [*entries, (entries[-1][0] + 1, {"available": False, "reason": "login_required"})]

    broken = texts(sampled(widget("weight", "fat"), failed, monkeypatch))
    mended = texts(sampled(widget("weight", "fat"), [*failed, entries[-1]], monkeypatch))

    assert broken.count("sign in again: withings_login.py") == 1
    assert "sign in again: withings_login.py" not in mended
