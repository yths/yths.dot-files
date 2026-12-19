"""What the portfolio is worth, drawn on the desktop: its value by day, and how it changed.

Everything comes from the backend's ``portfolio`` stream, which is the record of the
portfolio: one entry every five minutes with the value and what the broker says it has
returned. Started from the qtile directory, so that ``shared`` resolves::

    cd ~/.config/qtile && python -m desktop.portfolio --focus-move 2

It is on the desktop, where anybody near the screen reads it, so it shows no amount unless
asked to with ``--show-amounts``: the shape of the value, its changes in percent, and how
far it stands above what was paid in.
"""

import argparse
import dataclasses
import datetime
import itertools
from collections import deque
from typing import Any

import cairocffi as cairo
import shared.measure
import shared.stream
from shared import desktop_mode, level_chart
from shared.desktop_window import DesktopWidget, Rect

STREAM = "portfolio"

#: Seconds between two looks at the stream, which gets an entry every five minutes.
INTERVAL = 60.0

#: A value per day, a bar per week, the last four weeks as the recent period and change
#: counted per four weeks. Change is a ratio, as for anything that compounds.
#:
#: ``steps`` is the most that is shown: 39 weeks, which the stream's cap of about 300 days
#: still holds. The chart spans its width over however much of that there is a record of.
CHART = level_chart.Settings(
    steps=273,
    bucket=7,
    recent_steps=28,
    steps_per_period=28,
    percent=True,
    prefix="€",
    recent_label="4 weeks",
)

#: How far the value has to move in a day before ``--focus-unusual`` counts it, whatever
#: the deviation says: one percent.
LEAST_UNUSUAL = 0.01

#: How old the newest entry may be, in seconds, before the figure is said to be old. The
#: backend writes nothing while it cannot reach the broker, so this is four missed entries.
STALE_AFTER = 20 * 60

#: The backend's reason for having no figure, in words. One it adds later is shown as it
#: is spelled, which is still better than nothing.
REASONS = {
    "login_required": "sign in again: sc login",
    "not_installed": "sc is not installed",
    "keyring_unavailable": "the keyring is locked",
    "no_portfolio_selected": "no portfolio selected",
    "bad_response": "the broker's answer was not readable",
    "error": "the broker reported an error",
}

#: How wide the chart is drawn; its height follows from the card's proportions.
WIDTH = 660


@dataclasses.dataclass(frozen=True)
class Reading:
    """One answer of the broker: what the portfolio was worth, and what had been paid in."""

    total: float
    #: The value less everything it has returned since the start. None where the broker
    #: gave no such return.
    paid_in: float | None


def reading(measurement: dict[str, Any]) -> Reading | None:
    """The figures in one entry of the stream; None for an entry that reports a failure."""
    total = shared.measure.number(measurement.get("total"))
    if measurement.get("available") is not True or total is None:
        return None
    returns = measurement.get("returns")
    returned = shared.measure.number(returns.get("max")) if isinstance(returns, dict) else None
    return Reading(total, None if returned is None else total - returned)


def day_of(written: int) -> datetime.date:
    """The day, here, on which an entry written at ``written`` milliseconds was written."""
    return datetime.datetime.fromtimestamp(written / 1000, tz=datetime.UTC).astimezone().date()


def series(days: dict[datetime.date, Reading], today: datetime.date, most: int) -> level_chart.Series:
    """A value for every day from the first recorded one to ``today``, at most ``most`` steps.

    A day is worth what the last entry written on it said. A day without an entry — the
    machine was off — is worth what the day before was: the record has to be evenly spaced,
    and the last known value is what the portfolio would have been shown as.

    What was paid in that day is the rise in the amount paid in, and is left out of the
    day's change. Where that amount is not known for both days, nothing is left out.
    """
    if not days:
        return level_chart.Series(())
    day = max(min(days), today - datetime.timedelta(days=most))
    # The record may start before the days shown: the first of those then starts from it
    known = days[max(recorded for recorded in days if recorded <= day)]
    readings = []
    while day <= today:
        known = days.get(day, known)
        readings.append(known)
        day += datetime.timedelta(days=1)
    paid_in = [each.paid_in for each in readings]
    flows = [0.0] + [
        after - before if before is not None and after is not None else 0.0
        for before, after in itertools.pairwise(paid_in)
    ]
    return level_chart.Series([each.total for each in readings], paid_in, flows)


def gain(latest: Reading | None) -> str:
    """How far the value stands above what was paid in, or below it, as ``+7.2%``.

    What the headline says when amounts are not shown. Empty where it cannot be said: no
    reading yet, or one without the amount paid in.
    """
    if latest is None or not latest.paid_in or latest.paid_in < 0:
        return ""
    return f"{latest.total / latest.paid_in - 1:+.1%}".replace("-", "−")


