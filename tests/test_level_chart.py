"""The level-and-change chart: the numbers it shows, checked without drawing, and that it
draws at every stage of a widget filling up."""

import dataclasses
from collections import deque
from typing import Any

import cairocffi as cairo
import pytest
from shared import desktop_mode, level_chart
from shared.level_chart import Settings

INK = desktop_mode.ink(desktop_mode.Theme({}), desktop_mode.Mode.FOCUSED)
UNFOCUSED = desktop_mode.ink(desktop_mode.Theme({}), desktop_mode.Mode.UNFOCUSED)


BASE = Settings(steps=12, bucket=3, recent_steps=6, steps_per_period=4)


def settings(**changes: Any) -> Settings:
    return dataclasses.replace(BASE, **changes)


def model(values: list[float], **changes: Any) -> level_chart.Model:
    numbers = level_chart.model(level_chart.Series(values), settings(**changes))
    assert numbers is not None
    return numbers


# The bracket is labelled with this number, so it has to be one a reader can count in.
@pytest.mark.parametrize(
    ("at_least", "step"),
    [(0.3, 0.5), (1, 1), (1.2, 2), (2.2, 2.5), (4, 5), (7, 10), (22.5, 25), (1500, 2000), (0, 1), (-3, 1)],
)
def test_a_step_is_the_smallest_round_number_that_is_enough(at_least: float, step: float) -> None:
    assert level_chart.nice_step(at_least) == pytest.approx(step)


# Aligned to the start, the newest bar is the one left incomplete: it then shows a part of a
# bucket beside whole ones, and it is the bar that is read first.
def test_bars_are_aligned_to_the_end_and_the_oldest_steps_are_left_over() -> None:
    numbers = model([0, 1, 3, 6, 10, 15, 21, 28])

    assert [(bar.start, bar.end, bar.change) for bar in numbers.bars] == [(1, 4, 9), (4, 7, 18)]


# The recent period is marked on the bars, on the line and on the axis; the three have to
# agree on where it starts.
def test_the_bars_inside_the_recent_period_are_the_ones_marked_recent() -> None:
    numbers = model([float(i) for i in range(13)], recent_steps=6)

    assert [bar.recent for bar in numbers.bars] == [False, False, True, True]
    assert numbers.recent == 6


# The summary on the right is a rate. Shown as the total it was four times too tall on a
# period of four units, and looked like the recent period was the quiet one.
def test_the_whole_period_is_shown_per_unit_of_time() -> None:
    numbers = model([10.0 + 2 * i for i in range(13)], steps_per_period=4)

    assert numbers.per_period == pytest.approx(8)


# One day at +1 % is not "+32 % in four weeks". Made into a rate, the first day of a record
# drew a bar that set the scale and flattened every other one.
def test_a_record_shorter_than_one_unit_of_time_is_not_made_into_a_rate() -> None:
    assert model([100, 101], percent=True, steps_per_period=28).per_period == pytest.approx(0.01)
    assert model([100, 103], steps_per_period=28).per_period == pytest.approx(3)


# Money paid in raises the level and is not a return. Counted as one, a deposit was the
# best week the portfolio ever had.
def test_what_arrives_from_outside_is_not_counted_as_change() -> None:
    series = level_chart.Series([1000, 1300, 1313], flows=[0, 250, 0])

    amounts = level_chart.model(series, settings(bucket=1))
    ratios = level_chart.model(series, settings(bucket=1, percent=True))

    assert amounts is not None
    assert ratios is not None
    assert amounts.changes == pytest.approx((50, 13))
    assert ratios.changes == pytest.approx((0.05, 0.01))


# The scale has to hold both lines: a reference above every level was drawn off the panel.
def test_the_level_scale_holds_what_the_level_is_compared_with() -> None:
    numbers = level_chart.model(level_chart.Series([100, 120], references=[None, 390]), settings())

    assert numbers is not None
    assert numbers.level_max == 400


# A ratio compounds: two steps of +10 % are +21 %, and adding them up gives a bar that is
# short by the growth on the growth.
def test_change_as_a_ratio_is_compounded_and_not_added() -> None:
    numbers = model([100, 110, 121, 133.1], percent=True, bucket=3, steps_per_period=1)

    assert numbers.bars[0].change == pytest.approx(0.331)
    assert numbers.per_period == pytest.approx(0.1)


