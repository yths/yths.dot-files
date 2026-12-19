"""What the scale and the cuff measured, drawn on the desktop: a chart per measure.

Everything comes from the backend's ``withings`` stream, which is the record of every
measurement the account has: an entry for each weigh-in and each blood pressure reading.
Started from the qtile directory, so that ``shared`` resolves::

    cd ~/.config/qtile && python -m desktop.body
    cd ~/.config/qtile && python -m desktop.body --show weight fat muscle pulse

The charts stand one under the other, in the order they are asked for.
"""

import argparse
import bisect
import dataclasses
import datetime
from collections.abc import Mapping, Sequence
from typing import Any

import cairocffi as cairo
import shared.measure
import shared.stream
from shared import desktop_mode, level_chart
from shared.desktop_window import DesktopWidget, Rect

STREAM = "withings"

#: Seconds between two looks at the stream. The backend asks Withings every ten minutes,
#: and a measurement is taken about once a week.
INTERVAL = 300.0

#: How wide a chart is drawn; its height follows from the card's proportions, and the
#: widget's from how many charts it has. Three of this width are about as tall as the sun's
#: chart and the portfolio beside them.
WIDTH = 480

#: The size of the small text on the card. Larger than the chart's own 12, because these
#: charts are narrower than the 660 the other widgets are drawn at: nearly as large on the
#: screen as a label is there, and as large as the margin left of the scales has room for.
LABEL_SIZE = 15.0

#: How old a measure's newest measurement may be, in days, before the chart says when it
#: was taken. Twice the week that usually lies between two.
STALE_AFTER = 14

#: The backend's reason for having no measurements, in words. One it adds later is shown as
#: it is spelled, which is still better than nothing.
REASONS = {
    "not_configured": "no Withings application in credentials.json",
    "login_required": "sign in again: withings_login.py",
    "bad_response": "Withings' answer was not readable",
    "error": "Withings reported an error",
}


@dataclasses.dataclass(frozen=True)
class Measure:
    """One thing the widget can chart, and how the stream's metrics make it."""

    title: str
    #: The stream's name for what is measured.
    metric: str
    suffix: str
    #: Whether it is shown as a share of the weight of the same weigh-in, in percent. The
    #: stream has muscle, water and bone as kilograms; fat it has both ways.
    of_weight: bool = False
    #: The change in a week that is still the device's spread and the time of day, not the
    #: body's. The bars' scale shows no less than this per step, so that such a change stays
    #: small, and ``--focus-unusual`` counts nothing under twice this.
    noise: float = 0.5
    #: Decimals in the headline: what the device itself shows.
    decimals: int = 1
    #: The unit beside the scales, where it is not the headline's. The margin there holds
    #: a figure and two or three characters; a longer unit is read off the headline.
    scale_suffix: str | None = None


#: By the name each is asked for with. Change is an amount for all of them, in the
#: measure's own unit: kilograms, points of a share, beats.
MEASURES = {
    "weight": Measure("Weight", "weight", " kg"),
    "fat": Measure("Fat", "fat_ratio", "%"),
    "muscle": Measure("Muscle", "muscle_mass", "%", of_weight=True),
    "water": Measure("Water", "hydration", "%", of_weight=True),
    "bone": Measure("Bone", "bone_mass", " kg", noise=0.1),
    "pulse": Measure("Pulse", "heart_rate", " bpm", noise=5.0, decimals=0, scale_suffix=""),
    "systolic": Measure("Systolic", "systolic", " mmHg", noise=5.0, decimals=0, scale_suffix=""),
    "diastolic": Measure("Diastolic", "diastolic", " mmHg", noise=5.0, decimals=0, scale_suffix=""),
}

#: What is shown when nothing is asked for.
DEFAULT = ("weight", "fat", "muscle")

#: A value per day, a bar per week, the last four weeks as the recent period and change
#: counted per four weeks, over a year at most.
DAYS = 364


def chart(measure: Measure) -> level_chart.Settings:
    """The chart ``measure`` is drawn as."""
    return level_chart.Settings(
        steps=DAYS,
        bucket=7,
        recent_steps=28,
        steps_per_period=28,
        least_change_step=measure.noise,
        title=measure.title,
        # The headline is written here, so this is the unit beside the scales alone
        suffix=measure.suffix if measure.scale_suffix is None else measure.scale_suffix,
        recent_label="4 weeks",
        label_size=LABEL_SIZE,
    )


