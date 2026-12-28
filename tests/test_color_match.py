"""The perceptual matcher the VSCode and qutebrowser patchers both resolve colours with.

It exists because the algorithm was written twice and the copies had already drifted: one
stripped alpha with `len(v) == 9`, the other with `value[:7]`, and the second reimplemented
the search because it needed the label and the distance the first computed and discarded.
`nearest` returns all three, so the colour a patcher writes and the number the report prints
come from one comparison rather than two that agree by luck.
"""

import checked
import color_match
import pytest

#: Deliberately far apart in CAM16-UCS, so a wrong match is unambiguous rather than marginal.
PALETTE = {
    "dark": {"background": "#000000", "foreground": "#ffffff", "red": "#ff0000",
             "blue": "#0000ff", "highlight": "#00ff00"},
    "light": {"background": "#ffffff", "foreground": "#000000", "red": "#cc0000",
              "blue": "#0000cc", "highlight": "#00cc00"},
}


@pytest.fixture(scope="module")
def palette_map() -> dict:
    return color_match.build_palette_map(PALETTE)


# ------------------------------------------------------------------------ reading a colour


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("#ff0000", (1.0, 0.0, 0.0)),
        ("#ff000080", (1.0, 0.0, 0.0)),      # alpha is not a perceptual dimension
        ("#FF0000", (1.0, 0.0, 0.0)),
        ("red", (1.0, 0.0, 0.0)),
        ("White", (1.0, 1.0, 1.0)),          # names are matched case-insensitively
    ],
)
def test_a_colour_is_read_however_it_is_written(value: str, expected: tuple) -> None:
    assert color_match.to_rgb(value) == pytest.approx(expected)


# Everything qutebrowser's stock configuration holds that is *not* a colour. Handing these to
# the matcher has to be safe, because the patcher hands it every default it finds.
@pytest.mark.parametrize(
    "value",
    [
        "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #888888, stop:1 #505050)",
        "rgba(0, 0, 0, 80%)",
        "1px solid gray",
        "rgb", "smart", "auto", "lightness-cielab",
        None, False, True, 0, 256, 0.0, "", "#fff", "#notahex",
    ],
)
def test_anything_that_is_not_a_colour_reads_as_none(value: object) -> None:
    assert color_match.to_rgb(value) is None


def test_every_css_name_qt_understands_is_known() -> None:
    """Qt's named colours are the SVG set, which is what CSS_COLOR_3 carries."""
    assert len(color_match.NAMED) > 140
    for name in ("white", "black", "grey", "darkgrey", "darkslategray", "lime", "aqua",
                 "darkorange", "darkseagreen", "seagreen", "purple", "orange"):
        assert color_match.to_rgb(name) is not None, name


# ------------------------------------------------------------------------ matching


def test_a_colour_matches_the_nearest_token(palette_map: dict) -> None:
    assert checked.nearest("#fe0101", palette_map["dark"]).label == "red"
    assert checked.nearest("#010199", palette_map["dark"]).label == "blue"


def test_a_named_colour_matches_too(palette_map: dict) -> None:
    """The reason qutebrowser can be themed at all: 62 of its defaults are names."""
    assert checked.nearest("red", palette_map["dark"]).label == "red"
    assert checked.nearest("black", palette_map["dark"]).label == "background"


def test_the_distance_is_zero_for_an_exact_hit(palette_map: dict) -> None:
    assert checked.nearest("#ff0000", palette_map["dark"]).delta == pytest.approx(0, abs=1e-6)


def test_a_far_colour_reports_a_large_distance(palette_map: dict) -> None:
    """The number the report is built on: a big ΔE is a visibly different colour."""
    near = checked.nearest("#fe0101", palette_map["dark"]).delta
    far = checked.nearest("#808080", palette_map["dark"]).delta
    assert far > near


def test_a_non_colour_matches_nothing(palette_map: dict) -> None:
    assert color_match.nearest("qlineargradient(x1:0)", palette_map["dark"]) is None
    assert color_match.nearest("#ff0000", []) is None


# VSCode writes eight-digit hex for translucent surfaces; dropping the alpha would turn a wash
# over the editor into a solid block.
def test_replacing_keeps_the_alpha(palette_map: dict) -> None:
    assert color_match.replace("#fe010180", palette_map["dark"]) == "#ff000080"
    assert color_match.replace("#fe0101", palette_map["dark"]) == "#ff0000"


def test_replacing_leaves_a_non_colour_alone(palette_map: dict) -> None:
    for value in ("#notahex", "rgb", "qlineargradient(x1:0)"):
        assert color_match.replace(value, palette_map["dark"]) == value


