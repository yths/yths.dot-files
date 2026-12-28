"""The palette's vocabulary, and what a bundle from before its newest tokens is given.

`palette.json` is written by chromalytica and read here, and nothing but the token names and
their order ties the two together. chromalytica holds the same names and tests them against
the bundle this repository tracks; these hold that bundle to them from this side, so neither
repository can move the vocabulary alone.

The data colours after the roles are optional, which is the part a single tracked bundle
cannot hold in place: it carries them or it does not. So the shapes a file may have, and the
ones it may not, are written out here against palettes made for the purpose.
"""

import itertools
import json
import os
import pathlib
import subprocess
import sys

import checked
import color_match
import palette_tokens
import pytest
import utils

import install

ASSETS = pathlib.Path(utils.REPOSITORY_ROOT) / "assets"

LEGACY = {
    "light": {"background": "#ffffff", "neutral": "#7f7f7f", "foreground": "#3f3f3f"},
    "dark": {"background": "#000000", "neutral": "#808080", "foreground": "#c0c0c0"},
}


def _palette(bundle: str) -> dict[str, dict[str, str]]:
    return json.loads((ASSETS / bundle / "palette.json").read_text(encoding="utf-8"))


# The order is part of the format: an exported palette is diffed against the one it replaces,
# and chromalytica's own contract test compares the two key sequences.
@pytest.mark.parametrize("bundle", utils.tracked_bundles())
def test_a_tracked_bundle_holds_exactly_the_vocabulary_in_order(bundle: str) -> None:
    palette = _palette(bundle)
    assert palette_tokens.violations(palette) == []
    for mode, colours in palette.items():
        assert tuple(colours)[: len(palette_tokens.TOKENS)] == palette_tokens.TOKENS, mode
        assert tuple(colours)[len(palette_tokens.TOKENS) :] == tuple(
            token for token in palette_tokens.DATA_TOKENS if token in colours
        ), mode


def test_the_vocabulary_names_each_token_once() -> None:
    assert len(set(palette_tokens.TOKENS)) == len(palette_tokens.TOKENS) == 25
    everything = palette_tokens.TOKENS + palette_tokens.DATA_TOKENS
    assert len(set(everything)) == len(everything) == 25 + 6 + 9 + 11


# Spelled out rather than counted: the numbers start at one and are not padded, and a range
# that began at nought or a format that wrote `sequential_01` would still count nine.
def test_the_data_colours_are_numbered_from_one_and_unpadded() -> None:
    assert palette_tokens.CATEGORICAL == (
        "categorical_1", "categorical_2", "categorical_3",
        "categorical_4", "categorical_5", "categorical_6",
    )
    assert palette_tokens.SEQUENTIAL == (
        "sequential_1", "sequential_2", "sequential_3", "sequential_4", "sequential_5",
        "sequential_6", "sequential_7", "sequential_8", "sequential_9",
    )
    assert palette_tokens.DIVERGING == (
        "diverging_1", "diverging_2", "diverging_3", "diverging_4", "diverging_5",
        "diverging_6", "diverging_7", "diverging_8", "diverging_9", "diverging_10",
        "diverging_11",
    )
    assert palette_tokens.DATA_TOKENS == (
        palette_tokens.CATEGORICAL + palette_tokens.SEQUENTIAL + palette_tokens.DIVERGING
    )


def test_every_grey_group_is_part_of_the_vocabulary() -> None:
    for group in (palette_tokens.GREYS, palette_tokens.TEXT_GREYS,
                  palette_tokens.SURFACE_GREYS, palette_tokens.DERIVED):
        assert set(group) <= set(palette_tokens.TOKENS)
    assert not palette_tokens.TEXT_GREYS & palette_tokens.SURFACE_GREYS


# The fill of a state is a role like any other in the file, and a grey in no sense: it is
# neither what text is re-picked from nor a wash.
def test_the_fills_of_a_state_are_roles_and_not_greys() -> None:
    assert palette_tokens.STATE_FILLS.issubset(palette_tokens.TOKENS)
    assert palette_tokens.STATE_FILLS.isdisjoint(palette_tokens.GREYS)
    assert palette_tokens.STATE_FILLS.isdisjoint(palette_tokens.DERIVED)


# ------------------------------------------------------------ the shapes a file may have


