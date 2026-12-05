"""Recolouring a stock VSCode theme: the walk, the naming, and the two mapping methods.

The perceptual matching itself now lives in `helper/color_match.py` and is tested in
`tests/test_color_match.py` -- including the selection-invisibility rule. What is left here is
what `patch_vsc` still owns: finding every colour in a theme file whatever it is nested
inside, and the difference between mapping each mode against its own palette and writing one
mode's colours for another's matches.
"""

import json
import pathlib
from typing import Any

import checked
import color_match
import list_color_distance
import palette_tokens
import patch_vsc
import pytest
import refresh_vsc_templates
import utils

#: Deliberately far apart in CAM16-UCS, so a wrong match is unambiguous.
PALETTE = {
    "dark": {"background": "#000000", "foreground": "#ffffff", "red": "#ff0000",
             "blue": "#0000ff", "highlight": "#00ff00"},
    "light": {"background": "#ffffff", "foreground": "#000000", "red": "#cc0000",
              "blue": "#0000cc", "highlight": "#00cc00"},
}


@pytest.fixture(scope="module")
def palette_map() -> dict:
    return color_match.build_palette_map(PALETTE)


# ------------------------------------------------------------------------- the walk


def test_replacement_reaches_into_nested_lists_and_dicts(palette_map: dict) -> None:
    """A theme's colours are three containers deep; a walk that stopped short would
    silently leave the syntax highlighting stock."""
    replaced = patch_vsc.dict_replace_value(
        {"tokenColors": [{"settings": {"foreground": "#fe0101"}}]}, palette_map["dark"]
    )
    assert replaced["tokenColors"][0]["settings"]["foreground"] == "#ff0000"


def test_non_colour_values_pass_through_untouched(palette_map: dict) -> None:
    """`scope` strings, names and flags sit beside the colours in the same dicts."""
    original = {
        "name": "dot files", "semanticHighlighting": True, "version": 3,
        "scope": "#notahex", "fontStyle": "italic",
        "scopes": ["punctuation.definition", "storage.modifier"],
    }
    assert patch_vsc.dict_replace_value(dict(original), palette_map["dark"]) == original


def test_a_highlight_background_is_still_excluded_through_the_walk(palette_map: dict) -> None:
    """The exclusion is keyed on the field name, so it has to survive the recursion."""
    replaced = patch_vsc.dict_replace_value(
        {"editor.selectionBackground": "#010101"}, palette_map["dark"]
    )
    assert replaced["editor.selectionBackground"] != "#000000"
    assert patch_vsc.dict_replace_value(
        {"editor.background": "#010101"}, palette_map["dark"]
    )["editor.background"] == "#000000"


# ------------------------------------------------------------------- building a theme


def test_build_themes_names_both_modes(palette_map: dict) -> None:
    defaults = {mode: {"name": "Untitled", "colors": {}} for mode in patch_vsc.MODES}
    themes = patch_vsc.build_themes(defaults, palette_map, "nearest_neighbor")
    assert themes["dark"]["name"] == "dot files (dark)"
    assert themes["light"]["name"] == "dot files (light)"


def test_nearest_neighbour_maps_each_mode_against_its_own_palette(palette_map: dict) -> None:
    defaults = {mode: {"colors": {"editor.foreground": "#fe0101"}} for mode in patch_vsc.MODES}
    themes = patch_vsc.build_themes(defaults, palette_map, "nearest_neighbor")
    assert themes["dark"]["colors"]["editor.foreground"] == "#ff0000"
    assert themes["light"]["colors"]["editor.foreground"] == "#cc0000"


def test_reference_writes_the_dark_value_for_whatever_the_light_palette_matched(
    palette_map: dict,
) -> None:
    """The light theme still matches against the light palette."""
    defaults = {mode: {"colors": {"editor.foreground": "#fe0101"}} for mode in patch_vsc.MODES}
    themes = patch_vsc.build_themes(defaults, palette_map, "reference")
    assert themes["light"]["colors"]["editor.foreground"] == "#ff0000"


# --------------------------------------------------------------------- the stock themes


def test_the_themes_this_patcher_recolours_are_in_the_repository() -> None:
    """build_themes is only meaningful against the stock themes; a rename would strand it."""
    themes = patch_vsc.load_default_themes("configuration/vscode")
    assert set(themes) == set(patch_vsc.MODES)
    assert themes["dark"]["colors"], "the stock dark theme carries no colours"
    assert themes["light"]["colors"], "the stock light theme carries no colours"


