"""A level over time with its change under it: the chart a desktop widget draws a measure as.

One view answers two questions: where the level stands and how it got there (a line on a
zero-based scale), and what happened lately and whether that is unusual (a bar per stretch
of time, and two bars that set the recent change beside the usual one, with five cells
under each to say which it is). A bracket per panel gives the scale where an axis would,
and the recent period is marked by a thicker line, stronger bars and a heavy piece of the
time axis. On a widget that is unfocused the marks are all there is: the headline, the
labels of the scales and of the time axis, and a widget's note are not written.

The layout is given on a card of 880 by 600 pixels; whoever draws it scales the card as a
whole. The numbers are worked out by ``model`` and drawn by ``draw``, so the first can be
tested without a surface.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import cairocffi as cairo
from shared.desktop_mode import RGB, Ink

#: The card every position below is measured on.
CARD_WIDTH, CARD_HEIGHT = 880, 600

PAD_X = 48
HEADLINE_BASELINE = 82
#: The time axis: where the oldest step would be, and how wide the whole period is.
PLOT_LEFT, PLOT_WIDTH = 92, 600
PLOT_RIGHT = PLOT_LEFT + PLOT_WIDTH
#: The level panel, from the top of its scale down to zero.
LEVEL_TOP, LEVEL_ZERO = 115, 355
#: The bar panel: its zero line, and how far a bar of the full scale reaches from it.
BAR_ZERO, BAR_REACH = 435, 54
AXIS = 513
SUMMARY_LEFTS, SUMMARY_WIDTH = (732, 776), 26

#: How strong a bar outside the recent period is, against one inside it.
PAST = 0.5
#: How strong a pictogram cell is that does not count.
PICTOGRAM_OFF = 0.35


@dataclass(frozen=True)
class Settings:
    """What a measure decides about its chart; nothing else in it is specific to one."""

    #: How many steps the whole period holds. A step is the time between two values. With
    #: fewer values than that the chart grows in from the right; a measure whose record is
    #: to span the width whatever its length gives the length of the record here.
    steps: int
    #: Steps per bar.
    bucket: int
    #: Length of the recent period, in steps.
    recent_steps: int
    #: Steps per unit of time: the summary on the right is the change per one of these, and
    #: the time axis has a tick at each.
    steps_per_period: int
    #: Whether change is a ratio of the level before it, compounded, and not an amount.
    #: An amount is right when the level can be near zero or has a unit people think in.
    percent: bool = False
    #: The top of the level scale, for a measure that has one. Without it the scale ends
    #: just above the highest level shown.
    level_max: float | None = None
    #: The least the bars' scale may show per step of it, so that a measure which is only
    #: flickering is not drawn at full height.
    least_change_step: float = 0.0
    #: A second level on the same scale, drawn as a thin line: what the level is to be
    #: compared with.
    reference: float | None = None
    #: What the level is of, before the figure in the headline.
    title: str = ""
    prefix: str = ""
    suffix: str = ""
    #: Under the left end of the time axis.
    start_label: str = ""
    #: Under the recent period's marker; it has to say ``recent_steps`` as a length of time.
    recent_label: str = ""
    #: Said in place of the level now, by a measure whose amount is not to be shown.
    headline: str | None = None
    #: Whether the level's scale is given. Without it the level is a shape: how it moved,
    #: against zero and against what it is compared with, and not how much it is.
    level_scale: bool = True
    #: How large the labels of the scales and of the time axis are, on the card. A chart
    #: drawn smaller than the others gives a larger one, to be as readable on the screen.
    label_size: float = 12.0
    #: How an amount beside a scale is written, by a measure whose unit is not a decimal
    #: one: half an hour is ``30 min`` and not ``0.5h``. Without it, the figure between
    #: ``prefix`` and ``suffix``, with thousands as a letter.
    scale_label: Callable[[float], str] | None = None


@dataclass(frozen=True)
class Series:
    """What is charted: the level at the end of each step, oldest first and equally spaced."""

    values: Sequence[float]
    #: A second level on the same scale, value for value, drawn as a thin line: what the
    #: level is to be compared with at that moment. None where there is none.
    references: Sequence[float | None] = ()
    #: What was added to the level from outside during each step, or taken out of it, value
    #: for value. It is left out of the change: money paid in is not money earned. The
    #: first one is not looked at, since the first value is where the chart starts.
    flows: Sequence[float] = ()


@dataclass(frozen=True)
class Bar:
    """The change over one bucket, which runs from step ``start`` up to step ``end``."""

    start: int
    end: int
    change: float
    recent: bool


@dataclass(frozen=True)
class Model:
    """Every number the chart shows. Change is a ratio in percent mode, an amount otherwise."""

    #: How many steps there are values for; one less than the values.
    steps: int
    #: The change over each step, with what came from outside left out.
    changes: tuple[float, ...]
    bars: tuple[Bar, ...]
    #: Change over the recent period.
    recent: float
    #: Change per unit of time, averaged over everything there are values for. Over less
    #: than one unit it is the change there was: a rate is not made up from a part of one.
    per_period: float
    level_step: float
    level_max: float
    change_step: float
    change_max: float


def nice_step(x: float) -> float:
    """The smallest of 1, 2, 2.5 and 5 times a power of ten that is at least ``x``."""
    if not x > 0:
        return 1.0
    power = 10.0 ** math.floor(math.log10(x))
    mantissa = x / power
    return next((m for m in (1, 2, 2.5, 5) if mantissa <= m), 10) * power


def _scale(largest: float, step: float) -> float:
    """The scale's top: ``largest`` rounded up to whole steps, and never less than one."""
    return max(1, math.ceil(largest / step)) * step