def _file(light: tuple[str, ...], dark: tuple[str, ...] | None = None) -> dict[str, dict]:
    """A palette holding these keys, ``dark`` the same as ``light`` unless it is given."""
    return {
        "light": dict.fromkeys(light, "#fffaf9"),
        "dark": dict.fromkeys(light if dark is None else dark, "#141313"),
    }


def _moved(keys: tuple[str, ...], token: str, before: str) -> tuple[str, ...]:
    """``keys`` with ``token`` taken out and put back in front of ``before``."""
    rest = [key for key in keys if key != token]
    rest.insert(rest.index(before), token)
    return tuple(rest)


ROLES = palette_tokens.TOKENS
FULL = palette_tokens.file_keys(6, sequential=True, diverging=True)

#: Every combination of data colours a palette may carry: none to six categorical colours,
#: with or without each scale.
SHAPES = list(itertools.product(range(7), (False, True), (False, True)))


def test_a_palette_without_data_colours_is_the_roles_alone() -> None:
    assert palette_tokens.file_keys() == ROLES
    assert palette_tokens.violations(_file(ROLES)) == []


def test_the_data_colours_follow_the_roles_in_a_fixed_order() -> None:
    assert (
        ROLES + palette_tokens.CATEGORICAL + palette_tokens.SEQUENTIAL + palette_tokens.DIVERGING
    ) == FULL
    assert palette_tokens.file_keys(2) == (*ROLES, "categorical_1", "categorical_2")
    assert palette_tokens.file_keys(diverging=True) == ROLES + palette_tokens.DIVERGING


# Each scale may come alone and the categorical colours are independent of both, so no
# combination is refused for what else the palette carries.
@pytest.mark.parametrize(("categorical", "sequential", "diverging"), SHAPES)
def test_every_combination_of_data_colours_is_accepted(
    categorical: int, sequential: bool, diverging: bool
) -> None:
    keys = palette_tokens.file_keys(categorical, sequential=sequential, diverging=diverging)
    assert len(keys) == 25 + categorical + 9 * sequential + 11 * diverging
    assert palette_tokens.violations(_file(keys)) == []


@pytest.mark.parametrize("count", [-1, 7])
def test_no_palette_carries_more_categorical_colours_than_there_are(count: int) -> None:
    with pytest.raises(ValueError, match="0 to 6 categorical"):
        palette_tokens.file_keys(count)


#: The keys of a mode that breaks one rule, and the one line that says which. Each is
#: otherwise valid, so a case that came to be refused for another reason fails here.
REJECTED: dict[str, tuple[tuple[str, ...], str]] = {
    # A gap, or a start that is not 1: a reader takes the first n, and finds fewer.
    "a gap in the categorical colours": (
        (*ROLES, "categorical_1", "categorical_3"),
        "categorical is numbered from 1 without a gap; found: [1, 3]",
    ),
    "categorical colours that do not start at one": (
        (*ROLES, "categorical_2", "categorical_3"),
        "categorical is numbered from 1 without a gap; found: [2, 3]",
    ),
    # A scale is all of its steps: eight of nine is a scale with a hole in it.
    "a sequential scale one step short": (
        ROLES + palette_tokens.SEQUENTIAL[:8],
        "sequential has exactly 9 steps, numbered from 1 to 9; found: [1, 2, 3, 4, 5, 6, 7, 8]",
    ),
    "a sequential scale with a gap": (
        ROLES + palette_tokens.SEQUENTIAL[:4] + palette_tokens.SEQUENTIAL[5:],
        "sequential has exactly 9 steps, numbered from 1 to 9; found: [1, 2, 3, 4, 6, 7, 8, 9]",
    ),
    "a diverging scale of nine steps": (
        ROLES + palette_tokens.DIVERGING[:9],
        "diverging has exactly 11 steps, numbered from 1 to 11; found: [1, 2, 3, 4, 5, 6, 7, 8, 9]",
    ),
    "a diverging scale without its reference step": (
        ROLES + palette_tokens.DIVERGING[:5] + palette_tokens.DIVERGING[6:],
        "diverging has exactly 11 steps, numbered from 1 to 11; "
        "found: [1, 2, 3, 4, 5, 7, 8, 9, 10, 11]",
    ),
    # A step past the end is not a longer scale, it is a name nobody reads.
    "a tenth sequential step": (
        (*ROLES, *palette_tokens.SEQUENTIAL, "sequential_10"),
        "unknown: ['sequential_10']",
    ),
    "a twelfth diverging step": (
        (*ROLES, *palette_tokens.DIVERGING, "diverging_12"),
        "unknown: ['diverging_12']",
    ),
    "a seventh categorical colour": (
        (*ROLES, *palette_tokens.CATEGORICAL, "categorical_7"),
        "unknown: ['categorical_7']",
    ),
    "a categorical colour numbered from nought": (
        (*ROLES, "categorical_0"), "unknown: ['categorical_0']",
    ),
    "a padded categorical number": (
        (*ROLES, "categorical_01"), "unknown: ['categorical_01']",
    ),
    "a padded sequential number": (
        (*ROLES, "sequential_01"), "unknown: ['sequential_01']",
    ),
    "a scale the vocabulary has not got": (
        (*ROLES, "cyclic_1"), "unknown: ['cyclic_1']",
    ),
    # The data colours are extra, never instead: every role stays required.
    "a role given up for data colours": (
        tuple(key for key in FULL if key != "surface_variant"),
        "missing: ['surface_variant']",
    ),
    # File order, which the two contract tests compare and nothing else would notice.
    "a data colour among the roles": (
        _moved(palette_tokens.file_keys(1), "categorical_1", "surface"),
        "the keys are not in file order",
    ),
    "a scale ahead of the categorical colours": (
        ROLES + palette_tokens.SEQUENTIAL + palette_tokens.CATEGORICAL,
        "the keys are not in file order",
    ),
    "the diverging scale ahead of the sequential one": (
        ROLES + palette_tokens.DIVERGING + palette_tokens.SEQUENTIAL,
        "the keys are not in file order",
    ),
    "categorical colours counted downward": (
        (*ROLES, "categorical_2", "categorical_1"),
        "the keys are not in file order",
    ),
    # What sorting the keys as text does: 10 and 11 land between 1 and 2.
    "diverging steps in the order of their spelling": (
        ROLES + tuple(sorted(palette_tokens.DIVERGING)),
        "the keys are not in file order",
    ),
    "two roles the wrong way round": (
        _moved(FULL, "foreground", "background"),
        "the keys are not in file order",
    ),
}


