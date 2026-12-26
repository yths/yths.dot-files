"""The portfolio on the desktop: what is taken from the stream's entries, the day-by-day
record made of them, and what is said when the figure is not current."""

import datetime
import os
import time
from collections.abc import Iterator
from typing import Any

import pytest
from desktop import portfolio
from desktop.portfolio import Reading
from shared import desktop_mode
from shared.desktop_window import Rect

INK = desktop_mode.ink(desktop_mode.Theme({}), desktop_mode.Mode.FOCUSED)

DAY = datetime.date(2026, 12, 19)
HERE = datetime.timezone(datetime.timedelta(hours=1))
NOW = datetime.datetime(2026, 12, 19, 12, 0, tzinfo=HERE)


def ago(**duration: float) -> int:
    return int((NOW - datetime.timedelta(**duration)).timestamp() * 1000)


def days_ago(count: int) -> datetime.date:
    return DAY - datetime.timedelta(days=count)


def test_a_reading_is_the_value_and_what_was_paid_in() -> None:
    measurement = {"available": True, "total": 48250.4, "returns": {"max": 3250.4, "one_week": 410.25}}

    figures = portfolio.reading(measurement)

    assert figures is not None
    assert figures.total == 48250.4
    assert figures.paid_in == pytest.approx(45000.0)


# The broker leaves a timeframe out when the portfolio is younger than it; without the one
# since the start there is no amount paid in, and that must not cost the value as well.
@pytest.mark.parametrize("returns", [{}, {"max": None}, None, "n/a"])
def test_a_reading_without_the_return_since_the_start_still_has_its_value(returns: object) -> None:
    assert portfolio.reading({"available": True, "total": 100.0, "returns": returns}) == Reading(100.0, None)


# An entry that reports a failure carries no figure. Read as one, a week without a sign-in
# was a week at a value of nothing.
@pytest.mark.parametrize(
    "measurement",
    [{"available": False, "reason": "login_required"}, {"total": 100.0}, {"available": True, "total": "n/a"}, {}],
)
def test_an_entry_that_reports_a_failure_is_not_a_reading(measurement: dict) -> None:
    assert portfolio.reading(measurement) is None


# The chart needs evenly spaced values, and the machine is off at night and on some days.
def test_a_day_without_an_entry_is_worth_what_the_day_before_was() -> None:
    days = {days_ago(4): Reading(100.0, 90.0), days_ago(1): Reading(110.0, 90.0)}

    series = portfolio.series(days, DAY, most=273)

    assert list(series.values) == [100.0, 100.0, 100.0, 110.0, 110.0]


# A deposit raises the value by itself. Left in the change, the day it arrived was the
# best day the portfolio ever had.
def test_what_was_paid_in_on_a_day_is_left_out_of_that_days_change() -> None:
    days = {
        days_ago(2): Reading(1000.0, 900.0),
        days_ago(1): Reading(1300.0, 1150.0),
        DAY: Reading(1313.0, 1150.0),
    }

    series = portfolio.series(days, DAY, most=273)

    assert list(series.flows) == [0.0, 250.0, 0.0]
    assert list(series.references) == [900.0, 1150.0, 1150.0]


# Where the amount paid in is unknown on either day, its "rise" is not a deposit.
def test_nothing_is_left_out_where_the_amount_paid_in_is_not_known() -> None:
    days = {days_ago(1): Reading(1000.0, None), DAY: Reading(1300.0, 1150.0)}

    assert list(portfolio.series(days, DAY, most=273).flows) == [0.0, 0.0]


# The stream holds more days than the chart shows; the oldest shown has to be the value
# of that day, not the value of the first day ever recorded.
def test_a_record_longer_than_the_chart_is_cut_at_its_old_end() -> None:
    days = {days_ago(count): Reading(float(count), None) for count in (10, 5, 0)}

    series = portfolio.series(days, DAY, most=3)

    assert list(series.values) == [5.0, 5.0, 5.0, 0.0]


def test_no_record_is_no_series() -> None:
    assert list(portfolio.series({}, DAY, most=273).values) == []


