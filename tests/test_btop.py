"""btop's configuration: a generated theme, the settings that select it, and its reload.

btop watches neither file it reads, and would rewrite btop.conf on exit through the symlink
into this repository. So what is pinned here is that the theme is complete and selected, that
btop is told not to write, and that a theme switch signals every running btop.
"""

import pathlib
import re
import signal

import palette_tokens
import patch_btop
import patch_configurations
import pytest

#: One distinct colour per token, so a value in the file identifies the token that wrote it.
PALETTE = {
    token: f"#{index:02x}00{index:02x}" for index, token in enumerate(palette_tokens.TOKENS, start=1)
}

#: Every key btop 1.4's own themes set. A key left out falls back to btop's built-in
#: default, which is a colour from no palette at all.
BTOP_KEYS = {
    "main_bg", "main_fg", "title", "hi_fg", "selected_bg", "selected_fg", "inactive_fg",
    "graph_text", "meter_bg", "proc_misc", "cpu_box", "mem_box", "net_box", "proc_box",
    "div_line", "proc_pause_bg", "proc_follow_bg", "proc_banner_bg", "proc_banner_fg",
    "followed_bg", "followed_fg",
    *(
        f"{gradient}_{stop}"
        for gradient in ("temp", "cpu", "process", "free", "cached", "available", "used",
                         "download", "upload")
        for stop in ("start", "mid", "end")
    ),
}


@pytest.fixture
def configuration() -> dict:
    return {
        "name": "default",
        "state": {"theme": "dark"},
        "palette": {"dark": PALETTE, "light": {**PALETTE, "background": "#fefefe"}},
    }


@pytest.fixture
def written(configuration: dict, tmp_path: pathlib.Path,
            monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    """Patch into a HOME with no ~/.config/btop at all, as on a fresh clone."""
    monkeypatch.setenv("HOME", str(tmp_path))
    patch_btop.patch_btop(configuration)
    return tmp_path / ".config" / "btop"


def test_every_key_btop_draws_with_is_set(configuration: dict) -> None:
    assert set(patch_btop.btop_theme(configuration)) == BTOP_KEYS


def test_every_colour_comes_from_the_palette(configuration: dict) -> None:
    for key, value in patch_btop.btop_theme(configuration).items():
        assert value == "" or value in PALETTE.values(), f"{key} is {value!r}"


def test_the_theme_follows_the_light_dark_switch(configuration: dict) -> None:
    dark = patch_btop.btop_theme(configuration)["main_bg"]
    configuration["state"]["theme"] = "light"
    assert patch_btop.btop_theme(configuration)["main_bg"] == "#fefefe" != dark


def test_the_written_theme_is_the_one_btop_conf_selects(written: pathlib.Path) -> None:
    settings = dict(
        line.split(" = ", 1) for line in (written / "btop.conf").read_text().splitlines()
    )
    name = settings["color_theme"].strip('"')
    theme = (written / "themes" / f"{name}.theme").read_text()
    keys = re.findall(r'^theme\[(\w+)\]="(?:#[0-9a-f]{6})?"$', theme, flags=re.MULTILINE)
    assert set(keys) == BTOP_KEYS
    assert len(theme.splitlines()) == len(BTOP_KEYS), "a line btop would not parse"


def test_btop_is_told_not_to_rewrite_its_configuration(written: pathlib.Path) -> None:
    """Otherwise btop writes every setting it has into the repository when it exits."""
    assert "save_config_on_exit = False" in (written / "btop.conf").read_text().splitlines()


def test_the_patcher_writes_only_its_two_files(written: pathlib.Path) -> None:
    files = sorted(str(p.relative_to(written)) for p in written.rglob("*") if p.is_file())
    assert files == ["btop.conf", f"themes/{patch_btop.THEME_NAME}.theme"]


def test_a_theme_switch_signals_every_running_btop(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setattr(patch_configurations, "signal_every",
                        lambda process, signum: calls.append((process, signum)))
    patch_configurations.reload_btop()
    assert calls == [("btop", signal.SIGUSR2)]


def test_btop_is_a_registered_patcher() -> None:
    assert ("btop", patch_btop.patch_btop) in patch_configurations.PATCHERS