def test_every_colour_in_the_stock_themes_is_one_the_matcher_can_read() -> None:
    """A value the matcher returns None for is one that silently stays stock."""
    themes = patch_vsc.load_default_themes("configuration/vscode")
    for mode, theme in themes.items():
        for key, value in theme["colors"].items():
            assert color_match.to_rgb(value) is not None, f"{mode}: {key} = {value!r}"


# ------------------------------------------------------------------------- the base theme
#
# Every colour the template does not name is filled by VSCode from the active theme, unmapped.
# With no theme pinned that was VSCode's default, and 1.140 changed the default from Dark
# Modern to Dark 2026: 155 colours this patcher never saw, grey workbench borders among them.


def _theme_defaults(root: pathlib.Path) -> str:
    """A theme-defaults extension shaped like VSCode's: a manifest and an include chain."""
    themes = root / "themes"
    themes.mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({"contributes": {"themes": [
        {"id": "Dark Modern", "path": "./themes/dark_modern.json"},
        {"id": "Light Modern", "path": "./themes/light_modern.json"},
    ]}}))
    # VSCode's theme files carry comments and trailing commas; json.loads does not accept them.
    (themes / "dark_plus.json").write_text(
        '{\n  // the included base\n  "colors": {"statusBar.border": "#111111", "a": "#222222",},\n}'
    )
    (themes / "dark_modern.json").write_text(
        json.dumps({"include": "./dark_plus.json", "colors": {"a": "#333333"}})
    )
    return str(root)


def test_the_base_theme_resolves_its_include_chain(tmp_path: pathlib.Path) -> None:
    found = patch_vsc.base_theme("dark", (str(tmp_path / "absent"), _theme_defaults(tmp_path)))
    assert found == ("Dark Modern", {"statusBar.border": "#111111", "a": "#333333"}), (
        "the theme overrides what it includes, and the include still contributes the rest"
    )


def test_no_vscode_installed_means_no_base_theme(tmp_path: pathlib.Path) -> None:
    assert patch_vsc.base_theme("dark", (str(tmp_path),)) is None


def test_the_template_wins_over_its_base_and_the_base_fills_the_rest() -> None:
    layered = patch_vsc.with_base_colors(
        {"dark": {"name": "t", "colors": {"a": "#ffffff"}}},
        {"dark": {"a": "#000000", "statusBar.border": "#2a2b2c"}},
    )
    assert layered["dark"]["colors"] == {"a": "#ffffff", "statusBar.border": "#2a2b2c"}
    assert layered["dark"]["name"] == "t"


def test_a_colour_only_the_base_names_is_mapped_to_the_palette(palette_map: dict) -> None:
    """The point of layering: the grey border is recoloured instead of reaching VSCode raw."""
    themes = patch_vsc.build_themes(
        patch_vsc.with_base_colors(
            {mode: {"colors": {}} for mode in patch_vsc.MODES},
            {"dark": {"statusBar.border": "#2a2b2c"}, "light": None},
        ),
        palette_map, "nearest_neighbor",
    )
    assert themes["dark"]["colors"]["statusBar.border"] == "#000000"


def test_the_base_theme_is_pinned_in_the_settings(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "settings.json.template").write_text("{}")
    monkeypatch.setattr(patch_vsc, "template_path", lambda _app, name: str(tmp_path / name))
    assert patch_vsc.apply_to_user_settings({"colors": {}}, "Dark Modern")
    written = json.loads((tmp_path / "settings.json").read_text())
    assert written["workbench.colorTheme"] == "Dark Modern"


# The templates hold the colours of the Modern themes pinned underneath them, which draw the
# activity bar as part of the surface in both modes. Classic Light+ draws it dark in light
# mode too -- white icons on #2c2c2c -- and a light palette maps that to a near-black bar
# beside a light side bar.
@pytest.mark.parametrize("mode", patch_vsc.MODES)
def test_the_templates_draw_the_activity_bar_as_part_of_the_surface(mode: str) -> None:
    colors = patch_vsc.load_default_themes("configuration/vscode")[mode]["colors"]
    assert checked.contrast(colors["activityBar.background"], colors["sideBar.background"]) < 1.1