# What the headline says when amounts are hidden: a ratio gives away no amount.
def test_the_gain_is_the_value_against_what_was_paid_in() -> None:
    assert portfolio.gain(Reading(48250.4, 45000.0)) == "+7.2%"
    assert portfolio.gain(Reading(950.0, 1000.0)) == "−5.0%"


# Without the amount paid in there is nothing to set the value against, and the amount
# itself must not stand in for it.
@pytest.mark.parametrize("latest", [None, Reading(1000.0, None), Reading(1000.0, 0.0), Reading(1000.0, -5.0)])
def test_the_gain_says_nothing_where_it_cannot_be_worked_out(latest: Reading | None) -> None:
    assert portfolio.gain(latest) == ""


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


def texts(*, private: bool) -> list[str]:
    widget = portfolio.Portfolio(Rect(0, 0, 880, 600), private=private)
    widget.days = {days_ago(count): Reading(48250.4 - count, 45000.0) for count in range(40)}
    widget.series = portfolio.series(widget.days, datetime.datetime.now().astimezone().date(), portfolio.CHART.steps)
    widget.written = int(datetime.datetime.now(tz=datetime.UTC).timestamp() * 1000)
    recorder: Any = Recorder()
    widget.draw(recorder, INK)
    return recorder.shown


# The widget is on the desktop, in view of whoever stands behind the chair. By default not
# one piece of its text may be an amount: not the headline, and not the scale beside it.
def test_no_amount_is_on_the_screen_unless_asked_for() -> None:
    shown = texts(private=True)

    assert "+7.2%" in shown
    assert not [text for text in shown if "€" in text]
    assert not [text for text in shown if "48,2" in text or "20k" in text]


# The note beside the headline is the widget's own text and not the chart's. Unfocused,
# "no reading since ..." stood alone on the wallpaper after everything else had gone.
def test_unfocused_not_even_what_is_wrong_is_written() -> None:
    widget = portfolio.Portfolio(Rect(0, 0, 880, 600), private=False)
    widget.days = {days_ago(count): Reading(48250.4 - count, 45000.0) for count in range(40)}
    widget.series = portfolio.series(widget.days, DAY, portfolio.CHART.steps)
    widget.problem = "login_required"
    recorder: Any = Recorder()

    widget.draw(recorder, desktop_mode.ink(desktop_mode.Theme({}), desktop_mode.Mode.UNFOCUSED))

    assert recorder.shown == []


def test_asked_for_the_value_and_its_scale_are_shown() -> None:
    shown = texts(private=False)

    assert "€48,250" in shown
    assert "€20k" in shown


def test_a_current_figure_has_nothing_said_about_it() -> None:
    assert portfolio.note(None, ago(minutes=4), NOW) == ""


# The backend writes nothing while it cannot reach the broker, so the only sign of an
# outage is the age of the newest entry. Unsaid, yesterday's value reads as this minute's.
def test_an_old_figure_says_since_when() -> None:
    assert portfolio.note(None, ago(hours=3), NOW) == "no reading since 09:00"
    assert portfolio.note(None, ago(days=2), NOW) == "no reading since 17 Dec"
    assert portfolio.note(None, None, NOW) == "no reading yet"


# The sign-in ends every week by itself; the words have to name what mends it.
def test_a_failure_the_backend_reports_is_said_in_words() -> None:
    assert portfolio.note("login_required", ago(minutes=1), NOW) == "sign in again: sc login"
    assert portfolio.note("a_reason_added_later", ago(minutes=1), NOW) == "a reason added later"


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


# An entry written just before midnight in UTC is already tomorrow's here, east of it.
@pytest.mark.usefixtures("in_berlin")
def test_an_entry_belongs_to_the_day_it_was_written_on_here() -> None:
    written = int(datetime.datetime(2026, 12, 18, 23, 30, tzinfo=datetime.UTC).timestamp() * 1000)

    assert portfolio.day_of(written) == datetime.date(2026, 12, 19)