@pytest.mark.parametrize("case", REJECTED)
def test_a_file_that_breaks_one_rule_is_refused_for_it(case: str) -> None:
    keys, reason = REJECTED[case]
    light, dark = palette_tokens.violations(_file(keys))
    assert light.startswith(f"light: {reason}"), light
    assert dark.startswith(f"dark: {reason}"), dark


# `categorical_i` is one category in both modes and a scale's step one position, so a mode
# that carries what the other does not has colours with no counterpart after a theme switch.
@pytest.mark.parametrize(
    ("light", "dark", "found"),
    [
        (palette_tokens.file_keys(5), palette_tokens.file_keys(6),
         "'light': {'categorical': 5, 'sequential': 0, 'diverging': 0}"),
        (palette_tokens.file_keys(3), ROLES,
         "'dark': {'categorical': 0, 'sequential': 0, 'diverging': 0}"),
        (palette_tokens.file_keys(sequential=True), ROLES,
         "'light': {'categorical': 0, 'sequential': 9, 'diverging': 0}"),
        (ROLES, palette_tokens.file_keys(diverging=True),
         "'dark': {'categorical': 0, 'sequential': 0, 'diverging': 11}"),
        (palette_tokens.file_keys(sequential=True), palette_tokens.file_keys(diverging=True),
         "'light': {'categorical': 0, 'sequential': 9, 'diverging': 0}"),
    ],
    ids=["one colour more", "categorical in light only", "sequential in light only",
         "diverging in dark only", "a different scale in each"],
)
def test_data_colours_in_one_mode_only_are_refused(
    light: tuple[str, ...], dark: tuple[str, ...], found: str
) -> None:
    (line,) = palette_tokens.violations(_file(light, dark))
    assert line.startswith("every mode carries the same data colours; found: ")
    assert found in line


# Lowercase is how the roles are written, and a value in another case is a line of diff
# between two exports of one colour.
@pytest.mark.parametrize("value", ["#FFFAF9", "#fff", "fffaf9", "#fffaf9ff", "red", "", None, 0])
@pytest.mark.parametrize("token", ["background", "categorical_1", "sequential_9", "diverging_6"])
def test_a_value_that_is_not_a_lowercase_hex_is_refused(token: str, value: object) -> None:
    palette = _file(FULL)
    palette["dark"][token] = value
    assert palette_tokens.violations(palette) == [
        f"dark: not a lowercase '#rrggbb' string: {{{token!r}: {value!r}}}"
    ]