# ------------------------------------------------------------- refreshing the templates
#
# What VSCode generates for a theme: the colours the theme sets, and, commented out, the
# default of each colour it leaves alone -- or `null` where VSCode draws nothing.
EXPORTED = """{
\t"$schema": "vscode://schemas/color-theme",
\t"type": "dark",
\t"colors": {
\t\t"statusBar.background": "#181818",
\t\t"tab.border": "#2b2b2b",
\t\t//"editorError.foreground": "#f14c4c",
\t\t//"editor.findMatchBorder": null,
\t},
\t"tokenColors": [{"scope": "comment", "settings": {"foreground": "#6a9955"}}]
}"""


def test_an_exported_theme_is_read_as_what_it_sets_and_what_it_leaves_to_vscode() -> None:
    explicit, defaults = refresh_vsc_templates.parse_export(EXPORTED)
    assert explicit == {"statusBar.background": "#181818", "tab.border": "#2b2b2b"}
    assert defaults == {"editorError.foreground": "#f14c4c"}, "a colour VSCode has none for is not one"


def test_a_template_keeps_its_keys_and_takes_vscodes_values() -> None:
    template = {
        "name": "Template (dark)",
        "tokenColors": [{"scope": "comment", "settings": {"foreground": "#7f848e"}}],
        "colors": {
            "editorError.foreground": "#f48771",
            "statusBar.background": "#007acc",
            "editor.findMatchBorder": "#74879f",
        },
    }
    result = refresh_vsc_templates.refreshed(template, *refresh_vsc_templates.parse_export(EXPORTED))
    assert list(result["colors"].items()) == [
        ("editorError.foreground", "#f14c4c"),      # VSCode's default, the theme sets none
        ("statusBar.background", "#181818"),        # the theme's
        ("editor.findMatchBorder", "#74879f"),      # VSCode has no colour for it: kept
        ("tab.border", "#2b2b2b"),                  # the theme's, and new to the template
    ]
    assert result["tokenColors"] == template["tokenColors"], "the syntax rules are not the theme's"
    assert result["name"] == "Template (dark)"


def test_a_refreshed_template_is_not_changed_by_refreshing_it_again() -> None:
    exported = refresh_vsc_templates.parse_export(EXPORTED)
    once = refresh_vsc_templates.refreshed({"colors": {"statusBar.background": "#007acc"}}, *exported)
    assert refresh_vsc_templates.refreshed(once, *exported) == once


def test_a_label_that_vanished_into_its_selection_is_made_legible() -> None:
    light = color_match.build_palette_map({"light": {
        "background": "#e3e3e3", "neutral": "#717171", "foreground": "#000000",
    }})["light"]
    colors = {
        "list.inactiveSelectionBackground": "#717171",
        "list.inactiveSelectionForeground": "#717171",
        "editorOverviewRuler.foreground": "#71717166",
    }
    fixed = color_match.with_legible_text(
        colors, {"list.inactiveSelectionForeground": "#616161"}, light, patch_vsc._background_for
    )
    assert fixed["list.inactiveSelectionForeground"] == "#000000"
    assert fixed["list.inactiveSelectionBackground"] == "#717171", "only the text moves"
    assert fixed["editorOverviewRuler.foreground"] == "#71717166", "translucent is left alone"


# --------------------------------------------------------------------------- list rows
#
# Measured in the explorer with the light palette (background #e3e3e3, neutral #717171): a
# file git ignores is labelled in `gitDecoration.ignoredResourceForeground`, and the row under
# the pointer is washed in `list.hoverBackground`. The two are paired by nothing in their
# names, each matched `neutral` on its own, and the file's name vanished while pointed at.

ROWS = color_match.build_palette_map({"light": {
    "background": "#e3e3e3", "surface": "#c6c6c6", "surface_variant": "#aaaaaa",
    "neutral": "#717171", "foreground": "#0f0f0f", "success": "#567e3f",
}})["light"]


def test_a_hover_that_swallowed_an_ignored_files_name_is_moved_to_a_surface() -> None:
    colors = {
        "sideBar.background": "#e3e3e3",
        "sideBar.foreground": "#0f0f0f",
        "gitDecoration.ignoredResourceForeground": "#717171",
        "gitDecoration.untrackedResourceForeground": "#567e3f",
        "list.hoverBackground": "#717171",
    }
    fixed = patch_vsc.with_legible_rows(colors, ROWS)
    assert fixed["list.hoverBackground"] == "#c6c6c6"
    assert fixed["gitDecoration.ignoredResourceForeground"] == "#717171", "only the wash moves"
    # The dim label cannot reach the floor on any wash -- it has 3.8:1 on the bare side bar --
    # so the wash that costs it least is the one taken.
    ignored = checked.contrast("#717171", fixed["list.hoverBackground"])
    assert ignored > checked.contrast("#717171", "#aaaaaa") > 1
    assert ignored > 2.5