# The indirection behind patch_vsc's `reference` method: choose in one palette, write from
# another, keyed by label.
def test_a_lookup_writes_the_other_palettes_colour(palette_map: dict) -> None:
    found = checked.nearest("#fe0101", palette_map["light"], palette_map["dark"])
    assert found.label == "red"
    assert found.hex == "#ff0000", "matched in light, written from dark"


# A palette may carry data colours after its roles: what the marks of a chart are drawn in,
# chosen to be told apart and not to mean anything. As candidates they would win wherever one
# lay nearest, and a border or a keyword would be drawn in a colour no role answers for.
def test_a_data_colour_is_never_a_candidate() -> None:
    carrying = {
        mode: colours
        | {"categorical_1": "#fe0101", "sequential_9": "#010199", "diverging_6": "#808080"}
        for mode, colours in PALETTE.items()
    }
    palette_map = color_match.build_palette_map(carrying)
    for mode, colours in PALETTE.items():
        assert [entry["label"] for entry in palette_map[mode]] == list(colours)
    found = checked.nearest("#fe0101", palette_map["dark"])
    assert (found.label, found.hex) == ("red", "#ff0000"), "the data colour was an exact hit"
    assert checked.nearest("#010199", palette_map["light"], palette_map["dark"]).label == "blue"


# `highlight_variant` is the fill of a `highlight` block while the pointer is on it or it is
# pressed. A stock theme has no colour that means that, but it has colours that lie nearest
# to it, and each of those would be drawn in the fill of a state.
def test_the_fill_of_a_state_is_never_a_candidate() -> None:
    carrying = {
        mode: colours | {"highlight_variant": "#01fe01"} for mode, colours in PALETTE.items()
    }
    palette_map = color_match.build_palette_map(carrying)
    for mode, colours in PALETTE.items():
        assert [entry["label"] for entry in palette_map[mode]] == list(colours)
    found = checked.nearest("#01fe01", palette_map["dark"])
    assert (found.label, found.hex) == ("highlight", "#00ff00"), "the fill was an exact hit"
    assert checked.nearest("#01fe01", palette_map["light"], palette_map["dark"]).label == "highlight"


# ------------------------------------------------------- the selection-invisibility rule


def test_a_highlight_background_never_matches_the_editor_background(palette_map: dict) -> None:
    """Painting a selection in the colour it is selecting against makes it invisible."""
    candidates = color_match.filter_candidates("editor.selectionBackground", palette_map["dark"])
    assert checked.nearest("#010101", candidates).label != "background"


def test_an_ordinary_background_still_matches_the_background(palette_map: dict) -> None:
    """The exclusion is scoped to highlight-ish keys; widening it would flatten the theme."""
    candidates = color_match.filter_candidates("editor.background", palette_map["dark"])
    assert checked.nearest("#010101", candidates).label == "background"


@pytest.mark.parametrize(
    "key",
    ["editor.selectionBackground", "list.hoverBackground", "list.dropBackground",
     "editor.findMatchBackground", "editor.rangeHighlightBackground",
     "editor.focusedStackFrameHighlightBackground"],
)
def test_every_highlight_marker_excludes_the_background(key: str) -> None:
    assert color_match.excludes_background(key)


@pytest.mark.parametrize(
    "key", ["editor.background", "sideBar.background", None, "", "editor.foreground"]
)
def test_nothing_else_excludes_it(key: str | None) -> None:
    assert not color_match.excludes_background(key)


# `darkgreen` is nine characters, and so are `lightpink`, `slateblue` and `royalblue`. The
# alpha slice was taken on length alone, so replacing one appended `en` to the palette colour
# and produced `#569c67en` -- which qutebrowser rejects and Qt draws as nothing.
@pytest.mark.parametrize(
    "name", ["darkgreen", "lightpink", "slateblue", "royalblue", "peachpuff"]
)
def test_a_nine_letter_colour_name_is_not_mistaken_for_alpha(
    palette_map: dict, name: str
) -> None:
    assert len(name) == 9, "this test is only meaningful for a nine-character name"
    replaced = color_match.replace(name, palette_map["dark"])
    assert len(replaced) == 7, f"{name} became {replaced!r}"
    assert replaced in {entry["hex"] for entry in palette_map["dark"]}


# ------------------------------------------------------------------------- legibility
#
# Measured on the light palette (background #e3e3e3, neutral #717171, foreground #000000):
# the explorer's grey label #616161 and its pale inactive selection #e4e6f1 both matched
# #717171, so a selected file name was drawn in the colour of its own selection.

LIGHT = color_match.build_palette_map({"light": {
    "background": "#e3e3e3", "neutral": "#717171", "foreground": "#000000",
    "foreground_variant": "#0f0f0f", "blue_variant": "#013d4d",
}})["light"]


def test_contrast_is_the_wcag_ratio() -> None:
    assert color_match.contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert color_match.contrast("#717171", "#717171") == pytest.approx(1.0)
    assert color_match.contrast("not a colour", "#ffffff") is None


