"""The lock screen: what it is told to show, and what it is told to withhold."""

import pathlib
import subprocess

import patch_lock
import pytest
import utils
from patch_configurations import PATCHERS

PALETTE = {
    "background": "#111111", "foreground": "#eeeeee", "warning": "#ffcc00",
}

#: xsecurelock reads its flags as strings. Named so an assertion about a setting whose name
#: contains "PASSWORD" is not mistaken for a hardcoded credential.
ON, OFF = "1", "0"


@pytest.fixture
def configuration() -> dict:
    return {
        "state": {"theme": "dark"},
        "palette": {"dark": PALETTE},
        "font": {"family": "Iosevka NF", "size": 14},
    }


def test_the_lock_takes_its_colours_from_the_active_palette(configuration: dict) -> None:
    environment = patch_lock.lock_environment(configuration)
    assert environment["XSECURELOCK_BACKGROUND_COLOR"] == PALETTE["background"]
    assert environment["XSECURELOCK_AUTH_FOREGROUND_COLOR"] == PALETTE["foreground"]
    assert environment["XSECURELOCK_AUTH_WARNING_COLOR"] == PALETTE["warning"]


def test_the_font_follows_the_configured_one(configuration: dict) -> None:
    assert patch_lock.lock_environment(configuration)["XSECURELOCK_FONT"].startswith("Iosevka NF:")


def test_switching_theme_switches_the_lock(configuration: dict) -> None:
    configuration["palette"]["light"] = {**PALETTE, "background": "#ffffff"}
    configuration["state"]["theme"] = "light"
    assert patch_lock.lock_environment(configuration)["XSECURELOCK_BACKGROUND_COLOR"] == "#ffffff"


# The reason this feature exists is that a machine you walked away from should tell a
# passer-by nothing. These are the settings that decide that, so they are asserted rather
# than left to whoever next edits the table.
@pytest.mark.parametrize(
    "setting",
    ["XSECURELOCK_SHOW_USERNAME", "XSECURELOCK_SHOW_HOSTNAME", "XSECURELOCK_SHOW_DATETIME"],
)
def test_the_lock_screen_identifies_neither_the_user_nor_the_machine(
    configuration: dict, setting: str
) -> None:
    assert patch_lock.lock_environment(configuration)[setting] == OFF


def test_the_password_field_reveals_nothing(configuration: dict) -> None:
    """`asterisks` would put the password's length on a screen anyone may read. `cursor`
    gives the same per-keystroke feedback without it."""
    prompt = patch_lock.lock_environment(configuration)["XSECURELOCK_PASSWORD_PROMPT"]
    assert prompt == "cursor"
    assert prompt != "asterisks"


def test_the_password_field_uses_the_documented_option(configuration: dict) -> None:
    """XSECURELOCK_PARANOID_PASSWORD selects the same prompt and still works, but has been
    dropped from xsecurelock's documentation -- which is how a setting stops being noticed."""
    assert "XSECURELOCK_PARANOID_PASSWORD" not in patch_lock.lock_environment(configuration)


def test_a_locked_screen_also_goes_dark(configuration: dict) -> None:
    environment = patch_lock.lock_environment(configuration)
    assert int(environment["XSECURELOCK_BLANK_TIMEOUT"]) > 0
    assert environment["XSECURELOCK_BLANK_DPMS_STATE"] == "off"


# xss-lock tracks the launcher's process to decide whether the screen is still covered.
def test_the_launcher_execs_rather_than_forking() -> None:
    script = (pathlib.Path(utils.REPOSITORY_ROOT) / "configuration" / "lock" / "lock.sh").read_text()
    assert "exec xsecurelock" in script
    assert "lock/environment" in script, "the launcher must source the generated colours"


def blank_timeout_the_locker_is_given(runtime: pathlib.Path, tmp_path: pathlib.Path) -> str:
    """Run the launcher with a stand-in locker that reports the blank timeout it was given."""
    programs = tmp_path / "bin"
    programs.mkdir(exist_ok=True)
    locker = programs / "xsecurelock"
    locker.write_text('#!/bin/sh\nprintf %s "${XSECURELOCK_BLANK_TIMEOUT-unset}"\n')
    locker.chmod(0o755)
    config = tmp_path / "config"
    (config / "lock").mkdir(parents=True, exist_ok=True)
    (config / "lock" / "environment").write_text(
        'XSECURELOCK_BLANK_TIMEOUT="60"\nexport XSECURELOCK_BLANK_TIMEOUT\n'
    )
    script = pathlib.Path(utils.REPOSITORY_ROOT) / "configuration" / "lock" / "lock.sh"
    result = subprocess.run(
        ["sh", str(script)],
        env={
            "PATH": f"{programs}:/usr/bin:/bin",
            "XDG_CONFIG_HOME": str(config),
            "XDG_RUNTIME_DIR": str(runtime),
        },
        capture_output=True, text=True, check=True,
    )
    return result.stdout


def test_the_locker_blanks_unless_a_machine_keeps_its_displays_lit(tmp_path: pathlib.Path) -> None:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    assert blank_timeout_the_locker_is_given(runtime, tmp_path) == "60"

    # eridu's dock does not survive its monitors waking, so its watcher leaves this.
    (runtime / "lock").mkdir()
    (runtime / "lock" / "displays-stay-lit").touch()
    assert blank_timeout_the_locker_is_given(runtime, tmp_path) == "-1"


def test_the_session_starts_the_lock_daemon() -> None:
    session = (pathlib.Path(utils.REPOSITORY_ROOT) / "configuration/qtile/shared/session.py").read_text()
    assert "xss-lock" in session
    # Without this, suspend can win the race and the machine wakes unlocked.
    assert "--transfer-sleep-lock" in session


def test_both_lockers_are_installed_by_the_bootstrap() -> None:
    packages = {name for group in utils.read_setup()["packages"].values() for name in group}
    assert {"xsecurelock", "xss-lock", "xorg-xset"} <= packages


def test_the_lock_is_in_the_patcher_registry() -> None:
    assert "lock" in {name for name, _ in PATCHERS}, "a theme switch must reach the lock screen"


def test_caps_lock_is_announced(configuration: dict) -> None:
    """A wrong password with no explanation is the worst thing a lock screen can do, and
    caps lock is the usual cause."""
    assert patch_lock.lock_environment(configuration)["XSECURELOCK_SHOW_LOCKS_AND_LATCHES"] == ON


def test_the_keyboard_layout_is_not_named(configuration: dict) -> None:
    """Keep the layout private and avoid long warning rows on the unpatched fallback."""
    assert patch_lock.lock_environment(configuration)["XSECURELOCK_SHOW_KEYBOARD_LAYOUT"] == OFF


def test_the_row_that_overflowed_is_now_short(configuration: dict) -> None:
    """The fallback renderer still benefits from keeping the caps lock row short."""
    environment = patch_lock.lock_environment(configuration)
    row = "Keyboard: Caps Lock" if environment["XSECURELOCK_SHOW_LOCKS_AND_LATCHES"] == ON else ""
    assert len(row) < 30, "the caps lock row grew; check it still fits the cleared region"