def test_every_row_wash_is_checked_and_not_only_the_hover() -> None:
    colors = {"gitDecoration.ignoredResourceForeground": "#717171"}
    colors.update(dict.fromkeys(patch_vsc.ROW_WASHES, "#717171"))
    fixed = patch_vsc.with_legible_rows(colors, ROWS)
    assert {fixed[key] for key in patch_vsc.ROW_WASHES} == {"#c6c6c6"}


def test_a_wash_every_label_reads_on_is_kept() -> None:
    colors = {"sideBar.foreground": "#0f0f0f", "list.hoverBackground": "#aaaaaa"}
    assert patch_vsc.with_legible_rows(colors, ROWS) == colors


# The selected row of the focused list is not a wash under a label that keeps its colour:
# VSCode draws every label there in `list.activeSelectionForeground`.
def test_the_active_selection_is_left_to_its_own_pair() -> None:
    colors = {
        "gitDecoration.ignoredResourceForeground": "#717171",
        "list.activeSelectionBackground": "#717171",
    }
    assert patch_vsc.with_legible_rows(colors, ROWS) == colors


def test_a_translucent_wash_is_left_alone() -> None:
    colors = {
        "gitDecoration.ignoredResourceForeground": "#717171",
        "list.hoverBackground": "#71717180",
    }
    assert patch_vsc.with_legible_rows(colors, ROWS) == colors


def test_a_palette_without_surface_greys_keeps_its_match() -> None:
    bare = color_match.build_palette_map({"light": {"background": "#e3e3e3", "neutral": "#717171"}})
    colors = {
        "gitDecoration.ignoredResourceForeground": "#717171",
        "list.hoverBackground": "#717171",
    }
    assert patch_vsc.with_legible_rows(colors, bare["light"]) == colors


# ------------------------------------------------------------------------------ code
#
# Both templates carry a dark theme's syntax rules. In light mode the palette's nearest token
# to its pale yellow was the page: 34 rules -- class names, namespaces, imports, Python's
# `self` -- drawn in the colour they are drawn on. A rule has no background key beside it for
# `with_legible_text` to pair it with.

LIGHT_PAGE = color_match.build_palette_map({"light": {
    "background": "#fffaf9", "surface": "#e3dfde", "neutral": "#83807f",
    "foreground": "#383737", "yellow": "#505100", "red": "#7a230e",
}})["light"]

CODE: dict[str, Any] = {
    "colors": {"editor.background": "#ffffff", "editor.foreground": "#000000"},
    "tokenColors": [
        {"name": "Classes", "scope": "entity.name.class", "settings": {"foreground": "#e5c07b"}},
        {"name": "Keywords", "scope": "keyword", "settings": {"foreground": "#8a2a12", "fontStyle": "italic"}},
        {"name": "Unstyled", "scope": "meta.embedded", "settings": {}},
        {"name": "Faint", "scope": "comment", "settings": {"foreground": "#e5c07b80"}},
    ],
    "semanticTokenColors": {
        "variable.defaultLibrary": {"foreground": "#e5c07b"},
        "enumMember": "#e5c07b",
        "keyword": "#8a2a12",
    },
}


def _code(stock: dict = CODE, candidates: list = LIGHT_PAGE) -> tuple[dict, dict]:
    """``stock`` recoloured rule by rule, and the same with what does not read re-picked."""
    plain = patch_vsc.dict_replace_value(stock, candidates)
    return plain, patch_vsc.with_legible_code(plain, stock, candidates)


def test_a_syntax_colour_matched_to_the_page_is_re_picked_in_its_own_hue() -> None:
    plain, read = _code()
    assert plain["tokenColors"][0]["settings"]["foreground"] == "#fffaf9", "the page itself"
    assert read["tokenColors"][0]["settings"]["foreground"] == "#505100"
    assert read["tokenColors"][0]["scope"] == "entity.name.class", "the rest of the rule is kept"


