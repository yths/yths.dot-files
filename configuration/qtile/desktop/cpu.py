"""CPU load over the last five minutes, drawn on the desktop: its level, and how it changed.

Started from the qtile directory, so that ``shared`` resolves::

    cd ~/.config/qtile && python -m desktop.cpu --focus-above 90
"""

import argparse
import dataclasses

import cairocffi as cairo
from shared import desktop_mode, level_chart
from shared.desktop_window import DesktopWidget, Rect

#: Idle and total jiffies, as ``/proc/stat`` counts them since boot.
CpuTimes = tuple[float, float]

#: How far from its recent mean the load has to be before ``--focus-unusual`` counts it,
#: whatever the deviation says: a quarter of the machine, in percent like every value here.
LEAST_UNUSUAL = 25.0

#: Seconds between two samples, which is one step of the chart.
INTERVAL = 2.0

#: Five minutes in steps of two seconds: a bar per ten seconds, thirty of them, the last
#: minute as the recent period, and change counted per minute.
#:
#: Load is a share of the machine, so its scale ends at all of it and does not stretch to
#: whatever the busiest moment was: 3 % must not look like 100 %. Change is in points of
#: that share and not a ratio, because the level is near zero most of the time. The bars'
#: scale never goes below five points a step, or an idle machine's flicker would fill it.
CHART = level_chart.Settings(
    steps=150,
    bucket=5,
    recent_steps=30,
    steps_per_period=30,
    level_max=100.0,
    least_change_step=5.0,
    suffix="%",
    title="CPU",
    start_label="5 min ago",
    recent_label="1 min",
)

#: How wide the chart is drawn; its height follows from the card's proportions.
WIDTH = 660


def read_cpu_times() -> CpuTimes | None:
    """The counters for all cores together, or None if they cannot be read."""
    try:
        with open("/proc/stat", encoding="utf-8") as f:
            parts = [float(x) for x in f.readline().split()[1:]]
    except (OSError, ValueError):
        return None
    if len(parts) < 4:
        return None
    return parts[3] + (parts[4] if len(parts) > 4 else 0.0), sum(parts)


def busy_fraction(before: CpuTimes, after: CpuTimes) -> float | None:
    """The share of the time between two readings that was not idle, from 0 to 1.

    None when no time passed between them, which is two reads within one jiffy and says
    nothing about load.
    """
    d_idle = after[0] - before[0]
    d_total = after[1] - before[1]
    if d_total <= 0:
        return None
    return max(0.0, min(1.0, 1.0 - d_idle / d_total))


class CpuGraph(DesktopWidget):
    name = "cpu"

    def __init__(
        self,
        rect: Rect,
        *,
        chart: level_chart.Settings = CHART,
        focus_when: desktop_mode.Condition | None = None,
        pinned: bool = False,
    ) -> None:
        super().__init__(rect, interval=INTERVAL, history=chart.steps + 1, focus_when=focus_when, pinned=pinned)
        self.chart = chart
        # Load is a difference between two readings, so the first sample needs one to
        # measure from: without it the chart would open on a figure that was never measured.
        self.times = read_cpu_times()

    def sample(self) -> float | None:
        """The load since the last sample, in percent."""
        before, self.times = self.times, read_cpu_times()
        if before is None or self.times is None:
            return None
        busy = busy_fraction(before, self.times)
        return None if busy is None else busy * 100

    def draw(self, ctx: cairo.Context, ink: desktop_mode.Ink) -> None:
        ctx.scale(self.rect.width / level_chart.CARD_WIDTH)
        # Load past the level it was given is what to look at now; the chart draws the
        # level line as that, and in its own colour otherwise.
        level_chart.draw(ctx, level_chart.Series(self.values), self.chart, ink, attention=self.alert)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw a graph of CPU load on the desktop.")
    parser.add_argument("--pinned", action="store_true", help="draw it focused always")
    condition = parser.add_mutually_exclusive_group()
    condition.add_argument(
        "--focus-above",
        type=float,
        metavar="PERCENT",
        help="focus it while the load is at or over this, whatever the pointer is doing; drawn as a line",
    )
    condition.add_argument(
        "--focus-unusual",
        action="store_true",
        help="focus it while the load is far from what it has been over the last five minutes",
    )
    arguments = parser.parse_args()

    chart, focus_when = CHART, None
    if arguments.focus_above is not None:
        focus_when = desktop_mode.above(arguments.focus_above)
        # The level somebody chose is what the load is to be compared with
        chart = dataclasses.replace(CHART, reference=arguments.focus_above)
    elif arguments.focus_unusual:
        focus_when = desktop_mode.unusual(least=LEAST_UNUSUAL)

    height = round(WIDTH * level_chart.CARD_HEIGHT / level_chart.CARD_WIDTH)
    CpuGraph(Rect(40, 40, WIDTH, height), chart=chart, focus_when=focus_when, pinned=arguments.pinned).run()


if __name__ == "__main__":
    main()