# On a mid-grey surface no grey reaches 4.5 -- black manages 4.3 -- so the fallback takes the
# most contrasting text token rather than leaving the label in the surface's own colour.
def test_text_on_its_own_colour_is_re_picked_to_the_most_readable_grey() -> None:
    picked = color_match.legible("#616161", "#717171", LIGHT)
    assert picked == "#000000"
    assert checked.contrast(picked, "#717171") > 4


# The nearest readable token to a mid-grey label on the light surface is a dark teal; a grey
# label must stay grey.
def test_a_chromatic_token_is_never_picked_for_text() -> None:
    assert color_match.legible("#616161", "#e3e3e3", LIGHT) in {"#000000", "#0f0f0f"}


def test_when_nothing_reaches_the_threshold_the_most_contrasting_wins() -> None:
    greys = color_match.build_palette_map({"m": {"neutral": "#777777", "foreground": "#888888"}})["m"]
    assert color_match.legible("#808080", "#7a7a7a", greys) == "#888888"


# ----------------------------------------------------------------- the surface greys
#
# `surface` and `surface_variant` sit a step off the background so that a wash can be seen
# without being a colour. Matched freely they were the nearest token for half a stock theme:
# a git-ignored file's grey label became a surface grey, a step off the side bar it is drawn
# on, and a selected row lost its colour to one.

GREYS = color_match.build_palette_map({"light": {
    "background": "#e3e3e3", "surface": "#c6c6c6", "surface_variant": "#aaaaaa",
    "neutral": "#717171", "foreground_muted": "#404040", "foreground": "#0f0f0f",
    "highlight": "#007c9a",
}})["light"]


def _labels(key: str) -> set[str]:
    return {candidate["label"] for candidate in color_match.filter_candidates(key, GREYS)}


@pytest.mark.parametrize(
    "key",
    ["gitDecoration.ignoredResourceForeground", "sideBar.foreground", "foreground",
     "c.colors.tabs.even.fg", "editorLineNumber.foreground"],
)
def test_text_is_never_matched_to_a_surface_grey(key: str) -> None:
    assert not _labels(key) & color_match.SURFACE_LABELS
    found = checked.nearest("#aaaaaa", color_match.filter_candidates(key, GREYS))
    assert found.label not in color_match.SURFACE_LABELS, "#aaaaaa is surface_variant itself"


# A side bar a step off the editor is a different design from the flat one this palette draws.
@pytest.mark.parametrize("key", ["sideBar.background", "statusBar.background", "editor.background"])
def test_a_structural_background_is_never_matched_to_a_surface_grey(key: str) -> None:
    assert not _labels(key) & color_match.SURFACE_LABELS
    assert checked.nearest("#d0d0d0", color_match.filter_candidates(key, GREYS)).label == "background"


@pytest.mark.parametrize(
    "key",
    ["list.hoverBackground", "list.inactiveSelectionBackground", "list.focusBackground",
     "editor.lineHighlightBackground", "editor.inactiveSelectionBackground"],
)
def test_a_wash_may_be_a_surface_grey_and_not_the_background(key: str) -> None:
    labels = _labels(key)
    assert labels >= color_match.SURFACE_LABELS
    assert "background" not in labels
    assert checked.nearest("#e8e8e8", color_match.filter_candidates(key, GREYS)).label == "surface"


# What is selected, where the selecting is happening, is the focal accent -- the same block
# the focused window and the chosen launcher entry get -- and stays a colour.
@pytest.mark.parametrize(
    "key",
    ["list.activeSelectionBackground", "editor.selectionBackground", "selection.background",
     "menu.selectionBackground"],
)
def test_a_live_selection_is_neither_the_background_nor_a_surface_grey(key: str) -> None:
    assert color_match.is_selection(key)
    assert not _labels(key) & (color_match.SURFACE_LABELS | {"background"})


def test_a_selection_that_lost_focus_is_a_wash_again() -> None:
    assert not color_match.is_selection("list.inactiveSelectionBackground")
    assert not color_match.is_selection("list.hoverBackground")
    assert not color_match.is_selection(None)


def test_muted_text_is_a_grey_text_may_be_re_picked_from() -> None:
    assert "foreground_muted" in color_match.TEXT_LABELS
    assert color_match.legible("#616161", "#e3e3e3", GREYS) == "#404040"


# ------------------------------------------------------------ a colour that must read
#
# One Dark's pale yellow, on a light page whose yellows are olives. The nearest token is a
# grey or the page itself; the nearest *yellow* is dark, and dark is what the page needs.