def test_a_syntax_colour_that_reads_is_left_where_it_matched() -> None:
    plain, read = _code()
    assert read["tokenColors"][1] == plain["tokenColors"][1]
    assert read["tokenColors"][1]["settings"]["fontStyle"] == "italic"
    assert read["semanticTokenColors"]["keyword"] == "#7a230e"


def test_a_rule_without_an_opaque_colour_is_left_alone() -> None:
    plain, read = _code()
    assert read["tokenColors"][2] == plain["tokenColors"][2]
    assert read["tokenColors"][3] == plain["tokenColors"][3], "translucent: it reads against a mix"


def test_the_semantic_rules_are_held_to_the_page_too_in_either_form() -> None:
    _, read = _code()
    assert read["semanticTokenColors"]["variable.defaultLibrary"] == {"foreground": "#505100"}
    assert read["semanticTokenColors"]["enumMember"] == "#505100"


def test_a_theme_with_no_editor_in_it_keeps_its_syntax_colours() -> None:
    stock = {"tokenColors": CODE["tokenColors"]}
    plain, read = _code(stock)
    assert read == plain


def test_code_is_made_legible_through_build_themes() -> None:
    palette_map = color_match.build_palette_map({mode: {
        "background": "#fffaf9", "foreground": "#383737", "yellow": "#505100", "red": "#7a230e",
    } for mode in patch_vsc.MODES})
    themes = patch_vsc.build_themes(dict.fromkeys(patch_vsc.MODES, CODE), palette_map, "nearest_neighbor")
    assert themes["light"]["tokenColors"][0]["settings"]["foreground"] == "#505100"


# ------------------------------------------------------------------ what is selected
#
# Matched like everything else, the selected row of a list was `neutral` in one palette and
# `blue_variant` in another, the open menu a third token, and the selected completion the
# popup's own background: a stock selection is as often a pale grey as an accent, so its
# nearest token is an accident. The palette has one way to draw what has focus.

SELECTING = color_match.build_palette_map({"dark": {
    "background": "#101010", "surface": "#2a2a2a", "neutral": "#8c8c8c",
    "foreground": "#e0e0e0", "highlight": "#d060a0", "blue": "#3070c0", "red": "#e06060",
}})["dark"]

STOCK: dict[str, Any] = {
    "colors": {
        "editor.background": "#1f1f1f",
        "editor.foreground": "#cccccc",
        "editor.selectionBackground": "#264f78",
        "editor.inactiveSelectionBackground": "#3a3d41",
        "selection.background": "#256aa7",
        "list.activeSelectionBackground": "#04395e",
        "list.activeSelectionForeground": "#ffffff",
        "editorSuggestWidget.selectedBackground": "#04395e",
        "minimap.selectionHighlight": "#264f78",
        "tab.selectedBackground": "#37373d",
    },
    "tokenColors": [{"scope": "keyword", "settings": {"foreground": "#f44747"}}],
}


def _selected(stock: dict = STOCK, candidates: list = SELECTING) -> tuple[dict, dict]:
    """``stock`` recoloured, and what is declared of it."""
    theme = patch_vsc.dict_replace_value(stock, candidates)
    return theme, patch_vsc.selection_settings(theme, stock, candidates)


def test_a_selection_whose_text_the_theme_sets_is_the_palettes_block() -> None:
    _, declared = _selected()
    assert declared["list.activeSelectionBackground"] == "#d060a0"
    assert declared["list.activeSelectionForeground"] == "#101010"
    assert declared["editorSuggestWidget.selectedBackground"] == "#d060a0", (
        "VSCode calls this one `selected`, and it was matched to the popup it is in"
    )


def test_everything_drawn_on_a_block_is_declared_with_it() -> None:
    """The stock theme names the label and leaves the icon and the matched letters to
    defaults derived from other pairs; on this block they are the label's colour."""
    _, declared = _selected()
    for key in patch_vsc.SELECTED_BLOCKS["list.activeSelectionBackground"]:
        assert declared[key] == "#101010", key
    assert declared["editorSuggestWidget.selectedForeground"] == "#101010"


def test_selected_code_is_washed_and_not_blocked() -> None:
    """Code keeps its syntax colours when selected, so the full accent would swallow them."""
    theme, declared = _selected()
    washed = declared["editor.selectionBackground"]
    assert washed.startswith("#d060a0") and len(washed) == 9
    seen = color_match.over(washed, theme["colors"]["editor.background"])
    assert seen is not None
    assert checked.contrast(theme["colors"]["editor.foreground"], seen) >= color_match.MIN_TEXT_CONTRAST
    assert declared["selection.background"] == washed, "a selection looks one way"


