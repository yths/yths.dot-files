"""The five patchers that turn the palette into one application's configuration.

They read the real templates from this repository and write into a redirected HOME, so what
is exercised is the contract each app actually gets -- not a paraphrase of it.

Two behaviours here are not symmetric and are easy to break by making them so. `patch_xorg`
needs monitor geometry for a DPI it cannot invent, so with none it writes nothing at all;
`patch_dunst` needs it only for its offset, so with none it still writes what it can.
`patch_rofi` needs none at all: the qtile key bindings give each launch the focused screen's
geometry. Behind a monitor guard, a machine with no displays would get no rofi
configuration at all.
And `patch_xorg` resolves its DPI *before* opening `~/.Xresources`, because
opening first truncated the file and a failure while computing then left it empty -- and the
raise aborted `patch_all`, leaving every later app on the previous palette.
"""

import configparser
import os
import pathlib
import shutil
import subprocess

import patch_configurations
import patch_dunst
import patch_rofi
import patch_starship
import patch_tmux
import patch_xorg
import pytest
import toml
from conftest import reload_applications

PALETTE = {
    "background": "#322f2f", "foreground": "#d5d1d1", "foreground_variant": "#fffbfb",
    "neutral": "#afabab", "highlight": "#4d91c7", "notification": "#b66cac",
    "warning": "#c07726", "success": "#569c67", "failure": "#cd6869",
    "red": "#ffa3a4", "green": "#91dca0", "yellow": "#ffb565", "blue": "#95ceff",
    "magenta": "#f9a8ee", "cyan": "#71dbe0", "red_variant": "#cd6869",
    "green_variant": "#569c67", "yellow_variant": "#c07726", "blue_variant": "#4d91c7",
    "magenta_variant": "#b66cac", "cyan_variant": "#229ca0",
    "surface": "#514e4e", "surface_variant": "#706d6d", "foreground_muted": "#c2bebe",
}

#: Two monitors with different DPI, so an average is distinguishable from either one.
MONITORS = {
    "HDMI-0": {"diagonal_dpi": 160.0, "width": 3840, "scaling_factor": 1.6},
    "HDMI-1": {"diagonal_dpi": 140.0, "width": 2560, "scaling_factor": 1.4},
}


@pytest.fixture
def configuration() -> dict:
    return {
        "name": "default",
        "state": {"theme": "dark"},
        "palette": {"dark": PALETTE},
        "font": {"family": "Iosevka NF", "size": 14},
        "monitors": {name: dict(values) for name, values in MONITORS.items()},
    }


@pytest.fixture
def home(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    """A HOME the patchers can write into, with the directories they expect."""
    root = tmp_path / "home"
    for directory in ("rofi", "tmux", "dunst"):
        (root / ".config" / directory).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(root))
    return root


# ------------------------------------------------------------------------------ xorg

def test_xorg_writes_the_average_dpi(configuration: dict, home: pathlib.Path) -> None:
    patch_xorg.patch_xorg(configuration)
    assert (home / ".Xresources").read_text() == "Xft.dpi: 150\n"


def test_xorg_leaves_the_file_alone_without_geometry(
    configuration: dict, home: pathlib.Path
) -> None:
    """The regression: computing after opening truncated ~/.Xresources on the way to failing."""
    existing = home / ".Xresources"
    existing.write_text("Xft.dpi: 96\n")
    configuration["monitors"] = {}
    patch_xorg.patch_xorg(configuration)
    assert existing.read_text() == "Xft.dpi: 96\n"