def model(series: Series, settings: Settings) -> Model | None:
    """The numbers for ``series``; None if it has no values.

    Fewer values than the whole period is the usual case while a widget fills up: there are
    then fewer bars, and the two summaries are of what there is.
    """
    # A list of its own: a widget keeps its values in a deque, which cannot be sliced
    values = list(series.values)
    if not values:
        return None
    n = len(values) - 1
    percent = settings.percent

    # 1. Change per step, with what came from outside taken out as if it arrived at the
    #    step's end. A level of zero has no ratio to the next one; that step counts as none.
    flows = [*series.flows, *[0.0] * len(values)][1 : len(values)]
    own = [after - flow for after, flow in zip(values[1:], flows, strict=True)]
    if percent:
        changes = [(after / before - 1 if before else 0.0) for before, after in zip(values, own, strict=False)]
    else:
        changes = [after - before for before, after in zip(values, own, strict=False)]

    def combine(part: Sequence[float]) -> float:
        return math.prod(1 + change for change in part) - 1 if percent else math.fsum(part)

    # 2. One bar per bucket, aligned to the end so that the newest bar is always complete.
    bars = tuple(
        Bar(
            start=start,
            end=start + settings.bucket,
            change=combine(changes[start : start + settings.bucket]),
            recent=start >= n - settings.recent_steps,
        )
        for start in range(n % settings.bucket, n, settings.bucket)
    )

    # 3. Two summaries on the bars' scale: the recent period, and the whole per unit of time.
    recent = combine(changes[max(0, n - settings.recent_steps) :])
    whole = combine(changes)
    periods = max(1.0, n / settings.steps_per_period)
    per_period = max(0.0, 1 + whole) ** (1 / periods) - 1 if percent else whole / periods

    # 4. Scales. Both start at zero, and the bracket beside each is one step of it.
    references = (settings.reference, *series.references)
    highest = max(*values, *(level for level in references if level is not None), 0.0)
    if settings.level_max is not None:
        level_step, level_max = nice_step(settings.level_max / 4), settings.level_max
    else:
        level_step = nice_step(highest / 4)
        level_max = _scale(highest, level_step)
    unit = 100 if percent else 1
    largest = max(abs(change) for change in (*(bar.change for bar in bars), recent, per_period)) * unit
    change_step = max(nice_step(largest / 2), settings.least_change_step)
    return Model(
        steps=n,
        changes=tuple(changes),
        bars=bars,
        recent=recent,
        per_period=per_period,
        level_step=level_step,
        level_max=level_max,
        change_step=change_step / unit,
        change_max=_scale(largest, change_step) / unit,
    )


def compact(number: float, settings: Settings) -> str:
    """``number`` with its unit, and thousands as a letter: 20000 is ``20k``."""
    size = abs(number)
    for divisor, letter in ((1e9, "bn"), (1e6, "m"), (1e3, "k")):
        if size >= divisor:
            size, tail = size / divisor, letter
            break
    else:
        tail = ""
    return f"{'−' if number < 0 else ''}{settings.prefix}{size:g}{tail}{settings.suffix}"


def headline(values: Sequence[float], settings: Settings) -> str:
    """The level now, as the one prominent piece of text: ``CPU 37%``."""
    if settings.headline is not None:
        return settings.headline
    figure = f"{settings.prefix}{round(values[-1]):,}{settings.suffix}" if values else ""
    return " ".join(part for part in (settings.title, figure) if part)


def _font(ctx: cairo.Context, family: str, size: float, *, bold: bool = False) -> None:
    weight = cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL
    ctx.select_font_face(family, cairo.FONT_SLANT_NORMAL, weight)
    ctx.set_font_size(size)


