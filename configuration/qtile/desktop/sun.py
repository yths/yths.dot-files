"""When the sun rises and sets, drawn on the desktop: today's two times, and the year's days.

The two times come from the backend's ``location`` stream, which is where the bar's cell
has them from and what the theme switches by. The chart under them is the length of the day
at that place over the last year, which is worked out and not read: the stream has a place
for each hour the machine was on, wherever it was, and no year of any one place. Started
from the qtile directory, so that ``shared`` resolves::

    cd ~/.config/qtile && python -m desktop.sun --focus-near 30
"""

import argparse
import dataclasses
import datetime
import math
import zoneinfo
from collections.abc import Mapping
from typing import Any

import cairocffi as cairo
import shared.measure
import shared.stream
from shared import desktop_mode, level_chart
from shared.desktop_window import DesktopWidget, Rect

STREAM = "location"

#: Seconds between two looks at the stream and at the clock. The stream gets an entry an
#: hour; it is the clock that ``--focus-near`` is judged by, to the minute.
INTERVAL = 60.0

#: A value per day, a bar per week, the last four weeks as the recent period and change
#: counted per four weeks, over a year: every length the day has at a place, once.
DAYS = 364

#: How far under the horizon the sun's centre is when its upper edge is on it, in degrees:
#: its own radius, and what the air bends its light by. What sunrise and sunset are counted
#: from everywhere.
HORIZON = -0.833

#: How old the newest position may be, in seconds, before the widget says which day its
#: times are of. A position is looked up every hour, and none is taken while a VPN is up;
#: past a day the times are another day's, a minute or two from today's.
STALE_AFTER = 24 * 60 * 60

#: How wide the chart is drawn; its height follows from the card's proportions.
WIDTH = 660

MINUTES_A_DAY = 24 * 60


def duration(hours: float) -> str:
    """A length of time to the minute, as it is said: ``8 h 15 min``, ``5 h``, ``30 min``."""
    whole, minutes = divmod(round(hours * 60), 60)
    parts = [f"{whole} h"] if whole else []
    if minutes or not whole:
        parts.append(f"{minutes} min")
    return " ".join(parts)


#: The length of a day is in hours, and so is its change. A step of either scale is
#: written as hours and minutes, and the bars' scale shows no less than a quarter of an hour
#: a step: near the equator a week changes the day by a minute, which is to stay small.
CHART = level_chart.Settings(
    steps=DAYS,
    bucket=7,
    recent_steps=28,
    steps_per_period=28,
    least_change_step=0.25,
    recent_label="4 weeks",
    scale_label=duration,
)


@dataclasses.dataclass(frozen=True)
class Position:
    """Where the machine is, as far as the sun is concerned, and the sun's two times there."""

    latitude: float
    #: On the clock of the place itself, which ``timezone`` names.
    sunrise: datetime.time
    sunset: datetime.time
    timezone: str | None

    @property
    def daylight(self) -> float:
        """Hours from sunrise to sunset."""
        seconds = (_seconds(self.sunset) - _seconds(self.sunrise)) % (MINUTES_A_DAY * 60)
        return seconds / 3600


def _seconds(clock: datetime.time) -> int:
    return clock.hour * 3600 + clock.minute * 60 + clock.second


def reading(measurement: Mapping[str, Any]) -> Position | None:
    """The position in one entry of the stream; None for one that is not the machine's.

    An entry looked up while a VPN tunnel was up has the position of the exit server, and
    the sun's times there. It is passed over, as the bar's cell passes it over, and the
    entry before it stands.
    """
    if measurement.get("vpn"):
        return None
    latitude = shared.measure.number(measurement.get("latitude"))
    if latitude is None or not -90 <= latitude <= 90:
        return None
    rises, sets = measurement.get("sunrise"), measurement.get("sunset")
    if not isinstance(rises, str) or not isinstance(sets, str):
        return None
    try:
        sunrise = datetime.time.fromisoformat(rises)
        sunset = datetime.time.fromisoformat(sets)
    except ValueError:
        return None
    timezone = measurement.get("timezone")
    return Position(latitude, sunrise, sunset, timezone if isinstance(timezone, str) else None)


def clock(timezone: str | None) -> datetime.datetime:
    """Now, on the clock of the place the position is in: the one its times are given on.

    The machine's own clock where the stream names no zone, or one this system does not
    know.
    """
    if timezone:
        try:
            return datetime.datetime.now(zoneinfo.ZoneInfo(timezone))
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):
            pass
    return datetime.datetime.now(tz=datetime.UTC).astimezone()


def daylight(latitude: float, day: datetime.date) -> float:
    """Hours between sunrise and sunset on ``day`` at ``latitude``, in degrees north.

    From the sun's declination that day and the angle the earth turns through while the
    sun is above ``HORIZON``. Within a few minutes of what an almanac has, which is a
    fraction of a pixel on a scale of hours. Where the sun does not set that day it is 24,
    and where it does not rise, 0.
    """
    year = 366 if day.year % 4 == 0 and (day.year % 100 != 0 or day.year % 400 == 0) else 365
    angle = 2 * math.pi * (day.timetuple().tm_yday - 1) / year
    # Spencer's series for the declination, in radians
    declination = (
        0.006918
        - 0.399912 * math.cos(angle)
        + 0.070257 * math.sin(angle)
        - 0.006758 * math.cos(2 * angle)
        + 0.000907 * math.sin(2 * angle)
        - 0.002697 * math.cos(3 * angle)
        + 0.00148 * math.sin(3 * angle)
    )
    north = math.radians(latitude)
    across = math.cos(north) * math.cos(declination)
    up = math.sin(math.radians(HORIZON)) - math.sin(north) * math.sin(declination)
    if not across > 1e-12:
        # At a pole the sun is up for the day or down for it, and nothing in between
        return 24.0 if up < 0 else 0.0
    return math.degrees(math.acos(max(-1.0, min(1.0, up / across)))) * 2 / 15