def test_a_live_selection_shows_no_less_than_one_that_lost_focus() -> None:
    """The keyword's red is a hair over its floor on the bare editor, and holding out for
    it alone would thin the wash to nothing."""
    theme, declared = _selected()
    surface = theme["colors"]["editor.background"]
    seen = color_match.over(declared["editor.selectionBackground"], surface)
    assert seen is not None
    faded = checked.contrast(theme["colors"]["editor.inactiveSelectionBackground"], surface)
    assert faded > 1.2, "the stand-in theme has a faded selection to outdo"
    assert checked.contrast(seen, surface) >= faded


def test_the_wash_is_as_visible_as_the_stock_selection_when_the_text_allows() -> None:
    stock = {"colors": {key: STOCK["colors"][key] for key in (
        "editor.background", "editor.foreground", "editor.selectionBackground",
    )}}
    theme, declared = _selected(stock)
    surface = theme["colors"]["editor.background"]
    seen = color_match.over(declared["editor.selectionBackground"], surface)
    assert seen is not None
    wanted = checked.contrast("#264f78", "#1f1f1f")
    assert wanted - 0.05 < checked.contrast(seen, surface) <= wanted


def test_what_marks_a_selection_takes_the_accent_whole() -> None:
    _, declared = _selected()
    assert declared["minimap.selectionHighlight"] == "#d060a0"


def test_several_tabs_picked_together_are_not_what_is_selected() -> None:
    """`selected` in a key is not the test: this one is a wash in every stock theme."""
    _, declared = _selected()
    assert "tab.selectedBackground" not in declared
    assert "editor.inactiveSelectionBackground" not in declared


def test_a_selection_the_theme_does_not_name_is_not_declared() -> None:
    _, declared = _selected({"colors": {"editor.foreground": "#cccccc"}})
    assert declared == {}


def test_a_palette_without_a_highlight_keeps_every_match() -> None:
    bare = [candidate for candidate in SELECTING if candidate["label"] != "highlight"]
    assert _selected(candidates=bare)[1] == {}


def test_text_on_a_block_is_a_grey_that_reads_on_it() -> None:
    """A pale accent on a pale page: the palette's own pair is 1.3:1."""
    pale = color_match.build_palette_map({"light": {
        "background": "#ffffff", "foreground": "#101010", "highlight": "#e0e0a0",
    }})["light"]
    _, declared = _selected(candidates=pale)
    assert declared["list.activeSelectionBackground"] == "#e0e0a0"
    assert declared["list.activeSelectionForeground"] == "#101010"


def test_the_selection_is_declared_through_build_themes_in_the_palette_written(
    palette_map: dict,
) -> None:
    """`reference` writes the dark palette's colours into the light theme: the block too."""
    defaults = {mode: {"colors": {
        "list.activeSelectionBackground": "#e8e8e8", "list.activeSelectionForeground": "#000000",
    }} for mode in patch_vsc.MODES}
    themes = patch_vsc.build_themes(defaults, palette_map, "nearest_neighbor")
    assert themes["light"]["colors"]["list.activeSelectionBackground"] == "#00cc00"
    themes = patch_vsc.build_themes(defaults, palette_map, "reference")
    assert themes["light"]["colors"]["list.activeSelectionBackground"] == "#00ff00"
    assert themes["light"]["colors"]["list.activeSelectionForeground"] == "#000000"


def _bundles() -> list[tuple[str, dict]]:
    """Every bundle this repository ships, completed the way ``main`` completes it.

    Asked of git, for the reason ``utils.tracked_bundles`` gives: a bundle somebody exported
    beside the shipped one would make the result a fact about their machine.
    """
    assets = pathlib.Path(utils.REPOSITORY_ROOT) / "assets"
    return [
        (name, palette_tokens.complete(json.loads((assets / name / "palette.json").read_text(encoding="utf-8"))))
        for name in utils.tracked_bundles()
    ]


