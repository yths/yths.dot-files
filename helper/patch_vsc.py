"""Patch the user's Visual Studio Code ``settings.json``.

Maps the active palette's semantic tokens to VSCode editor colors and token colors using
perceptual nearest-color matching (``colour`` library, sRGB → XYZ → ΔE). Handles both
light and dark variants from the active theme bundle.

A match is of one colour at a time, so what is read is looked at again against what it
is read on: a label against its background (:func:`color_match.with_legible_text`), a list
row's label against the wash under it (:func:`with_legible_rows`), code against the editor
(:func:`with_legible_code`).

One thing is declared rather than matched: what is selected, where the selecting is
happening (:func:`selection_settings`). The palette draws focus one way on every surface,
and a stock theme's selection is as often a pale grey as its accent, so its nearest token
says nothing about which it should be.
"""

import argparse
import json
import os
import re
import sys
from typing import TypeGuard

import color_match
import palette_tokens
from utils import logger, template_path


def dict_replace_value(d: dict, colors: list, lookup_colors: list | None = None) -> dict:
    if lookup_colors is None:
        lookup_colors = colors
    replaced = {}
    for key, value in d.items():
        if isinstance(value, dict):
            entry = dict_replace_value(value, colors, lookup_colors)
        elif isinstance(value, list):
            entry = list_replace_value(value, colors, lookup_colors, parent_key=key)
        elif isinstance(value, str) and value.startswith("#"):
            entry = color_match.replace(
                value,
                color_match.filter_candidates(key, colors),
                None if lookup_colors is None
                else color_match.filter_candidates(key, lookup_colors),
            )
        else:
            entry = value
        replaced[key] = entry
    return replaced


def list_replace_value(
    values: list, colors: list, lookup_colors: list | None = None,
    parent_key: str | None = None,
) -> list:
    if lookup_colors is None:
        lookup_colors = colors
    replaced = []
    for value in values:
        if isinstance(value, list):
            entry = list_replace_value(value, colors, lookup_colors, parent_key=parent_key)
        elif isinstance(value, dict):
            entry = dict_replace_value(value, colors, lookup_colors)
        elif isinstance(value, str) and value.startswith("#"):
            entry = color_match.replace(
                value,
                color_match.filter_candidates(parent_key, colors),
                None if lookup_colors is None
                else color_match.filter_candidates(parent_key, lookup_colors),
            )
        else:
            entry = value
        replaced.append(entry)
    return replaced


#: The two variants a bundle carries, and the order they are built in.
MODES = ("dark", "light")

#: Where VSCode reads the settings from. ``install.py`` symlinks the patcher's output here,
#: so this is a fact about the install rather than a path anything below opens.
USER_SETTINGS_PATH = os.path.join("~", ".config", "Code", "User", "settings.json")


#: The built-in theme pinned underneath each template, by its file in VSCode's
#: ``theme-defaults`` extension, and the theme the templates' colours are taken from: see
#: ``refresh_vsc_templates``. Pinned rather than left to VSCode's default: every colour the
#: template does not name falls through to whatever theme is active, and VSCode 1.140
#: changed the default from Dark Modern to Dark 2026 -- whose grey workbench borders appeared
#: around a palette that never asked for them.
BASE_THEME_FILES = {"dark": "dark_modern.json", "light": "light_modern.json"}

#: Where the packaged VSCode builds keep ``theme-defaults``. The first that exists wins.
THEME_DEFAULTS_DIRECTORIES = (
    "/usr/share/code/resources/app/extensions/theme-defaults",
    "/opt/visual-studio-code/resources/app/extensions/theme-defaults",
    "/usr/lib/code/extensions/theme-defaults",
)


def parse_jsonc(raw: str) -> dict:
    """A VSCode theme: JSON with ``//`` comment lines and trailing commas allowed."""
    raw = re.sub(r"^\s*//.*$", "", raw, flags=re.M)
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", raw))