def series(latitude: float, today: datetime.date, days: int) -> level_chart.Series:
    """The length of every day from ``days`` before ``today`` to ``today``, at ``latitude``."""
    return level_chart.Series(
        [daylight(latitude, today - datetime.timedelta(days=ago)) for ago in range(days, -1, -1)]
    )


def near(now: datetime.time, position: Position, minutes: float) -> bool:
    """Whether the sun rises or sets within ``minutes`` from ``now``.

    Counted forwards only, and round the clock: the minutes after a sunset are not near
    it, and a sunrise soon after midnight is near at the end of the day before.
    """
    at = _seconds(now) / 60
    return any((_seconds(event) / 60 - at) % MINUTES_A_DAY <= minutes for event in (position.sunrise, position.sunset))


def headline(position: Position | None) -> str:
    """``Sun 08:15 – 16:30``: when it rises and when it sets, as a clock would show both."""
    if position is None:
        return "Sun"
    return f"Sun {position.sunrise:%H:%M} – {position.sunset:%H:%M}"


def age(written: int | None, now: datetime.datetime) -> str:
    """Which day the times are of, when it is not today; empty while the position is current.

    ``written`` is when the newest entry that is the machine's own was written. The
    backend writes none while it cannot look the position up, and none counts while a VPN
    is up, so its age is the only sign that the headline is an earlier day's.
    """
    if written is None:
        return "no position yet"
    last = datetime.datetime.fromtimestamp(written / 1000, tz=datetime.UTC).astimezone(now.tzinfo)
    if (now - last).total_seconds() <= STALE_AFTER:
        return ""
    return f"as of {last:%-d %b}"


class Sun(DesktopWidget):
    name = "sun"

    def __init__(self, rect: Rect, *, focus_near: float | None = None, pinned: bool = False) -> None:
        """``focus_near`` focuses the widget for that many minutes before a sunrise or a sunset."""
        super().__init__(rect, interval=INTERVAL, history=1, pinned=pinned)
        self.focus_near = focus_near
        self.redis = shared.stream.connect()
        #: The newest position that is the machine's own, and when its entry was written.
        self.position: Position | None = None
        self.written: int | None = None
        #: The id of the newest entry read, so that the stream is read once and then added to.
        self.after: str | None = None
        self.series = level_chart.Series(())

    def take_sample(self) -> None:
        """Read what the stream has gained, and bring the year and the verdict up to date."""
        measurements, self.after = shared.stream.read_after(self.redis, STREAM, self.after)
        for written, measurement in measurements:
            taken = reading(measurement)
            if taken is not None:
                self.position, self.written = taken, written
        if self.position is None:
            return
        now = clock(self.position.timezone)
        self.series = series(self.position.latitude, now.date(), DAYS)
        self.alert = self.focus_near is not None and near(now.time(), self.position, self.focus_near)

    def draw(self, ctx: cairo.Context, ink: desktop_mode.Ink) -> None:
        ctx.scale(self.rect.width / level_chart.CARD_WIDTH)
        position = self.position
        now = clock(position.timezone if position else None)
        chart = dataclasses.replace(
            CHART,
            headline=headline(position),
            start_label=f"{now.date() - datetime.timedelta(days=DAYS):%b %Y}" if position else "",
        )
        # A sunrise or a sunset that is near is what to look at now; the chart draws its
        # line as that, and in its own colour otherwise.
        level_chart.draw(ctx, self.series, chart, ink, attention=self.alert)

        # Beside the headline, what its two times come to: the level the line ends at. In
        # its place, when the times are not today's, which day they are of, which is worth
        # knowing and no more: it is what a day behind a VPN looks like as well.
        old = age(self.written, now)
        said = old or (f"{duration(position.daylight)} of daylight" if position else "")
        if said:
            ctx.set_source_rgb(*(ink.notification if old else ink.muted))
            ctx.select_font_face(ink.font_family, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            ctx.set_font_size(12)
            right = level_chart.CARD_WIDTH - level_chart.PAD_X
            ctx.move_to(right - ctx.text_extents(said)[4], level_chart.HEADLINE_BASELINE)
            ctx.show_text(said)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw sunrise, sunset and the length of the day on the desktop.")
    parser.add_argument("--pinned", action="store_true", help="draw it focused always")
    parser.add_argument(
        "--focus-near",
        type=float,
        metavar="MINUTES",
        help="focus it for this many minutes before a sunrise or a sunset, whatever the pointer is doing",
    )
    arguments = parser.parse_args()

    height = round(WIDTH * level_chart.CARD_HEIGHT / level_chart.CARD_WIDTH)
    # Top left, over the portfolio
    Sun(Rect(40, 40, WIDTH, height), focus_near=arguments.focus_near, pinned=arguments.pinned).run()


if __name__ == "__main__":
    main()