# The whole path, against the real templates: whatever a bundle's colours are, no label in a
# list is left in or near the colour of the row it sits on.
@pytest.mark.slow
@pytest.mark.parametrize(("name", "palette"), _bundles(), ids=lambda value: str(value)[:16])
def test_no_bundle_hides_a_label_in_its_own_row(name: str, palette: dict) -> None:
    directory = pathlib.Path(patch_vsc.__file__).resolve().parent.parent / "configuration" / "vscode"
    themes = patch_vsc.build_themes(
        patch_vsc.load_default_themes(str(directory)),
        color_match.build_palette_map(palette), "nearest_neighbor",
    )
    for mode, theme in themes.items():
        colors = theme["colors"]
        for wash in patch_vsc.ROW_WASHES:
            if not patch_vsc._opaque(colors.get(wash)):
                continue
            for key, label in patch_vsc.row_labels(colors).items():
                ratio = checked.contrast(label, colors[wash])
                assert ratio >= 2, f"{name} {mode}: {key} is {ratio:.2f}:1 on {wash}"


# The same path, for what is selected: whatever a bundle's colours are, every selection is the
# palette's accent, shows against what it is drawn on, and can be read.
@pytest.mark.slow
@pytest.mark.parametrize("method", ["nearest_neighbor", "reference"])
@pytest.mark.parametrize(("name", "palette"), _bundles(), ids=lambda value: str(value)[:16])
def test_no_bundle_draws_a_selection_that_cannot_be_seen_or_read(
    name: str, palette: dict, method: str
) -> None:
    directory = pathlib.Path(patch_vsc.__file__).resolve().parent.parent / "configuration" / "vscode"
    palette_map = color_match.build_palette_map(palette)
    themes = patch_vsc.build_themes(patch_vsc.load_default_themes(str(directory)), palette_map, method)
    for mode, theme in themes.items():
        where = f"{name} {mode} ({method})"
        written = palette_map["dark"] if method == "reference" else palette_map[mode]
        by_label = {candidate["label"]: candidate["hex"] for candidate in written}
        colors, accent = theme["colors"], by_label["highlight"]
        greys = [by_label[label] for label in color_match.TEXT_LABELS if label in by_label]
        best = max(checked.contrast(grey, accent) for grey in greys)

        for block, drawn in patch_vsc.SELECTED_BLOCKS.items():
            if block not in colors:
                continue
            assert colors[block] == accent, f"{where}: {block}"
            for key in drawn:
                ratio = checked.contrast(colors[key], accent)
                assert ratio >= min(color_match.MIN_TEXT_CONTRAST, best), (
                    f"{where}: {key} is {ratio:.2f}:1 on its block, and a grey reaches {best:.2f}"
                )

        surface = colors[patch_vsc.CODE_SURFACE]
        faded = colors[patch_vsc.FADED_SELECTION]
        for key in patch_vsc.SELECTED_WASHES:
            assert colors[key].startswith(accent) and len(colors[key]) == 9, f"{where}: {key}"
            seen = color_match.over(colors[key], surface)
            assert seen is not None
            assert checked.contrast(seen, surface) >= checked.contrast(faded, surface), (
                f"{where}: {key} shows less than the selection that lost focus"
            )
            # Read, or read as well as on the selection the editor leaves behind: the wash
            # is never fainter than that one, so that is the most any text can be owed.
            texts = {colors[text]: color_match.MIN_TEXT_CONTRAST for text in patch_vsc.WASHED_TEXT}
            texts.update(dict.fromkeys(patch_vsc.syntax_colors(theme) - set(texts), patch_vsc.MIN_ROW_CONTRAST))
            for text, floor in texts.items():
                if checked.contrast(text, surface) < floor:
                    continue
                owed = min(floor, checked.contrast(text, faded))
                ratio = checked.contrast(text, seen)
                assert ratio >= owed - 0.1, f"{where}: {text} is {ratio:.2f}:1 under {key}"


# And for code: whatever a bundle's colours are, every syntax colour reads on the editor, or
# is the most any colour the palette has can.
@pytest.mark.slow
@pytest.mark.parametrize("method", ["nearest_neighbor", "reference"])
@pytest.mark.parametrize(("name", "palette"), _bundles(), ids=lambda value: str(value)[:16])
def test_no_bundle_draws_code_that_cannot_be_read(name: str, palette: dict, method: str) -> None:
    directory = pathlib.Path(patch_vsc.__file__).resolve().parent.parent / "configuration" / "vscode"
    palette_map = color_match.build_palette_map(palette)
    themes = patch_vsc.build_themes(patch_vsc.load_default_themes(str(directory)), palette_map, method)
    for mode, theme in themes.items():
        surface = theme["colors"][patch_vsc.CODE_SURFACE]
        written = palette_map["dark"] if method == "reference" else palette_map[mode]
        best = max(checked.contrast(candidate["hex"], surface) for candidate in written)
        colours = patch_vsc.syntax_colors(theme)
        assert colours, f"{name} {mode}: the theme draws code in no colour at all"
        for colour in colours:
            ratio = checked.contrast(colour, surface)
            assert ratio >= min(color_match.MIN_TEXT_CONTRAST, best), (
                f"{name} {mode} ({method}): code in {colour} is {ratio:.2f}:1 on the editor"
            )