def _read_jsonc(path: str) -> dict:
    with open(path) as handle:
        return parse_jsonc(handle.read())


def base_theme(
    mode: str, directories: tuple[str, ...] = THEME_DEFAULTS_DIRECTORIES
) -> tuple[str, dict[str, str]] | None:
    """The installed base theme for ``mode``: its id, and every colour it sets.

    Colours come with the theme's ``include`` chain resolved, the way VSCode resolves it, so
    the result is what VSCode would fill an unnamed key with. ``None`` when no VSCode
    installation is found, or it no longer ships the file.
    """
    for directory in directories:
        manifest = os.path.join(directory, "package.json")
        if not os.path.exists(manifest):
            continue
        with open(manifest) as handle:
            declared = json.load(handle)["contributes"]["themes"]
        for entry in declared:
            if os.path.basename(entry["path"]) != BASE_THEME_FILES[mode]:
                continue
            # Theme first, then what it includes, then what that includes; applied in
            # reverse, so the innermost is the base and the outermost overrides it.
            themes = []
            path = os.path.join(directory, "themes", BASE_THEME_FILES[mode])
            while path is not None:
                themes.append(_read_jsonc(path))
                include = themes[-1].get("include")
                path = os.path.join(os.path.dirname(path), include) if include else None
            colors: dict[str, str] = {}
            for theme in reversed(themes):
                colors.update(theme.get("colors", {}))
            return entry["id"], colors
    return None


def with_base_colors(defaults: dict[str, dict], bases: dict[str, dict | None]) -> dict[str, dict]:
    """Each template with its base theme's colours underneath, the template winning.

    A key the template does not name is one VSCode fills from the active theme, unmapped --
    so it is mapped here instead, from the theme that would have filled it. The templates
    hold the base themes' colours as of their last refresh, so this adds what a VSCode
    update has given the theme since.
    """
    return {
        mode: {**theme, "colors": {**(bases.get(mode) or {}), **theme.get("colors", {})}}
        for mode, theme in defaults.items()
    }


def load_default_themes(input_path: str | None) -> dict[str, dict]:
    """Read the stock VSCode themes this patcher recolours, one per mode.

    Their colours are what *Developer: Generate Color Theme From Current Settings* writes
    for the base themes, so refreshing them is ``refresh_vsc_templates`` rather than an edit
    here -- which is the point of reading a theme file rather than a hand-maintained list of
    keys.
    """
    directory = input_path if input_path is not None else os.getcwd()
    themes = {}
    for mode in MODES:
        with open(os.path.join(directory, f"template-{mode}-color-theme.json")) as handle:
            themes[mode] = json.load(handle)
    return themes


def build_themes(
    defaults: dict[str, dict], palette_map: dict[str, list], method: str,
    name: str = "dot files",
) -> dict[str, dict]:
    """Recolour both default themes with the active palette.

    ``nearest_neighbor``, the default, maps each mode against its own palette. ``reference``
    differs only for the light theme: colours are still matched against the light palette,
    but the value written is the *dark* palette's entry for whichever token matched.
    """
    themes = {}
    for mode in MODES:
        theme = defaults[mode].copy()
        theme["name"] = f"{name} ({mode})"
        lookup = palette_map["dark"] if method == "reference" and mode == "light" else None
        themes[mode] = dict_replace_value(theme, palette_map[mode], lookup)
        candidates = lookup if lookup is not None else palette_map[mode]
        themes[mode]["colors"] = with_legible_rows(
            color_match.with_legible_text(
                themes[mode].get("colors", {}), theme.get("colors", {}), candidates, _background_for
            ),
            candidates,
        )
        themes[mode] = with_legible_code(themes[mode], theme, candidates)
        # Last: nothing above may take a declared pair for a match to be repaired, and the
        # wash under selected code is measured against the syntax colours as they end up.
        themes[mode]["colors"].update(selection_settings(themes[mode], theme, candidates))
    return themes