@pytest.mark.parametrize("modes", [["light"], ["dark", "light"], ["light", "dark", "dim"]])
def test_a_file_is_its_two_modes_light_first(modes: list[str]) -> None:
    palette = {mode: dict.fromkeys(FULL, "#808080") for mode in modes}
    assert palette_tokens.violations(palette) == [
        f"the modes are ['light', 'dark'], in that order; found: {modes}"
    ]


# --------------------------------------------- what a reader of the palette sees of them
#
# A data colour is for the marks of a chart. Everything that reads the palette today draws an
# interface, so a palette that gains them has to change nothing those readers write: see also
# test_color_match.py for the matchers and test_list_palette.py for the patchers.


def _carrying(colours: dict[str, str]) -> dict[str, str]:
    """``colours`` followed by every data colour, each a colour the roles have not got."""
    return colours | {
        token: f"#00{index:02x}00" for index, token in enumerate(palette_tokens.DATA_TOKENS, 1)
    }


def test_the_roles_of_a_mode_are_what_is_left_without_its_data_colours() -> None:
    bundle = _palette("default")["light"]
    plain = {token: bundle[token] for token in palette_tokens.TOKENS}
    assert palette_tokens.roles(_carrying(plain)) == plain
    assert list(palette_tokens.roles(_carrying(plain))) == list(plain)
    assert palette_tokens.roles(plain) == plain
    # The tracked bundle carries data colours of its own, and they are what it loses.
    assert palette_tokens.roles(bundle) == plain
    # A key the vocabulary does not know is not this function's to drop.
    assert palette_tokens.roles({"background": "#000000", "accent": "#ff0000"}) == {
        "background": "#000000", "accent": "#ff0000"
    }


# A matcher takes the nearest token to a stock theme's colour, and the fill of a state is
# the nearest to something: handed the tracked palette whole, VSCode's dark terminal printed
# its bright magenta in `highlight_variant`.
def test_a_matcher_is_handed_neither_a_data_colour_nor_the_fill_of_a_state() -> None:
    bundle = _palette("default")["dark"]
    kept = palette_tokens.matchable(bundle)
    assert list(kept) == [
        token for token in palette_tokens.TOKENS if token not in palette_tokens.STATE_FILLS
    ]
    assert "highlight_variant" in palette_tokens.roles(bundle), "it is a role all the same"
    assert kept == {token: bundle[token] for token in kept}
    # A key the vocabulary does not know is not this function's to drop either.
    assert palette_tokens.matchable({"accent": "#ff0000", "highlight_variant": "#00ff00"}) == {
        "accent": "#ff0000"
    }


def test_completing_a_palette_leaves_its_data_colours_where_they_are() -> None:
    palette = {mode: _carrying(colours) for mode, colours in _palette("default").items()}
    assert palette_tokens.violations(palette) == []
    completed = palette_tokens.complete(palette)
    assert completed == palette
    assert [list(colours) for colours in completed.values()] == [list(FULL), list(FULL)]
    assert palette_tokens.derived(palette) == []


def test_the_installer_reads_a_palette_that_carries_data_colours(
    tmp_path: pathlib.Path,
) -> None:
    palette = {mode: _carrying(colours) for mode, colours in _palette("default").items()}
    path = tmp_path / "palette.json"
    path.write_text(json.dumps(palette), encoding="utf-8")
    read = install.read_palette(str(path))
    assert read == palette
    assert list(read["dark"]) == list(FULL)