# A level of zero has no ratio to what follows it; dividing by it stopped the widget.
def test_a_ratio_from_a_level_of_zero_counts_as_no_change() -> None:
    numbers = model([0, 5, 10], percent=True, bucket=1)

    assert [bar.change for bar in numbers.bars] == [0, 1]


# A widget draws from its first sample, long before the period is full.
def test_a_chart_that_is_still_filling_has_fewer_bars_and_no_fewer_numbers() -> None:
    assert level_chart.model(level_chart.Series([]), settings()) is None
    assert model([40]).bars == ()
    assert model([40, 42]).bars == ()
    assert len(model([40, 42, 41, 45]).bars) == 1
    assert model([40, 42]).recent == 2


# A level that does not move has a largest change of nothing, and a scale of nothing is a
# division by zero in every bar's height.
def test_a_level_that_does_not_move_still_has_scales() -> None:
    numbers = model([0.0] * 13)

    assert numbers.change_max > 0
    assert numbers.level_max > 0


# The scale's top is what the brackets and every height are measured against.
def test_the_scales_end_on_a_whole_step_above_what_is_shown() -> None:
    numbers = model([4200, 4350, 3900, 4100], bucket=1, reference=4000)

    assert (numbers.level_step, numbers.level_max) == (2000, 6000)
    assert (numbers.change_step, numbers.change_max) == (250, 500)


# A share of something ends at all of it. Stretched to the busiest moment, 3 % of a machine
# was drawn as high as 100 %.
def test_a_measure_with_a_top_keeps_it() -> None:
    numbers = model([1, 3, 2, 3], level_max=100)

    assert (numbers.level_step, numbers.level_max) == (25, 100)


# Without a floor the bars of an idle machine fill their panel with a flicker of a point.
def test_the_change_scale_does_not_go_below_its_floor() -> None:
    numbers = model([1, 2, 1, 2, 1, 2, 1], bucket=1, least_change_step=5)

    assert (numbers.change_step, numbers.change_max) == (5, 5)


# A widget that samples keeps its values in a deque, which has no slices. Tested with
# lists alone, the chart stopped the CPU widget at its first frame.
def test_the_values_may_be_the_deque_a_widget_keeps_them_in() -> None:
    values = deque([1.0, 2.0, 4.0, 7.0], maxlen=13)
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, level_chart.CARD_WIDTH, level_chart.CARD_HEIGHT)

    numbers = level_chart.model(level_chart.Series(values), settings(bucket=1))
    level_chart.draw(cairo.Context(surface), level_chart.Series(values), settings(), INK)

    assert numbers is not None
    assert numbers.changes == (1, 2, 3)


def test_the_headline_is_the_level_now_with_what_it_is_of() -> None:
    assert level_chart.headline([12.0, 36.6], settings(title="CPU", suffix="%")) == "CPU 37%"
    assert level_chart.headline([4167.2], settings(suffix=" units")) == "4,167 units"
    assert level_chart.headline([], settings(title="CPU", suffix="%")) == "CPU"


# A measure that hides its amount says something else in the headline; the amount coming
# back because the override was empty is the one thing that must not happen.
def test_a_headline_given_in_place_of_the_level_is_the_one_shown() -> None:
    assert level_chart.headline([48250.0], settings(prefix="€", headline="+7.2%")) == "+7.2%"
    assert level_chart.headline([48250.0], settings(prefix="€", headline="")) == ""


def test_a_scale_label_carries_its_unit_and_shortens_thousands() -> None:
    assert level_chart.compact(25, settings(suffix="%")) == "25%"
    assert level_chart.compact(20000, settings(prefix="€")) == "€20k"
    assert level_chart.compact(0.5, settings(suffix="%")) == "0.5%"


class Texts:
    """A drawing context that keeps the text it is asked to show, and nothing else."""

    def __init__(self) -> None:
        self.shown: list[str] = []

    def show_text(self, text: str) -> None:
        self.shown.append(text)

    def text_extents(self, text: str) -> tuple[float, ...]:
        return (0.0, 0.0, 0.0, 0.0, 7.0 * len(text), 0.0)

    def __getattr__(self, name: str) -> object:
        return lambda *arguments: None