ON_A_LIGHT_PAGE = color_match.build_palette_map({"light": {
    "background": "#fffaf9", "neutral": "#83807f", "foreground_muted": "#6b6969",
    "foreground": "#383737", "yellow": "#505100", "green": "#015223", "blue": "#00455d",
}})["light"]


def test_the_nearest_colour_to_a_pale_one_is_not_its_hue() -> None:
    """What the hue-keeping search is for: the plain one answers with the page."""
    assert checked.nearest("#e5c07b", ON_A_LIGHT_PAGE).label == "background"
    found = color_match.nearest_in_hue("#e5c07b", ON_A_LIGHT_PAGE)
    assert found is not None
    assert found.label == "yellow"


def test_a_grey_is_nearest_in_hue_to_the_grey_most_like_it() -> None:
    """The greys are one hue, so lightness decides among them."""
    found = color_match.nearest_in_hue("#7f848e", ON_A_LIGHT_PAGE)
    assert found is not None
    assert found.label == "neutral"
    assert color_match.nearest_in_hue("not a colour", ON_A_LIGHT_PAGE) is None


def test_a_colour_that_must_read_keeps_its_hue_and_gives_up_its_lightness() -> None:
    assert color_match.legible_colour("#e5c07b", "#fffaf9", ON_A_LIGHT_PAGE) == "#505100"
    assert color_match.legible_colour("#98c379", "#fffaf9", ON_A_LIGHT_PAGE) == "#015223"


def test_a_grey_that_must_read_is_the_nearest_grey_that_does() -> None:
    """`neutral` is the grey most like a comment's and is 3.8:1 on this page."""
    assert color_match.legible_colour("#7f848e", "#fffaf9", ON_A_LIGHT_PAGE) == "#6b6969"


def test_when_no_colour_reads_the_most_contrasting_one_is_taken() -> None:
    pale = [c for c in ON_A_LIGHT_PAGE if c["label"] in ("background", "neutral")]
    assert color_match.legible_colour("#e5c07b", "#fffaf9", pale) == "#83807f"
    assert color_match.legible_colour("not a colour", "#fffaf9", pale) is None


# ---------------------------------------------------------------------------- washes
#
# A highlight under text that keeps its own colours cannot be the full colour: selected code
# stays in its syntax colours, and a block of the accent under them swallows half of them.


def test_a_translucent_colour_is_seen_mixed_with_what_is_under_it() -> None:
    assert color_match.over("#000000", "#ffffff") == "#000000", "an opaque colour hides it"
    assert color_match.over("#00000080", "#ffffff") == "#7f7f7f"
    assert color_match.over("#00000000", "#ffffff") == "#ffffff"
    assert color_match.over("not a colour", "#ffffff") is None
    assert color_match.over("#000000", "") is None


def _step(washed: str | None, surface: str) -> float:
    assert washed is not None
    seen = color_match.over(washed, surface)
    assert seen is not None
    return checked.contrast(seen, surface)


def test_a_wash_stands_the_step_it_is_asked_for_off_its_surface() -> None:
    washed = color_match.wash("#0000ff", "#ffffff", 1.5)
    assert washed is not None
    assert washed.startswith("#0000ff") and len(washed) == 9, "the colour, thinned"
    assert 1.45 < _step(washed, "#ffffff") <= 1.5


def test_a_wash_stops_where_text_on_it_would_stop_reading() -> None:
    """Grey text at 5.3:1 on white has little to give before it is under body text's 4.5."""
    free = _step(color_match.wash("#0000ff", "#ffffff", 1.5), "#ffffff")
    washed = color_match.wash("#0000ff", "#ffffff", 1.5, [("#6a6a6a", 4.5)])
    assert washed is not None
    seen = color_match.over(washed, "#ffffff")
    assert seen is not None
    assert checked.contrast("#6a6a6a", seen) >= 4.5
    assert 1.0 < _step(washed, "#ffffff") < free


def test_text_that_never_read_on_the_surface_does_not_hold_the_wash_back() -> None:
    """No wash took its contrast, and holding out for it would leave no wash at all."""
    free = color_match.wash("#0000ff", "#ffffff", 1.5)
    assert color_match.wash("#0000ff", "#ffffff", 1.5, [("#eeeeee", 3.0)]) == free


def test_a_wash_is_never_fainter_than_the_least_it_may_be() -> None:
    """Text a hair over its floor would otherwise thin the wash to nothing."""
    washed = color_match.wash("#0000ff", "#ffffff", 1.5, [("#949494", 3.0)], least=1.3)
    assert 1.3 <= _step(washed, "#ffffff") < 1.35


def test_a_colour_too_near_its_surface_to_stand_off_it_comes_back_whole() -> None:
    assert color_match.wash("#eeeeee", "#ffffff", 1.5, least=1.3) == "#eeeeee"
    assert color_match.wash("not a colour", "#ffffff", 1.5) is None