#: What code is drawn on, and so what a wash under selected code is laid over.
CODE_SURFACE = "editor.background"


def _background_for(key: str) -> str | None:
    """The surface a ``...Foreground`` key is drawn on, by VSCode's naming, or ``None``."""
    for suffix, replacement in (("Foreground", "Background"), ("foreground", "background")):
        if key.endswith(suffix):
            return key[: -len(suffix)] + replacement
    return None


#: The washes a list or tree draws under a row whose label keeps its own colour. A row that
#: is selected in the list holding focus is absent: there VSCode drops the label's colour for
#: ``list.activeSelectionForeground``, and :func:`selection_settings` declares the pair.
ROW_WASHES = (
    "list.hoverBackground",
    "list.focusBackground",
    "list.inactiveSelectionBackground",
    "list.inactiveFocusBackground",
    "list.dropBackground",
)

#: The colours a label in such a row may be drawn in, besides the ``gitDecoration.*`` ones:
#: the plain label, and the states a tree marks by recolouring it.
ROW_LABELS = (
    "foreground",
    "sideBar.foreground",
    "list.hoverForeground",
    "list.focusForeground",
    "list.inactiveSelectionForeground",
    "list.errorForeground",
    "list.warningForeground",
    "list.deemphasizedForeground",
    "list.highlightForeground",
    "list.invalidItemForeground",
)

#: What a label must keep against the wash under it. WCAG's floor for large text and
#: interface components rather than body text's: an ignored file is drawn dim on purpose,
#: and no wash can give it more than the bare side bar already does. A comment under a
#: selection is held to the same, for the same reason.
MIN_ROW_CONTRAST = 3.0