# A length of time is not a decimal figure with a unit after it: half an hour beside the
# bars was "0.5h". A measure that says how its amounts are written has both scales in its words.
def test_a_measure_may_write_the_scales_amounts_itself() -> None:
    recorder: Any = Texts()
    in_minutes = settings(suffix="h", scale_label=lambda hours: f"{hours * 60:g} min")

    level_chart.draw(recorder, level_chart.Series([8.0, 8.5, 9.0]), in_minutes, INK)

    assert "30 min" in recorder.shown
    assert "150 min" in recorder.shown
    assert "0.5h" not in recorder.shown
    assert "2.5h" not in recorder.shown


# Unfocused, a widget lies on the wallpaper all day with nobody looking at it: its headline,
# its labels and its note were grey text across the picture. Not one piece is to be written.
def test_an_unfocused_chart_has_no_text() -> None:
    recorder: Any = Texts()
    labelled = settings(title="CPU", suffix="%", start_label="5 min ago", recent_label="1 min")

    level_chart.draw(recorder, level_chart.Series([40.0, 42.0, 41.0]), labelled, UNFOCUSED)
    level_chart.note(recorder, UNFOCUSED, UNFOCUSED.warning, "no reading since 09:00")

    assert recorder.shown == []


# ...and the same chart under the pointer has all of it, the note included.
def test_a_focused_chart_has_its_text_and_its_note() -> None:
    recorder: Any = Texts()
    labelled = settings(title="CPU", suffix="%", start_label="5 min ago", recent_label="1 min")

    level_chart.draw(recorder, level_chart.Series([40.0, 42.0, 41.0]), labelled, INK)
    level_chart.note(recorder, INK, INK.warning, "no reading since 09:00")

    assert {"CPU 41%", "5 min ago", "1 min", "no reading since 09:00"} <= set(recorder.shown)


# Without its text a chart is still its line and its bars: drawing nothing at all while
# unfocused would pass the test above.
def test_an_unfocused_chart_still_has_its_marks() -> None:
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, level_chart.CARD_WIDTH, level_chart.CARD_HEIGHT)

    level_chart.draw(cairo.Context(surface), level_chart.Series([40.0, 42.0, 41.0]), settings(), UNFOCUSED)

    assert surface.get_data()[:] != bytes(len(surface.get_data()))


# Every stage a running widget passes through, drawn for real: nothing yet, one value, a
# part of the period, all of it, and a level that never moved.
@pytest.mark.parametrize("values", [[], [40.0], [40.0, 42.0], [float(i % 7) for i in range(13)], [0.0] * 13])
def test_it_draws_at_every_stage_of_filling_up(values: list[float]) -> None:
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, level_chart.CARD_WIDTH, level_chart.CARD_HEIGHT)

    series = level_chart.Series(values, references=[3.0, None, 4.0][: len(values)])

    level_chart.draw(cairo.Context(surface), series, settings(title="CPU", reference=5.0), INK, attention=True)

    assert surface.get_data()[:] != bytes(len(surface.get_data()))


class Sizes:
    """A drawing context that keeps the sizes text is set in, and nothing else."""

    def __init__(self) -> None:
        self.sizes: list[float] = []

    def set_font_size(self, size: float) -> None:
        self.sizes.append(size)

    def text_extents(self, text: str) -> tuple[float, ...]:
        return (0.0, 0.0, 0.0, 0.0, 7.0 * len(text), 0.0)

    def __getattr__(self, name: str) -> object:
        return lambda *arguments: None


# A widget that draws three charts draws each narrower, and the card is scaled as a whole:
# labels set in 12 were six pixels high on the screen.
def test_the_labels_are_as_large_as_the_measure_asks() -> None:
    recorder: Any = Sizes()
    labelled = settings(start_label="then", recent_label="lately", label_size=15.0)

    level_chart.draw(recorder, level_chart.Series([40.0, 42.0, 41.0]), labelled, INK)

    assert 15.0 in recorder.sizes
    assert 12.0 not in recorder.sizes
