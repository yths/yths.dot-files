"""The three modes of a desktop widget: which one it is in, what puts it there, and what
each is drawn with."""

from shared import desktop_mode
from shared.desktop_mode import Mode

PALETTE = {
    "background": "#141313",
    "neutral": "#908d8c",
    "foreground_muted": "#b0adac",
    "foreground": "#d5d1d0",
    "highlight": "#b85e8b",
    "notification": "#b5cecb",
    "warning": "#c9a375",
    "blue": "#b7ccd9",
    "red_variant": "#c6624a",
}
THEME = desktop_mode.Theme(PALETTE, "Atkinson Mono NF")


def colour(token: str) -> desktop_mode.RGB:
    return desktop_mode.parse_rgb(PALETTE[token])


# The pointer and the condition each focus a widget on their own, and it falls back only
# when neither holds: a condition that cleared must not unfocus a widget still pointed at.
def test_either_the_pointer_or_the_condition_focuses_and_neither_unfocuses() -> None:
    assert desktop_mode.mode(pinned=False, hovered=False, alert=False) is Mode.UNFOCUSED
    assert desktop_mode.mode(pinned=False, hovered=True, alert=False) is Mode.FOCUSED
    assert desktop_mode.mode(pinned=False, hovered=False, alert=True) is Mode.FOCUSED
    assert desktop_mode.mode(pinned=False, hovered=True, alert=True) is Mode.FOCUSED


# Pinned is not "focused until the pointer leaves": nothing takes it out of that mode.
def test_a_pinned_widget_stays_pinned_whatever_else_is_true() -> None:
    for hovered in (False, True):
        for alert in (False, True):
            assert desktop_mode.mode(pinned=True, hovered=hovered, alert=alert) is Mode.PINNED


# One key calls for every widget at once. It focuses each as the pointer would, and a
# pinned one is no more than pinned for it.
def test_a_widget_that_is_called_for_is_focused() -> None:
    assert desktop_mode.mode(pinned=False, hovered=False, alert=False, called=True) is Mode.FOCUSED
    assert desktop_mode.mode(pinned=True, hovered=False, alert=False, called=True) is Mode.PINNED


# Unfocused has to say nothing: a widget that drew its line in `highlight` there would be
# asking for attention from the wallpaper all day.
def test_unfocused_draws_every_attention_colour_as_the_same_grey() -> None:
    ink = desktop_mode.ink(THEME, Mode.UNFOCUSED)

    assert not ink.lit
    assert ink.highlight == ink.notification == ink.warning == colour("neutral")
    assert ink.up == ink.down == colour("neutral")
    assert ink.text == colour("foreground_muted")


# Pinned is defined as "drawn as if focused", so the two must not be able to drift apart.
def test_focused_and_pinned_draw_with_the_same_theme_colours() -> None:
    focused = desktop_mode.ink(THEME, Mode.FOCUSED)

    assert focused == desktop_mode.ink(THEME, Mode.PINNED)
    assert focused.lit
    assert focused.highlight == colour("highlight")
    assert focused.notification == colour("notification")
    assert focused.warning == colour("warning")
    assert focused.up == colour("blue")
    assert focused.down == colour("red_variant")
    assert focused.text == colour("foreground")
    assert focused.font_family == "Atkinson Mono NF"


# The widget is a program that outlives installs: a file that is missing, half-written or
# from before a token existed must leave it drawing, in greys, and not dead.
def test_a_configuration_with_nothing_usable_in_it_still_gives_colours() -> None:
    for configuration in ({}, {"palette": None, "state": "dark", "font": []}, {"state": {"theme": "dark"}}):
        ink = desktop_mode.ink(desktop_mode.theme(configuration), Mode.FOCUSED)

        assert ink.highlight == desktop_mode.parse_rgb(desktop_mode.FALLBACK_PALETTE["highlight"])
        assert ink.font_family == desktop_mode.FALLBACK_FONT_FAMILY


# One bad token must cost that token only, not the palette.
def test_a_token_that_is_not_a_colour_falls_back_alone() -> None:
    theme = desktop_mode.theme(
        {"state": {"theme": "dark"}, "palette": {"dark": {**PALETTE, "highlight": "magenta"}}}
    )
    ink = desktop_mode.ink(theme, Mode.FOCUSED)

    assert ink.highlight == desktop_mode.parse_rgb(desktop_mode.FALLBACK_PALETTE["highlight"])
    assert ink.notification == colour("notification")


# The active variant is the one `state.theme` names; reading the other draws a dark
# widget on a light wallpaper.
def test_the_palette_read_is_the_active_variant() -> None:
    light = {**PALETTE, "background": "#fffaf9"}
    theme = desktop_mode.theme({"state": {"theme": "light"}, "palette": {"light": light, "dark": PALETTE}})

    assert theme.palette["background"] == "#fffaf9"


# "Falls back once the condition is resolved": the verdict is on the newest value alone.
def test_a_level_holds_only_while_the_newest_value_is_past_it() -> None:
    over, under = desktop_mode.above(0.9), desktop_mode.below(0.1)

    assert over([0.2, 0.95])
    assert over([0.9])
    assert not over([0.95, 0.2])
    assert under([0.5, 0.05])
    assert not under([0.05, 0.5])
    assert not over([])
    assert not under([])


# A fall is as much worth looking at as a rise: judged on the sign, a day at -3 % stayed grey.
def test_a_change_counts_by_its_size_whichever_way_it_went() -> None:
    moved = desktop_mode.beyond(0.02)

    assert moved([0.001, 0.025])
    assert moved([0.001, -0.03])
    assert not moved([0.03, 0.01])
    assert not moved([])


# On a machine doing nothing the deviation is next to zero, so without `least` a move
# from 1 % to 3 % load was "unusual" and the widget lit up at every blink.
def test_a_small_change_in_a_quiet_history_is_not_unusual() -> None:
    unusual = desktop_mode.unusual(least=0.25)
    quiet = [0.01, 0.02] * 10

    assert not unusual([*quiet, 0.05])
    assert unusual([*quiet, 0.6])


# A load that jumps and stays has to stop being an alert on its own: it is the new normal.
def test_what_was_unusual_stops_being_so_once_it_is_the_history() -> None:
    unusual = desktop_mode.unusual(least=0.25)

    assert unusual([*[0.05] * 20, 0.8])
    assert not unusual([*[0.8] * 20, 0.8])
    assert not unusual([*[0.05] * 5, *[0.8] * 55, 0.8])


# Two values are not a history: judging against them lit the widget up on its third sample.
def test_nothing_is_unusual_before_there_is_a_history_to_measure_against() -> None:
    unusual = desktop_mode.unusual(least=0.25, samples=10)

    assert not unusual([])
    assert not unusual([0.9])
    assert not unusual([*[0.05] * 9, 0.9])
    assert unusual([*[0.05] * 10, 0.9])