@pytest.mark.slow
def test_the_distance_report_does_not_count_a_declared_selection_as_a_match() -> None:
    """It moved by design; counted, it would be the furthest replacement in the report."""
    palette = dict(_bundles())["default"]
    keys = {entry.key for entry in list_color_distance.vscode_replacements(palette, "dark")}
    assert "editor.background" in keys
    assert not keys & {*patch_vsc.SELECTED_BLOCKS, *patch_vsc.SELECTED_WASHES}


# ------------------------------------------------------------------------- the keyring
#
# Without a Secret Service VSCode keeps its tokens under a key built into Electron. argv.json
# also carries a per-install crash-reporter id and VSCode's own comments, so it is edited in
# place rather than owned.

ARGV = """// VSCode's own header.
{
\t// "password-store": "commented-out example",
\t"enable-crash-reporter": true,
\t"crash-reporter-id": "keep-me",
\t"password-store": "basic"
}"""


@pytest.fixture
def daemon(tmp_path: pathlib.Path) -> str:
    path = tmp_path / "gnome-keyring-daemon"
    path.write_text("")
    return str(path)


def test_the_basic_store_is_replaced_and_everything_else_kept(
    tmp_path: pathlib.Path, daemon: str
) -> None:
    argv = tmp_path / "argv.json"
    argv.write_text(ARGV)
    assert patch_vsc.use_keyring(str(argv), daemon)
    text = argv.read_text()
    assert '\t"password-store": "gnome-libsecret"' in text
    assert '"password-store": "basic"' not in text
    assert '"crash-reporter-id": "keep-me"' in text
    assert "// VSCode's own header." in text
    assert '// "password-store": "commented-out example"' in text, "a comment is not the key"


def test_a_missing_key_is_added_as_valid_jsonc(tmp_path: pathlib.Path, daemon: str) -> None:
    argv = tmp_path / "argv.json"
    argv.write_text('{\n\t// "password-store": "x",\n\t"enable-crash-reporter": true\n}')
    assert patch_vsc.use_keyring(str(argv), daemon)
    without_comments = "\n".join(
        line for line in argv.read_text().splitlines() if not line.strip().startswith("//")
    )
    assert json.loads(without_comments)["password-store"] == "gnome-libsecret"
    once = argv.read_text()
    patch_vsc.use_keyring(str(argv), daemon)
    assert argv.read_text() == once, "running it again changes nothing"


def test_a_new_install_gets_a_file(tmp_path: pathlib.Path, daemon: str) -> None:
    argv = tmp_path / ".vscode" / "argv.json"
    assert patch_vsc.use_keyring(str(argv), daemon)
    assert json.loads(argv.read_text()) == {"password-store": "gnome-libsecret"}


# Pointing VSCode at a keyring that is not installed leaves it nowhere to keep a sign-in.
def test_without_the_keyring_nothing_changes(tmp_path: pathlib.Path) -> None:
    argv = tmp_path / "argv.json"
    argv.write_text(ARGV)
    assert not patch_vsc.use_keyring(str(argv), str(tmp_path / "absent"))
    assert argv.read_text() == ARGV


# The template's semantic rules were recoloured with everything else and then not written, so
# enum members, constants and built-ins kept the base theme's colours.
def test_the_semantic_token_rules_are_written(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "settings.json.template").write_text("{}")
    monkeypatch.setattr(patch_vsc, "template_path", lambda _app, name: str(tmp_path / name))
    rules = {"enumMember": {"foreground": "#ff0000"}}
    patch_vsc.apply_to_user_settings({"colors": {}, "semanticTokenColors": rules})
    written = json.loads((tmp_path / "settings.json").read_text())
    assert written["editor.semanticTokenColorCustomizations"] == {"enabled": True, "rules": rules}