def _opaque(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and value.startswith("#") and len(value) == 7


def row_labels(colors: dict) -> dict[str, str]:
    """Every opaque colour a list row's label may take, by the key that sets it."""
    keys = [*ROW_LABELS, *(key for key in colors if key.startswith("gitDecoration."))]
    return {key: colors[key] for key in keys if _opaque(colors.get(key))}


def with_legible_rows(colors: dict, candidates: list) -> dict:
    """``colors`` with every row wash that swallowed a label moved to a surface grey.

    A label in the explorer is paired with no background by name: a file git ignores is
    drawn in ``gitDecoration.ignoredResourceForeground`` on the side bar, and on
    ``list.hoverBackground`` once the pointer is over it. Each is matched on its own, so the
    grey meant for the label and the grey meant for the wash can be one token -- the file's
    name then vanishes exactly while it is pointed at. A wash that leaves any label under
    ``MIN_ROW_CONTRAST`` is replaced by whichever surface grey leaves the worst-off label best
    off, if that is an improvement. Translucent washes are left alone, as in
    :func:`with_legible_text`.
    """
    labels = row_labels(colors)
    surfaces = [c["hex"] for c in candidates if c["label"] in color_match.SURFACE_LABELS]
    if not labels or not surfaces:
        return colors

    def worst(wash: str) -> float:
        return min(color_match.contrast(label, wash) or 0 for label in labels.values())

    legible = dict(colors)
    for key in ROW_WASHES:
        wash = colors.get(key)
        if not _opaque(wash) or worst(wash) >= MIN_ROW_CONTRAST:
            continue
        best = max(surfaces, key=worst)
        if worst(best) > worst(wash):
            legible[key] = best
    return legible


# ------------------------------------------------------------------------------ code
#
# A syntax rule has no background beside it to be paired with: every one is drawn on the
# editor. And the syntax rules are a dark theme's in both templates, so on a light page the
# nearest token to a pale yellow is the page itself -- a class's name, drawn in the colour
# it is drawn on.


def _foreground(rule: object) -> str | None:
    """The colour a syntax or semantic rule draws in, if it is one this patcher sets."""
    if isinstance(rule, dict):
        rule = (rule.get("settings") or rule).get("foreground")
    return rule if _opaque(rule) else None


def _with_foreground(rule: object, colour: str) -> object:
    if not isinstance(rule, dict):
        return colour
    if "settings" in rule:
        return {**rule, "settings": {**rule["settings"], "foreground": colour}}
    return {**rule, "foreground": colour}


def syntax_colors(theme: dict) -> set[str]:
    """Every opaque colour ``theme`` draws code in, by its syntax and its semantic rules."""
    rules = [*theme.get("tokenColors", []), *theme.get("semanticTokenColors", {}).values()]
    return {colour for colour in map(_foreground, rules) if colour is not None}


def with_legible_code(theme: dict, stock: dict, candidates: list) -> dict:
    """``theme`` with every syntax colour that does not read on the editor re-picked.

    Code is body text, so it is held to ``color_match.MIN_TEXT_CONTRAST`` against
    ``editor.background``. A rule that falls short is re-picked by
    :func:`color_match.legible_colour`, starting from the colour ``stock`` gives it -- the
    one the theme meant -- so it keeps its hue and gives up the lightness that cost it the
    page. Translucent colours are left alone, and so is a theme with no editor in it.
    """
    surface = theme.get("colors", {}).get(CODE_SURFACE)
    if not _opaque(surface):
        return theme
    candidates = color_match.filter_candidates("foreground", candidates)

    def read(rule: object, meant: object) -> object:
        colour = _foreground(rule)
        if colour is None or (color_match.contrast(colour, surface) or 0) >= color_match.MIN_TEXT_CONTRAST:
            return rule
        chosen = color_match.legible_colour(_foreground(meant) or colour, surface, candidates)
        return rule if chosen is None else _with_foreground(rule, chosen)

    result = dict(theme)
    if "tokenColors" in theme:
        meant = stock.get("tokenColors", [])
        result["tokenColors"] = [
            read(rule, meant[index] if index < len(meant) else rule)
            for index, rule in enumerate(theme["tokenColors"])
        ]
    if "semanticTokenColors" in theme:
        meant_by_name = stock.get("semanticTokenColors", {})
        result["semanticTokenColors"] = {
            name: read(rule, meant_by_name.get(name, rule))
            for name, rule in theme["semanticTokenColors"].items()
        }
    return result


# ------------------------------------------------------------------ what is selected
#
# docs/palette-semantics.md: what has focus is a filled ``highlight`` block with ``background``
# text. The focused window is drawn so, and the chosen launcher entry, and a selected row in
# GTK. VSCode's keys do not say which of them are that -- ``tab.selectedBackground`` is one
# tab of several picked together, ``notebook.selectedCellBackground`` a wash,
# ``checkbox.selectBackground`` not a selection at all -- so they are named here, each with
# the one fact that decides how it can be drawn: whether VSCode lets a theme set the colour
# of what is on it.

#: Selections VSCode draws in a colour a theme sets: each background, with everything drawn
#: on it. These are the palette's block. The text keys are written whether or not the stock
#: theme names them, so that none is left to a default derived from some other pair.
SELECTED_BLOCKS: dict[str, tuple[str, ...]] = {
    "list.activeSelectionBackground": (
        "list.activeSelectionForeground",
        "list.activeSelectionIconForeground",
        "list.focusHighlightForeground",
    ),
    "quickInputList.focusBackground": (
        "quickInputList.focusForeground",
        "quickInputList.focusIconForeground",
        "quickInputList.focusHighlightForeground",
    ),
    "editorSuggestWidget.selectedBackground": (
        "editorSuggestWidget.selectedForeground",
        "editorSuggestWidget.selectedIconForeground",
        "editorSuggestWidget.focusHighlightForeground",
    ),
    "menu.selectionBackground": ("menu.selectionForeground",),
    "menubar.selectionBackground": ("menubar.selectionForeground",),
    "peekViewResult.selectionBackground": ("peekViewResult.selectionForeground",),
    "terminal.selectionBackground": ("terminal.selectionForeground",),
}

#: Selections whose text keeps the colours it had, so a block under it would swallow it: code
#: keeps its syntax colours, and ``editor.selectionForeground`` is applied by the
#: high-contrast themes alone. These are ``highlight`` as a wash. The first is the one the
#: wash is measured on; the others take the same, so a selection looks one way.
SELECTED_WASHES = ("editor.selectionBackground", "selection.background")

#: The body text read on that wash, over ``CODE_SURFACE``, and the selection the editor
#: leaves behind when it loses focus: a wash too, and the one a live selection must outdo.
WASHED_TEXT = ("editor.foreground", "foreground", "input.foreground")
FADED_SELECTION = "editor.inactiveSelectionBackground"

#: What marks a live selection and has nothing drawn on it: the outline of a selected row,
#: which then is the block's own edge, and the selection's place in the minimap.
SELECTION_MARKS = ("list.focusAndSelectionOutline", "minimap.selectionHighlight")


def selection_tokens(colors: dict, candidates: list) -> dict[str, str]:
    """The token each selection key of a theme takes, for the keys that are declared.

    ``colors`` is the theme's, stock or recoloured: only which keys it names is read. A block
    is ``highlight`` with ``background`` text, the pair every other surface uses. If the
    palette's ``background`` does not read on its ``highlight``, the text is the grey that
    does, or failing one the grey that reads best: :func:`color_match.legible`.

    Only a selection the theme names is declared, and what is drawn on a block is declared
    with it. Nothing is, for a palette without the two tokens: every key keeps its match.
    """
    greys = {
        candidate["hex"]: candidate["label"]
        for candidate in reversed(candidates)
        if candidate["label"] in color_match.TEXT_LABELS
    }
    by_label = {candidate["label"]: candidate["hex"] for candidate in candidates}
    if not {"highlight", "background"} <= set(by_label):
        return {}
    text = greys[color_match.legible(by_label["background"], by_label["highlight"], candidates)]
    tokens: dict[str, str] = {}
    for block, drawn in SELECTED_BLOCKS.items():
        if block in colors:
            tokens[block] = "highlight"
            tokens.update(dict.fromkeys(drawn, text))
    marks = [key for key in SELECTION_MARKS if key in colors]
    if _opaque(colors.get(CODE_SURFACE)) and SELECTED_WASHES[0] in colors:
        marks += [key for key in SELECTED_WASHES if key in colors]
    tokens.update(dict.fromkeys(marks, "highlight"))
    return tokens


def selection_wash(theme: dict, stock: dict, accent: str) -> str | None:
    """``accent`` as the wash under selected text in ``theme``, or ``None`` if it has no editor.

    As visible as the stock selection is: it stands as far off the editor as ``stock``'s own
    does off its own, so the theme's design decides the strength and the palette the colour.
    Less where that would cost text its legibility -- body text keeps
    ``color_match.MIN_TEXT_CONTRAST`` and every syntax colour ``MIN_ROW_CONTRAST`` -- and
    never fainter than the theme's ``FADED_SELECTION``: what is being selected does not show
    less than what was, and costs the text on it no more than that already does.
    """
    colors, stock_colors = theme.get("colors", {}), stock.get("colors", {})
    surface = colors.get(CODE_SURFACE)
    stock_surface = stock_colors.get(CODE_SURFACE, "")
    stock_selection = color_match.over(stock_colors.get(SELECTED_WASHES[0], ""), stock_surface)
    if not _opaque(surface) or stock_selection is None:
        return None
    body = [colors[key] for key in WASHED_TEXT if _opaque(colors.get(key))]
    texts = [
        *((text, color_match.MIN_TEXT_CONTRAST) for text in body),
        *((text, MIN_ROW_CONTRAST) for text in [*body, *sorted(syntax_colors(theme))]),
    ]
    faded = color_match.over(colors.get(FADED_SELECTION, ""), surface)
    return color_match.wash(
        accent, surface,
        step=color_match.contrast(stock_selection, stock_surface) or 1.0,
        texts=texts,
        least=(color_match.contrast(faded, surface) or 1.0) if faded else 1.0,
    )


def selection_settings(theme: dict, stock: dict, candidates: list) -> dict[str, str]:
    """What is selected in ``theme``, where the selecting is happening, as the palette draws it.

    ``theme`` is the recoloured theme and ``stock`` the one it was recoloured from. Each key
    :func:`selection_tokens` declares gets its token's colour, whole -- except where the
    text on a selection is not the theme's to set, which gets it as :func:`selection_wash`.
    """
    by_label = {candidate["label"]: candidate["hex"] for candidate in candidates}
    tokens = selection_tokens(theme.get("colors", {}), candidates)
    settings = {key: by_label[label] for key, label in tokens.items()}
    washed = selection_wash(theme, stock, by_label.get("highlight", ""))
    for key in SELECTED_WASHES:
        if key in settings and washed is not None:
            settings[key] = washed
    return settings


def apply_to_user_settings(theme: dict, base_theme_id: str | None = None) -> bool:
    """Write the recoloured theme into VSCode's settings. Returns whether it was written.

    Reads ``settings.json.template`` and writes the result beside it, the way every other
    patcher that has hand-written settings alongside palette-derived ones works. Reading and
    rewriting its own output would make one file both the source of six scalars and the
    home of 487 generated colours -- on a tracked path, where every theme switch dirties
    76 KB of it and a colour fixed by hand is a fix the generator never learns.

    ``install.py`` symlinks the output to ``~/.config/Code/User/settings.json``, so writing
    here is what VSCode reads. A machine without VSCode simply has a file nothing opens.
    """
    template = template_path("vscode", "settings.json.template")
    if not os.path.exists(template):
        logger.info("No settings.json.template; leaving Visual Studio Code alone.")
        return False

    logger.info("Patching Visual Studio Code settings...")
    with open(template) as handle:
        user_settings = json.load(handle)
    user_settings["editor.tokenColorCustomizations"] = {
        "textMateRules": theme.get("tokenColors", [])
    }
    # Semantic highlighting colours the tokens a language server classifies -- enum members,
    # constants, built-ins -- over the TextMate grammar. The template's rules were recoloured
    # with everything else and then dropped here, so those tokens kept the base theme's
    # colours.
    user_settings["editor.semanticTokenColorCustomizations"] = {
        "enabled": theme.get("semanticHighlighting", True),
        "rules": theme.get("semanticTokenColors", {}),
    }
    user_settings["workbench.colorCustomizations"] = theme.get("colors", {})
    if base_theme_id is not None:
        user_settings["workbench.colorTheme"] = base_theme_id
    with open(template_path("vscode", "settings.json"), "w") as handle:
        json.dump(user_settings, handle, indent=4)
    logger.info("Patched Visual Studio Code settings.")
    return True


#: VSCode's own launch arguments. Not a file this repository can own: VSCode writes a
#: per-install crash-reporter id into it, so it is edited in place, one key at a time.
ARGV_PATH = os.path.join("~", ".vscode", "argv.json")

#: What tells VSCode the Secret Service is there: the daemon `gnome-keyring` installs.
KEYRING_DAEMON = "/usr/bin/gnome-keyring-daemon"


def use_keyring(argv_path: str = ARGV_PATH, keyring_daemon: str = KEYRING_DAEMON) -> bool:
    """Point VSCode's secret storage at the keyring, if there is one. Returns whether it did.

    Without a Secret Service VSCode falls back to ``password-store: basic``: its tokens are
    encrypted with a key built into Electron, which any program running as this user can
    undo. With ``gnome-keyring`` installed the store is ``gnome-libsecret`` instead, unlocked
    by the login password. On a machine without the daemon this changes nothing -- pointing
    VSCode at a keyring that is not there leaves it nowhere to keep a sign-in at all.

    ``argv.json`` is JSON with comments, so the key is replaced or added textually rather
    than by a parse and rewrite that would drop them.
    """
    if not os.path.exists(keyring_daemon):
        return False
    path = os.path.expanduser(argv_path)
    entry = '"password-store": "gnome-libsecret"'
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write("{\n\t" + entry + "\n}\n")
        return True
    with open(path) as handle:
        text = handle.read()
    # Anchored to the start of a line, so a commented-out example does not count as set.
    updated, found = re.subn(
        r'(?m)^(\s*)"password-store"\s*:\s*"[^"]*"', lambda m: m.group(1) + entry, text
    )
    if not found:
        closing = updated.rstrip().rfind("}")
        if closing < 0:
            logger.warning(f"{path} is not a JSON object; left it alone.")
            return False
        body = updated[:closing].rstrip()
        separator = "" if body.endswith(("{", ",")) else ","
        updated = f"{body}{separator}\n\t{entry}\n{updated[closing:]}"
    if updated != text:
        with open(path, "w") as handle:
            handle.write(updated)
        logger.info("VSCode now keeps its secrets in the keyring; sign in again after a restart.")
    return True


def write_themes(themes: dict[str, dict], output_path: str) -> None:
    """Save both recoloured themes as standalone files, for inspection or reuse."""
    directory = os.path.expanduser(output_path)
    logger.info(f"Saving patched Visual Studio Code settings to {directory}...")
    for mode in MODES:
        with open(os.path.join(directory, f"vsc_patched_{mode}.json"), "w") as handle:
            json.dump(themes[mode], handle, indent=4)


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--palette-path",
        type=str,
        default=os.path.join("~", ".config", "palette.json"),
        help="Path to the theme's palette.json.",
    )
    parser.add_argument(
        "--mode",
        type=str,
        choices=list(MODES),
        default="dark",
        help="Color mode to patch.",
    )
    parser.add_argument(
        "--method",
        type=str,
        choices=["nearest_neighbor", "reference"],
        default="nearest_neighbor",
        help=(
            "Method by which the colors of the theme are mapped to the "
            "Visual Studio Code configuration."
        ),
    )
    parser.add_argument(
        "--output-path",
        type=str,
        default=None,
        help=(
            "Path to save the patched Visual Studio Code settings. "
            "If not provided, will not output."
        ),
    )
    parser.add_argument(
        "--name",
        type=str,
        default="dot files",
        help="Name recorded inside the generated themes (default: 'dot files').",
    )
    parser.add_argument(
        "--input-path",
        type=str,
        default=None,
        help=(
            "Path to load the Visual Studio Code settings from. "
            "If not provided, will use the current working directory."
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)

    with open(os.path.expanduser(arguments.palette_path), encoding="utf-8") as handle:
        # Completed, because this reads the bundle's own file rather than the configuration
        # install.py wrote: a bundle from before the surface greys has no wash to match onto.
        palette = palette_tokens.complete(json.load(handle))

    palette_map = color_match.build_palette_map(palette)
    bases = {mode: base_theme(mode) for mode in MODES}
    if bases[arguments.mode] is None:
        logger.warning(
            "No VSCode theme-defaults found; colours the template does not name will come "
            "from whatever theme VSCode has active."
        )
    themes = build_themes(
        with_base_colors(
            load_default_themes(arguments.input_path),
            {mode: base[1] if base else None for mode, base in bases.items()},
        ),
        palette_map, arguments.method, arguments.name,
    )

    logger.info(f"Patching Visual Studio Code settings to {arguments.mode} theme...")
    base = bases[arguments.mode]
    apply_to_user_settings(themes[arguments.mode], base[0] if base else None)
    use_keyring()

    if arguments.output_path is not None:
        write_themes(themes, arguments.output_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