def note(problem: str | None, written: int | None, now: datetime.datetime) -> str:
    """What is wrong with the figure, in a few words; empty when nothing is.

    ``problem`` is the reason the newest entry gives for having no figure, and ``written``
    when the newest entry was written. An entry that is old means the backend has not
    reached the broker since, or is not running.
    """
    if problem is not None:
        return REASONS.get(problem, problem.replace("_", " "))
    if written is None:
        return "no reading yet"
    last = datetime.datetime.fromtimestamp(written / 1000, tz=datetime.UTC).astimezone(now.tzinfo)
    if (now - last).total_seconds() <= STALE_AFTER:
        return ""
    return f"no reading since {last:%H:%M}" if last.date() == now.date() else f"no reading since {last:%-d %b}"


class Portfolio(DesktopWidget):
    name = "portfolio"

    def __init__(
        self,
        rect: Rect,
        *,
        focus_when: desktop_mode.Condition | None = None,
        pinned: bool = False,
        private: bool = True,
    ) -> None:
        """``focus_when`` judges the change of each day, as a ratio, the newest last.

        ``private`` keeps every amount off the screen, in every mode.
        """
        super().__init__(rect, interval=INTERVAL, history=CHART.steps + 1, focus_when=focus_when, pinned=pinned)
        self.private = private
        self.redis = shared.stream.connect()
        #: The last reading of each day there is a record of.
        self.days: dict[datetime.date, Reading] = {}
        self.series = level_chart.Series(())
        #: The id of the newest entry read, so that the record is read once and then added to.
        self.after: str | None = None
        #: When the newest entry was written, and the reason it gives if it has no figure.
        self.written: int | None = None
        self.problem: str | None = None

    def take_sample(self) -> None:
        """Read what the stream has gained, and bring the days and the verdict up to date."""
        measurements, self.after = shared.stream.read_after(self.redis, STREAM, self.after)
        for written, measurement in measurements:
            figures = reading(measurement)
            if figures is not None:
                self.days[day_of(written)] = figures
            reason = measurement.get("reason")
            self.problem = None if figures is not None else reason if isinstance(reason, str) else "bad_response"
            self.written = written

        today = datetime.datetime.now(tz=datetime.UTC).astimezone().date()
        self.series = series(self.days, today, CHART.steps)
        self.values = deque(self.series.values, maxlen=CHART.steps + 1)
        numbers = level_chart.model(self.series, CHART)
        self.alert = self.focus_when is not None and numbers is not None and self.focus_when(numbers.changes)

    def draw(self, ctx: cairo.Context, ink: desktop_mode.Ink) -> None:
        ctx.scale(self.rect.width / level_chart.CARD_WIDTH)
        now = datetime.datetime.now(tz=datetime.UTC).astimezone()
        steps = len(self.series.values) - 1
        chart = dataclasses.replace(
            CHART,
            # The record spans the chart's width, however long it is yet
            steps=max(1, steps),
            start_label=f"{now.date() - datetime.timedelta(days=steps):%-d %b}" if steps > 0 else "",
        )
        if self.private:
            # The two places an amount is written: the headline, and the level's scale
            latest = self.days[max(self.days)] if self.days else None
            chart = dataclasses.replace(chart, headline=gain(latest), level_scale=False)
        level_chart.draw(ctx, self.series, chart, ink, attention=self.alert)

        # The one thing the chart has no mark for: a figure that is not current. Something
        # broken that stays so until it is mended, so it is drawn as a warning.
        wrong = note(self.problem, self.written, now)
        if wrong:
            ctx.set_source_rgb(*ink.warning)
            ctx.select_font_face(ink.font_family, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            ctx.set_font_size(12)
            right = level_chart.CARD_WIDTH - level_chart.PAD_X
            ctx.move_to(right - ctx.text_extents(wrong)[4], level_chart.HEADLINE_BASELINE)
            ctx.show_text(wrong)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw the portfolio's value on the desktop.")
    parser.add_argument("--pinned", action="store_true", help="draw it focused always")
    parser.add_argument(
        "--show-amounts",
        action="store_true",
        help="show the value in euros and the scale it is drawn on; without it no amount is on the screen",
    )
    condition = parser.add_mutually_exclusive_group()
    condition.add_argument(
        "--focus-move",
        type=float,
        metavar="PERCENT",
        help="focus it while the value has moved this much since yesterday, up or down, whatever the pointer is doing",
    )
    condition.add_argument(
        "--focus-unusual",
        action="store_true",
        help="focus it while the move since yesterday is far from what a day's move has been",
    )
    arguments = parser.parse_args()

    focus_when = None
    if arguments.focus_move is not None:
        focus_when = desktop_mode.beyond(arguments.focus_move / 100)
    elif arguments.focus_unusual:
        focus_when = desktop_mode.unusual(least=LEAST_UNUSUAL)

    height = round(WIDTH * level_chart.CARD_HEIGHT / level_chart.CARD_WIDTH)
    # Under the sun's chart, which is at the same left edge
    Portfolio(
        Rect(40, 40 + height + 40, WIDTH, height),
        focus_when=focus_when,
        pinned=arguments.pinned,
        private=not arguments.show_amounts,
    ).run()


if __name__ == "__main__":
    main()