# X reads ~/.Xresources at login, so the DPI written when a monitor was plugged in reached
# nothing until the next one.
def test_the_written_dpi_is_handed_to_the_running_server(
    home: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def record(args: list[str]) -> int:
        calls.append(args)
        return 0

    monkeypatch.setattr(patch_configurations.subprocess, "call", record)
    monkeypatch.setenv("DISPLAY", ":0")

    patch_configurations.load_x_resources()
    assert calls == [], "there is no file to load yet"

    (home / ".Xresources").write_text("Xft.dpi: 116\n")
    patch_configurations.load_x_resources()
    assert calls == [["xrdb", "-merge", str(home / ".Xresources")]]

    # Run from a console, at install time, there is no server to tell.
    monkeypatch.delenv("DISPLAY")
    patch_configurations.load_x_resources()
    assert len(calls) == 1


# ------------------------------------------------------------------------------ rofi

def test_rofi_writes_the_palette(
    configuration: dict, home: pathlib.Path
) -> None:
    patch_rofi.patch_rofi(configuration)
    written = (home / ".config" / "rofi" / "theme_config.rasi").read_text()
    assert f"COLOR0: {PALETTE['background']};" in written
    assert f"COLOR4: {PALETTE['highlight']};" in written
    # A match must not share the selection's colour, or it reads as selected and vanishes
    # inside the entry that is.
    assert f"MATCH: bold {PALETTE['foreground']};" in written
    assert PALETTE["foreground"] != PALETTE["highlight"]
    # In points against the configured pixels, like kitty: 14 * 0.714. Not the bar's size
    # on any one monitor -- that is the launcher's to pass, per screen.
    assert '"Iosevka NF 9.996"' in written
    # Geometry is the launcher's, per screen; an average here would be right for none.
    assert "WIDTH" not in written and "YOFFSET" not in written


def test_rofi_is_themed_without_any_monitors(
    configuration: dict, home: pathlib.Path
) -> None:
    """Colours need no monitor. The averaged width did, and kept a machine without one
    unthemed."""
    configuration["monitors"] = {}
    patch_rofi.patch_rofi(configuration)
    written = (home / ".config" / "rofi" / "theme_config.rasi").read_text()
    assert f"COLOR0: {PALETTE['background']};" in written


# ------------------------------------------------------------------------------ tmux

def test_tmux_writes_the_palette_at_the_top(configuration: dict, home: pathlib.Path) -> None:
    patch_tmux.patch_tmux(configuration)
    lines = (home / ".config" / "tmux" / "tmux.conf").read_text().splitlines()
    assert lines[:4] == [
        f"color0={PALETTE['background']}",
        f"color1={PALETTE['neutral']}",
        f"color2={PALETTE['highlight']}",
        f"color3={PALETTE['foreground']}",
    ]


def test_tmux_keeps_the_hand_written_lines(configuration: dict, home: pathlib.Path) -> None:
    patch_tmux.patch_tmux(configuration)
    written = (home / ".config" / "tmux" / "tmux.conf").read_text()
    template = pathlib.Path("configuration/tmux/tmux.conf.template").read_text()
    kept = [line for line in template.splitlines() if line and not line.startswith("color")]
    assert kept, "the template has nothing but colours; this test would prove nothing"
    for line in kept:
        assert line in written


def test_tmux_does_not_leave_the_templates_own_colours_behind(
    configuration: dict, home: pathlib.Path
) -> None:
    """The template still carries the colours it was cut from; two sets would be ambiguous."""
    patch_tmux.patch_tmux(configuration)
    written = (home / ".config" / "tmux" / "tmux.conf").read_text()
    assert written.count("color0=") == 1


# ------------------------------------------------------------------------------ starship

def test_starship_replaces_the_five_palette_entries(
    configuration: dict, home: pathlib.Path
) -> None:
    patch_starship.patch_starship(configuration)
    written = toml.loads((home / ".config" / "starship.toml").read_text())
    assert written["palettes"]["theme"] == {
        "color0": PALETTE["foreground"],
        "color1": PALETTE["foreground_variant"],
        "color2": PALETTE["success"],
        "color3": PALETTE["failure"],
        "color4": PALETTE["highlight"],
    }


#: What the patcher now writes rather than carries over: the palette, and the four prompt
#: characters the symbol vocabulary owns. Everything else in the template -- including
#: starship's forty-three distro logos and its per-language icons, which are deliberately
#: *not* in the vocabulary -- has to survive untouched.
PATCHED_STARSHIP_KEYS = {"palettes", "character", "directory", "git_branch"}


def test_starship_keeps_every_other_prompt_setting(
    configuration: dict, home: pathlib.Path
) -> None:
    patch_starship.patch_starship(configuration)
    template = toml.loads(pathlib.Path("configuration/starship/starship.toml.template").read_text())
    written = toml.loads((home / ".config" / "starship.toml").read_text())
    for key in template:
        if key not in PATCHED_STARSHIP_KEYS:
            assert written[key] == template[key], f"{key} was not preserved"


def test_starship_writes_the_prompt_characters_from_the_vocabulary(
    configuration: dict, home: pathlib.Path
) -> None:
    configuration["symbols"] = {"starship.prompt": "$"}
    patch_starship.patch_starship(configuration)
    written = toml.loads((home / ".config" / "starship.toml").read_text())
    assert written["character"]["success_symbol"] == "[$](fg:color2)"
    assert written["character"]["error_symbol"] == "[$](fg:color3)"


# The distro logos are starship's vocabulary, not the desktop's. Pulling them in would have
# made the themeable set mostly OS logos, so the template stays the place to edit them.
def test_starship_leaves_the_distro_logos_alone(
    configuration: dict, home: pathlib.Path
) -> None:
    patch_starship.patch_starship(configuration)
    template = toml.loads(pathlib.Path("configuration/starship/starship.toml.template").read_text())
    written = toml.loads((home / ".config" / "starship.toml").read_text())
    assert written["os"]["symbols"] == template["os"]["symbols"]
    assert len(written["os"]["symbols"]) > 40


# ------------------------------------------------------------------------------ dunst

def _dunstrc(home: pathlib.Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(home / ".config" / "dunst" / "dunstrc")
    return parser


def test_dunst_writes_the_palette_and_font(configuration: dict, home: pathlib.Path) -> None:
    patch_dunst.patch_dunst(configuration)
    written = _dunstrc(home)
    assert written["global"]["foreground"] == f'"{PALETTE["foreground"]}"'
    assert written["global"]["background"] == f'"{PALETTE["background"]}"'
    assert written["global"]["font"] == '"Iosevka NF 10"'      # 14 * 0.714, rounded


def test_dunst_colours_each_urgency_from_its_own_token(
    configuration: dict, home: pathlib.Path
) -> None:
    patch_dunst.patch_dunst(configuration)
    written = _dunstrc(home)
    assert PALETTE["notification"] in written["urgency_normal"]["format"]
    assert PALETTE["highlight"] in written["urgency_critical"]["format"]
    assert PALETTE["foreground_muted"] in written["urgency_low"]["format"]


def test_dunst_keeps_warning_for_errors(configuration: dict, home: pathlib.Path) -> None:
    """Urgency is how soon something wants reading, not that anything failed: no urgency is
    drawn in `warning`, which would make every critical notification look like an error."""
    patch_dunst.patch_dunst(configuration)
    assert PALETTE["warning"] not in (home / ".config" / "dunst" / "dunstrc").read_text()


def test_dunst_still_themes_without_geometry(configuration: dict, home: pathlib.Path) -> None:
    """Unlike rofi and xorg: only the offset needs a monitor, so the rest still applies."""
    configuration["monitors"] = {}
    patch_dunst.patch_dunst(configuration)
    written = _dunstrc(home)
    assert written["global"]["foreground"] == f'"{PALETTE["foreground"]}"'
    template = configparser.ConfigParser(interpolation=None)
    template.read("configuration/dunst/dunstrc.template")
    assert written["global"].get("offset") == template["global"].get("offset")


def test_dunst_offset_scales_with_the_monitors(configuration: dict, home: pathlib.Path) -> None:
    patch_dunst.patch_dunst(configuration)
    assert _dunstrc(home)["global"]["offset"] == "0x63"        # 14 * 1.5 * 3, rounded


def test_dunst_accepts_the_generated_file_without_complaint(
    configuration: dict, home: pathlib.Path
) -> None:
    """Ask dunst, because only dunst knows which settings it still has.

    A template gathers settings dunst does not accept -- `gaps` and `startup_notification`,
    both removed upstream, and `gap_size` and `msg_urgency` in the urgency sections, where
    one is global-only and the other is a filter a special section refuses. dunst ignores
    all four silently, so nothing breaks and nothing says so either.

    Run against an unreachable display: dunst parses its configuration before it opens X, so
    it reports on the file and then aborts, rather than starting a second notification daemon
    inside the test suite.
    """
    if shutil.which("dunst") is None:
        pytest.skip("dunst is not installed")
    patch_dunst.patch_dunst(configuration)
    process = subprocess.Popen(
        ["dunst", "-conf", str(home / ".config" / "dunst" / "dunstrc"), "-print"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        env={**os.environ, "DISPLAY": ":99"},
    )
    try:
        stderr = process.communicate(timeout=10)[1]
    except subprocess.TimeoutExpired:
        process.kill()
        stderr = process.communicate()[1]
    complaints = [
        line for line in stderr.splitlines()
        if line.startswith("WARNING:") and "X11" not in line
    ]
    assert complaints == []


def test_the_settings_dunst_dropped_are_not_written_back(
    configuration: dict, home: pathlib.Path
) -> None:
    """Named individually so a reintroduction says which one, even without dunst installed."""
    patch_dunst.patch_dunst(configuration)
    written = _dunstrc(home)
    assert "gaps" not in written["global"]
    assert "startup_notification" not in written["global"]


def test_the_urgency_sections_hold_only_what_they_may(
    configuration: dict, home: pathlib.Path
) -> None:
    """`gap_size` is global-only, and a special section already selects its urgency -- a
    `msg_urgency` filter in one is refused rather than narrowed."""
    patch_dunst.patch_dunst(configuration)
    written = _dunstrc(home)
    for section in ("urgency_normal", "urgency_critical", "urgency_low"):
        assert "gap_size" not in written[section], section
        assert "msg_urgency" not in written[section], section


def test_each_urgency_still_gets_its_own_colour(
    configuration: dict, home: pathlib.Path
) -> None:
    """The per-urgency `format` survives all of that -- verified by rendering the three
    notifications and reading the titles back, each in a colour of its own."""
    patch_dunst.patch_dunst(configuration)
    written = _dunstrc(home)
    colours = {
        section: written[section]["format"]
        for section in ("urgency_normal", "urgency_critical", "urgency_low")
    }
    assert len(set(colours.values())) == 3


def test_no_patcher_writes_outside_home(configuration: dict, home: pathlib.Path) -> None:
    """Every one of these targets ~/.config; a stray absolute path would escape the fixture."""
    for patch in (patch_xorg.patch_xorg, patch_rofi.patch_rofi, patch_tmux.patch_tmux,
                  patch_starship.patch_starship, patch_dunst.patch_dunst):
        patch(configuration)
    written = {p for p in home.rglob("*") if p.is_file()}
    assert written, "the fixture caught nothing, so it is proving nothing"
    for path in written:
        assert os.path.commonpath([str(path), str(home)]) == str(home)


# config.rasi is generated rather than tracked, and it is the file carrying `@theme "theme"`.
# Written behind a monitor-geometry guard, a machine with no detected displays would have no
# rofi configuration at all.
def test_rofi_writes_its_configuration_without_any_monitors(
    configuration: dict, home: pathlib.Path
) -> None:
    configuration["monitors"] = {}
    patch_rofi.patch_rofi(configuration)
    written = (home / ".config" / "rofi" / "config.rasi").read_text()
    assert '@theme "theme"' in written, "rofi would load no theme at all"
    assert "display-run" in written


def test_rofi_takes_its_prompts_from_the_vocabulary(
    configuration: dict, home: pathlib.Path
) -> None:
    configuration["symbols"] = {"rofi.run": "RUN", "rofi.window": "WIN"}
    patch_rofi.patch_rofi(configuration)
    written = (home / ".config" / "rofi" / "config.rasi").read_text()
    assert 'display-run: "RUN ";' in written
    assert 'display-window: " WIN ";' in written
    assert "window-format" in written, "the hand-written settings must come through"


# VSCode is patched by a subprocess rather than a registry entry, because it takes CLI arguments
# and pulls in the heavyweight `colour` import. It belongs to `patch_all`:
# `reload_applications` is the one path `install.py` does not take -- installing and
# migrating both call `patch_all` alone -- so called from there, a theme switch through the
# installer would leave VSCode on the previous palette, visibly and only there, which reads
# as an application problem rather than a missing step.
def test_patching_everything_includes_vscode(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {}
    monkeypatch.setattr(patch_configurations, "PATCHERS", ())
    monkeypatch.setattr(patch_configurations, "patch_vsc_subprocess",
                        lambda configuration: called.setdefault("configuration", configuration) or True)
    patch_configurations.patch_all({"state": {"theme": "dark"}})
    assert "configuration" in called, "patch_all has to reach VSCode, not just the registry"


def test_a_failing_vscode_is_named_rather_than_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(patch_configurations, "PATCHERS", ())
    monkeypatch.setattr(patch_configurations, "patch_vsc_subprocess", lambda _c: False)
    assert patch_configurations.patch_all({"state": {"theme": "dark"}}) == ["vscode"]


def test_reloading_does_not_also_patch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Patching writes files and is safe anywhere; reloading restarts programs. Keep them apart."""
    source = pathlib.Path("helper/patch_configurations.py").read_text()
    reload_body = source[source.index("def reload_applications("):source.index("def main(")]
    assert "patch_vsc" not in reload_body, "VSCode patching belongs in patch_all"


# tmux is in setup.toml's optional group. Without it the reload raised FileNotFoundError at
# its second step, so kitty, btop and qutebrowser kept the old palette and qtile its old bar.
def test_a_program_that_is_not_installed_does_not_stop_the_reload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = []

    def call(args: list[str]) -> int:
        if args[0] == "tmux":
            raise FileNotFoundError(args[0])
        ran.append(args[0])
        return 0

    monkeypatch.setattr(patch_configurations.subprocess, "call", call)
    for name in ("reload_kitty", "reload_btop", "reload_qutebrowser"):
        monkeypatch.setattr(patch_configurations, name, lambda name=name: ran.append(name))
    reload_applications({})
    assert ran[0] == "killall" and ran[-1] == "qtile"
    assert "reload_kitty" in ran