def _text(ctx: cairo.Context, x: float, y: float, text: str, align: float = 0.0) -> None:
    """Draw on baseline ``y``; ``align`` 0 starts the text at ``x``, 0.5 centres, 1 ends it.

    Whoever calls this has asked ``Ink.lit``: nothing is written on an unfocused widget.
    There it is its marks alone, straight on the wallpaper. Text is what is read, and it
    is read once the widget is looked at.
    """
    ctx.move_to(x - align * ctx.text_extents(text)[4], y)
    ctx.show_text(text)


def note(ctx: cairo.Context, ink: Ink, colour: RGB, text: str, size: float = 12.0) -> None:
    """A few words beside the headline, ending at the card's right edge, in ``colour``.

    What a widget has to say that the chart has no mark for. It is text like the chart's
    own, so it is written here, and like the chart's it is not there on an unfocused widget.
    """
    if not ink.lit:
        return
    ctx.set_source_rgb(*colour)
    _font(ctx, ink.font_family, size)
    _text(ctx, CARD_WIDTH - PAD_X, HEADLINE_BASELINE, text, 1.0)


@dataclass(frozen=True)
class _Plot:
    """One drawing of the chart: where things go, and the marks, a panel to a method."""

    ctx: cairo.Context
    series: Series
    settings: Settings
    numbers: Model
    ink: Ink

    def x(self, step: float) -> float:
        # The newest value is always at the right edge. A chart that is still filling grows
        # in from there, so a step is as wide in the first minute as it will be in the last.
        steps = max(1, self.settings.steps)
        return PLOT_LEFT + (steps - self.numbers.steps + step) / steps * PLOT_WIDTH

    def y(self, level: float) -> float:
        return LEVEL_ZERO - level / self.numbers.level_max * (LEVEL_ZERO - LEVEL_TOP)

    def reach(self, change: float) -> float:
        return change / self.numbers.change_max * BAR_REACH

    @property
    def recent_from(self) -> int:
        return max(0, self.numbers.steps - self.settings.recent_steps)

    def line(self, x0: float, y0: float, x1: float, y1: float, stroke: float = 1.0) -> None:
        self.ctx.set_line_width(stroke)
        self.ctx.move_to(x0, y0)
        self.ctx.line_to(x1, y1)
        self.ctx.stroke()

    def font(self, size: float, *, bold: bool = False) -> None:
        _font(self.ctx, self.ink.font_family, size, bold=bold)

    def text(self, x: float, y: float, text: str, align: float = 0.0) -> None:
        if self.ink.lit:
            _text(self.ctx, x, y, text, align)

    def level(self, *, attention: bool) -> None:
        """The zero line, what the level is compared with, and the level itself."""
        ctx = self.ctx
        ctx.set_source_rgb(*self.ink.text)
        self.line(PLOT_LEFT, LEVEL_ZERO, PLOT_RIGHT, LEVEL_ZERO)
        ctx.set_source_rgb(*self.ink.muted)
        if self.settings.reference is not None:
            self.line(self.x(0), self.y(self.settings.reference), PLOT_RIGHT, self.y(self.settings.reference), 1.5)
        ctx.set_line_width(1.5)
        for step, reference in enumerate(self.series.references):
            # A gap in what the level is compared with is a gap in the line
            if reference is None:
                ctx.stroke()
            else:
                ctx.line_to(self.x(step), self.y(reference))
        ctx.stroke()
        ctx.set_source_rgb(*(self.ink.highlight if attention else self.ink.up))
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        # Drawn twice: the whole period, then the recent one again, thicker
        for start, stroke, cap in ((0, 2, cairo.LINE_CAP_BUTT), (self.recent_from, 4.5, cairo.LINE_CAP_ROUND)):
            ctx.set_line_width(stroke)
            ctx.set_line_cap(cap)
            for step in range(start, self.numbers.steps + 1):
                ctx.line_to(self.x(step), self.y(self.series.values[step]))
            ctx.stroke()
        ctx.set_line_cap(cairo.LINE_CAP_BUTT)
        if not self.numbers.steps:
            # One value is no line yet, but it is where the level stands
            ctx.arc(self.x(0), self.y(self.series.values[0]), 2.25, 0, 2 * math.pi)
            ctx.fill()

    def bar(self, left: float, right: float, change: float, strength: float = 1.0) -> None:
        self.ctx.set_source_rgba(*(self.ink.down if change < 0 else self.ink.up), strength)
        self.ctx.rectangle(left, BAR_ZERO, right - left, -self.reach(change))
        self.ctx.fill()

    def change(self) -> None:
        """A bar per bucket, then the recent period and the usual one beside them."""
        for each in self.numbers.bars:
            self.bar(self.x(each.start) + 1.5, self.x(each.end) - 1.5, each.change, 1.0 if each.recent else PAST)
        for left, change in zip(SUMMARY_LEFTS, (self.numbers.recent, self.numbers.per_period), strict=True):
            self.bar(left, left + SUMMARY_WIDTH, change)
        self.ctx.set_source_rgb(*self.ink.text)
        self.line(PLOT_LEFT, BAR_ZERO, PLOT_RIGHT, BAR_ZERO)
        self.line(SUMMARY_LEFTS[0] - 8, BAR_ZERO, SUMMARY_LEFTS[1] + SUMMARY_WIDTH + 8, BAR_ZERO)
        # Which summary is which, as a picture of the time axis in five cells: the last one
        # dark for the recent period, all five for the whole one
        for left, counted in zip(SUMMARY_LEFTS, (1, 5), strict=True):
            for cell in range(5):
                self.ctx.set_source_rgba(*self.ink.text, 1.0 if cell >= 5 - counted else PICTOGRAM_OFF)
                self.ctx.rectangle(left + cell * 5.5, BAR_ZERO + 68, 4, 10)
                self.ctx.fill()

    def scales(self) -> None:
        """Beside each panel a bracket exactly one step high, and that step as its label.

        The level's is left out for a measure whose amount is not to be shown.
        """
        ctx, numbers, settings = self.ctx, self.numbers, self.settings

        def amount(number: float) -> str:
            return compact(number, settings) if settings.scale_label is None else settings.scale_label(number)

        change_step = numbers.change_step * (100 if settings.percent else 1)
        brackets = [
            (
                BAR_ZERO,
                BAR_ZERO - self.reach(numbers.change_step),
                f"{change_step:g}%" if settings.percent else amount(change_step),
            )
        ]
        if settings.level_scale:
            brackets.append((self.y(0), self.y(numbers.level_step), amount(numbers.level_step)))
        ctx.set_source_rgb(*self.ink.muted)
        ctx.set_line_width(1.5)
        self.font(settings.label_size)
        for bottom, top, label in brackets:
            ctx.move_to(PAD_X + 32, bottom)
            ctx.line_to(PAD_X + 37, bottom)
            ctx.line_to(PAD_X + 37, top)
            ctx.line_to(PAD_X + 32, top)
            ctx.stroke()
            self.text(PAD_X + 28, (bottom + top) / 2 + settings.label_size / 3, label, 1.0)

    def time(self) -> None:
        """A hairline with a tick per unit of time, heavy over the recent period."""
        settings = self.settings
        self.ctx.set_source_rgb(*self.ink.muted)
        self.line(PLOT_LEFT, AXIS, PLOT_RIGHT, AXIS)
        steps = max(1, settings.steps)
        for tick in range(0, steps + 1, settings.steps_per_period):
            at = PLOT_LEFT + tick / steps * PLOT_WIDTH
            self.line(at, AXIS, at, AXIS + 5)
        baseline = AXIS + 10 + settings.label_size
        self.font(settings.label_size)
        self.text(PLOT_LEFT, baseline, settings.start_label)
        self.ctx.set_source_rgb(*self.ink.text)
        self.line(self.x(self.recent_from), AXIS, PLOT_RIGHT, AXIS, 3)
        self.font(settings.label_size, bold=True)
        # Centred under its marker, but never past the end of the axis: while the chart is
        # filling, the marker is shorter than its label
        half = self.ctx.text_extents(settings.recent_label)[4] / 2
        centre = min((self.x(self.recent_from) + PLOT_RIGHT) / 2, PLOT_RIGHT - half)
        self.text(centre, baseline, settings.recent_label, 0.5)


def draw(ctx: cairo.Context, series: Series, settings: Settings, ink: Ink, *, attention: bool = False) -> None:
    """Draw the chart on a ground that is already painted, at the card's own size.

    The caller scales: ``ctx.scale(width / CARD_WIDTH)`` draws it ``width`` pixels wide.
    ``attention`` draws the level line as what to look at now.
    """
    ctx.set_source_rgb(*ink.text)
    _font(ctx, ink.font_family, 34, bold=True)
    if ink.lit:
        _text(ctx, PAD_X, HEADLINE_BASELINE, headline(series.values, settings))
    numbers = model(series, settings)
    if numbers is None:
        return
    plot = _Plot(ctx, series, settings, numbers, ink)
    plot.level(attention=attention)
    plot.change()
    plot.scales()
    plot.time()