def _taken(metrics: Mapping[str, Any], name: str) -> tuple[float, datetime.datetime] | None:
    """The value the stream has for ``name`` and when it was measured; None without both."""
    metric = metrics.get(name)
    if not isinstance(metric, Mapping):
        return None
    value = shared.measure.number(metric.get("value"))
    try:
        measured = datetime.datetime.fromisoformat(metric.get("measured_at"))
    except (TypeError, ValueError):
        return None
    # A time without a zone is not a moment, and guessing one moves a weigh-in by a day
    if value is None or measured.tzinfo is None:
        return None
    return value, measured


def reading(measure: Measure, measurement: Mapping[str, Any]) -> tuple[datetime.date, float] | None:
    """What one entry of the stream says ``measure`` is, and the day, here, it was measured.

    An entry is the state of the account, not one measurement: every metric is there with
    its own time, and most entries repeat most of them. None for an entry that reports a
    failure or does not have the metric.

    A share of the weight is taken of the weight of the same weigh-in. Where the newest
    weight is of another one — a weigh-in the scale got no composition from — there is no
    share to give: that day's weight against last week's muscle is not a measurement.
    """
    metrics = measurement.get("metrics")
    if measurement.get("available") is not True or not isinstance(metrics, Mapping):
        return None
    taken = _taken(metrics, measure.metric)
    if taken is None:
        return None
    value, measured = taken
    if measure.of_weight:
        weight = _taken(metrics, "weight")
        if weight is None or weight[1] != measured or not weight[0] > 0:
            return None
        value = value / weight[0] * 100
    return measured.astimezone().date(), value


def series(days: Mapping[datetime.date, float], today: datetime.date, most: int) -> level_chart.Series:
    """A value for every day from the first measured one to ``today``, at most ``most`` steps.

    The record has to be evenly spaced, and a measurement is taken once a week or so. A day
    between two measurements is on the straight line between them: a body does not change
    on the morning it is weighed, and a bar is then the change over its week, whichever
    day of it the scale was stood on. A day after the newest one is worth the newest.
    """
    if not days:
        return level_chart.Series(())
    measured = sorted(days)
    day = max(measured[0], today - datetime.timedelta(days=most))
    values = []
    while day <= today:
        at = bisect.bisect_right(measured, day)
        # There is one before or on every day shown: the first is no earlier than the record
        before = measured[at - 1]
        if at == len(measured) or before == day:
            values.append(days[before])
        else:
            after = measured[at]
            part = (day - before).days / (after - before).days
            values.append(days[before] + (days[after] - days[before]) * part)
        day += datetime.timedelta(days=1)
    return level_chart.Series(values)


def headline(measure: Measure, value: float | None) -> str:
    """``Weight 70.4 kg``: the newest measurement, as exactly as the device shows it."""
    if value is None:
        return measure.title
    return f"{measure.title} {value:.{measure.decimals}f}{measure.suffix}"


def age(measured: datetime.date | None, today: datetime.date) -> str:
    """Since when a measure has not been measured, in a few words; empty while it is current.

    The chart's line runs on level to today's edge whatever the newest measurement's age,
    so an old one has to be said.
    """
    if measured is None:
        return "not measured yet"
    days = (today - measured).days
    if days <= STALE_AFTER:
        return ""
    # Past most of a year the day and month alone would read as this year's
    return f"last measured {measured:%-d %b}" if days < 300 else f"last measured {measured:%b %Y}"


def problem(reason: str | None) -> str:
    """Why the backend has no measurements, in a few words; empty when it has them."""
    if reason is None:
        return ""
    return REASONS.get(reason, reason.replace("_", " "))