# qtile reads `~/.config/config.json` whole and its colours by name, so the keys it never
# asks for have to be ones it can be handed.
def test_qtile_loads_a_palette_that_carries_data_colours(tmp_path: pathlib.Path) -> None:
    root = pathlib.Path(utils.REPOSITORY_ROOT)
    configuration = json.loads((root / "assets/default/config.json").read_text(encoding="utf-8"))
    configuration["monitors"] = {"0": {"scaling_factor": 1, "is_primary": True}}
    configuration["palette"] = {
        mode: _carrying(colours) for mode, colours in _palette("default").items()
    }
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "config.json").write_text(json.dumps(configuration), encoding="utf-8")
    script = (
        "import runpy, sys\n"
        "config = runpy.run_path(sys.argv[1])\n"
        "assert len(config['screens']) == 1\n"
        "assert 'categorical_1' in config['configuration']['palette']['dark']\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(root / "configuration/qtile/config.py")],
        env=os.environ | {"HOME": str(tmp_path), "PYTHONPATH": str(root / "configuration/qtile")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


# ------------------------------------------------------------- a bundle that predates them


def test_a_bundle_without_the_newest_tokens_is_given_them() -> None:
    completed = palette_tokens.complete(LEGACY)
    assert completed["light"]["surface"] == "#dfdfdf"            # a quarter of the way
    assert completed["light"]["surface_variant"] == "#bfbfbf"    # half of the way
    assert completed["light"]["foreground_muted"] == "#5f5f5f"   # between border and text
    assert completed["dark"]["surface"] == "#202020"
    assert "surface" not in LEGACY["light"], "the bundle's own palette is left as it was"


# The generator picks these against the whole grid; a mix of two neighbours is a stand-in for
# that and must never overwrite it.
def test_a_token_the_bundle_carries_is_kept() -> None:
    palette = {"light": {**LEGACY["light"], "surface": "#123456"}}
    assert palette_tokens.complete(palette)["light"]["surface"] == "#123456"


def test_only_what_is_missing_is_reported_as_derived() -> None:
    assert palette_tokens.derived(LEGACY) == ["surface", "surface_variant", "foreground_muted"]
    assert palette_tokens.derived(palette_tokens.complete(LEGACY)) == []
    one_mode_short = {"light": palette_tokens.complete(LEGACY)["light"], "dark": LEGACY["dark"]}
    assert "surface" in palette_tokens.derived(one_mode_short)


# `highlight_variant` is a colour the generator picks from the palette, by what text reads
# on it and by being told from `highlight`. No mix of a bundle's own colours promises
# either, so a bundle exported before it is told what it lacks and is given nothing.
def test_a_bundle_from_before_the_fill_of_a_state_is_given_no_stand_in_for_it() -> None:
    older = {
        mode: {
            token: value for token, value in colours.items()
            if token not in palette_tokens.STATE_FILLS
        }
        for mode, colours in _palette("default").items()
    }
    assert palette_tokens.violations(older) == [
        "light: missing: ['highlight_variant']", "dark: missing: ['highlight_variant']"
    ]
    assert palette_tokens.derived(older) == []
    assert palette_tokens.complete(older) == older


# A mode without the greys to mix from is left without the token, so the consumer fails on
# the name it asked for rather than this raising on one it never mentioned.
def test_a_mode_that_cannot_be_completed_is_left_alone() -> None:
    assert palette_tokens.complete({"light": {"background": "#ffffff"}}) == {
        "light": {"background": "#ffffff"}
    }


def test_a_mix_is_weighted_channel_by_channel() -> None:
    assert palette_tokens.mix("#000000", "#ffffff", 0.5) == "#808080"
    assert palette_tokens.mix("#102030", "#102030", 0.25) == "#102030"
    assert palette_tokens.mix("#000000", "#ff8000", 0) == "#000000"


# ------------------------------------------------ what the greys have to be, in every bundle


def _bundle_modes() -> list[tuple[str, dict[str, str]]]:
    """Every bundle on this machine, completed the way the installer completes it."""
    found = []
    for path in sorted(ASSETS.glob("*/palette.json")):
        palette = palette_tokens.complete(json.loads(path.read_text(encoding="utf-8")))
        found += [(f"{path.parent.name}-{mode}", colours) for mode, colours in palette.items()]
    return found


# Muted text is still text. Whether a bundle ships the token or is given a stand-in, it has
# to clear body-text contrast on the background, or dunst's low-urgency titles do not read.
@pytest.mark.parametrize(("name", "colours"), _bundle_modes(), ids=lambda value: str(value)[:24])
def test_muted_text_reads_on_the_background(name: str, colours: dict[str, str]) -> None:
    ratio = checked.contrast(colours["foreground_muted"], colours["background"])
    assert ratio >= color_match.MIN_TEXT_CONTRAST, f"{name}: {ratio:.2f}:1"


# The two surfaces step away from the background in order, and stop short of the border grey.
@pytest.mark.parametrize(("name", "colours"), _bundle_modes(), ids=lambda value: str(value)[:24])
def test_the_surfaces_step_away_from_the_background(name: str, colours: dict[str, str]) -> None:
    steps = [
        checked.contrast(colours[token], colours["background"])
        for token in ("surface", "surface_variant", "neutral")
    ]
    assert 1 < steps[0] < steps[1] < steps[2], f"{name}: {steps}"