class Body(DesktopWidget):
    name = "body"

    def __init__(
        self,
        rect: Rect,
        measures: Sequence[Measure],
        *,
        focus_unusual: bool = False,
        pinned: bool = False,
    ) -> None:
        """``measures`` are charted from the top down, each on an equal part of ``rect``.

        ``focus_unusual`` focuses the widget while the change of the last week, of any of
        them, is far from what a week's change has been.
        """
        super().__init__(rect, interval=INTERVAL, history=1, pinned=pinned)
        self.measures = tuple(measures)
        self.conditions = [
            desktop_mode.unusual(least=2 * measure.noise) if focus_unusual else None for measure in self.measures
        ]
        self.redis = shared.stream.connect()
        #: For each measure, its value on every day it was measured.
        self.days: list[dict[datetime.date, float]] = [{} for _ in self.measures]
        self.series = [level_chart.Series(()) for _ in self.measures]
        #: For each measure, whether its condition holds: which chart is to be looked at.
        self.alerts = [False for _ in self.measures]
        #: The id of the newest entry read, so that the record is read once and then added to.
        self.after: str | None = None
        #: The reason the newest entry gives, if it has no measurements.
        self.reason: str | None = None

    def take_sample(self) -> None:
        """Read what the stream has gained, and bring the days and the verdicts up to date."""
        measurements, self.after = shared.stream.read_after(self.redis, STREAM, self.after)
        for _, measurement in measurements:
            for days, measure in zip(self.days, self.measures, strict=True):
                taken = reading(measure, measurement)
                if taken is not None:
                    days[taken[0]] = taken[1]
            if measurement.get("available") is True:
                self.reason = None
            else:
                reason = measurement.get("reason")
                self.reason = reason if isinstance(reason, str) else "bad_response"

        today = datetime.datetime.now(tz=datetime.UTC).astimezone().date()
        self.series = [series(days, today, DAYS) for days in self.days]
        for index, (measure, condition) in enumerate(zip(self.measures, self.conditions, strict=True)):
            numbers = level_chart.model(self.series[index], chart(measure))
            self.alerts[index] = (
                condition is not None and numbers is not None and condition([bar.change for bar in numbers.bars])
            )
        self.alert = any(self.alerts)

    def draw(self, ctx: cairo.Context, ink: desktop_mode.Ink) -> None:
        scale = self.rect.width / level_chart.CARD_WIDTH
        today = datetime.datetime.now(tz=datetime.UTC).astimezone().date()
        for row, measure in enumerate(self.measures):
            days, values = self.days[row], self.series[row].values
            steps = len(values) - 1
            settings = dataclasses.replace(
                chart(measure),
                # The record spans the chart's width, however long it is yet
                steps=max(1, steps),
                start_label=f"{today - datetime.timedelta(days=steps):%b %Y}" if steps > 0 else "",
                headline=headline(measure, days[max(days)] if days else None),
            )
            ctx.save()
            ctx.translate(0, row * level_chart.CARD_HEIGHT * scale)
            ctx.scale(scale)
            level_chart.draw(ctx, self.series[row], settings, ink, attention=self.alerts[row])

            # What the chart has no mark for. That the backend has no measurements is
            # something broken, said once, on the first chart; that a measure has not been
            # taken for a while is worth knowing and no more.
            broken = problem(self.reason) if row == 0 else ""
            said = broken or age(max(days) if days else None, today)
            if said:
                ctx.set_source_rgb(*(ink.warning if broken else ink.notification))
                ctx.select_font_face(ink.font_family, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
                ctx.set_font_size(LABEL_SIZE)
                right = level_chart.CARD_WIDTH - level_chart.PAD_X
                ctx.move_to(right - ctx.text_extents(said)[4], level_chart.HEADLINE_BASELINE)
                ctx.show_text(said)
            ctx.restore()


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw the body's measurements on the desktop.")
    parser.add_argument(
        "--show",
        nargs="+",
        choices=MEASURES,
        default=DEFAULT,
        metavar="MEASURE",
        help=f"what to chart, from the top down: {', '.join(MEASURES)} (default: {' '.join(DEFAULT)})",
    )
    parser.add_argument("--pinned", action="store_true", help="draw it focused always")
    parser.add_argument(
        "--focus-unusual",
        action="store_true",
        help="focus it while the last week's change of a measure is far from what a week's change has been",
    )
    arguments = parser.parse_args()

    measures = [MEASURES[name] for name in arguments.show]
    height = round(WIDTH * level_chart.CARD_HEIGHT / level_chart.CARD_WIDTH)
    # Right of the sun's chart and the portfolio, which are 660 wide at a left edge of 40
    Body(
        Rect(40 + 660 + 40, 40, WIDTH, height * len(measures)),
        measures,
        focus_unusual=arguments.focus_unusual,
        pinned=arguments.pinned,
    ).run()


if __name__ == "__main__":
    main()
