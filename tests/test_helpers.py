"""The pure helpers: monitor geometry, dependency bookkeeping, calibration decisions."""

import json
import os
import pathlib
import subprocess
from pathlib import Path
from typing import Any

import apply_icc
import list_dependencies
import pytest
import utils

import install


def monitors(**named: dict[str, Any]) -> dict[str, Any]:
    return {"monitors": named}


# patch_xorg opened ~/.Xresources for writing and *then* divided by the monitor count, so a
# machine reporting none truncated the file to zero bytes and raised, aborting every patcher
# after it. Callers now read None as "leave this app alone".
def test_monitor_average_of_nothing_is_none() -> None:
    assert utils.monitor_average(monitors(), "width") is None
    assert utils.monitor_average({}, "width") is None
    assert utils.monitor_average({"monitors": None}, "width") is None


def test_monitor_average_ignores_monitors_missing_the_key() -> None:
    configuration = monitors(a={"width": 100}, b={"height": 50})
    assert utils.monitor_average(configuration, "width") == 100


def test_monitor_average_of_all_missing_is_none() -> None:
    assert utils.monitor_average(monitors(a={"height": 50}), "width") is None


def test_monitor_average_is_the_mean() -> None:
    assert utils.monitor_average(monitors(a={"dpi": 100}, b={"dpi": 200}), "dpi") == 150


def test_template_path_points_into_the_repository() -> None:
    path = utils.template_path("tmux", "tmux.conf.template")
    assert os.path.isfile(path), "the template a patcher reads must exist"
    assert path.startswith(utils.REPOSITORY_ROOT)


# The dependency table is generated from the imports; these two halves drifting apart is the
# failure it exists to prevent, so the check runs in the gate.
def test_recorded_packages_and_real_imports_agree() -> None:
    assert list_dependencies.mismatches(list_dependencies.third_party_imports()) == []


def test_a_missing_package_is_reported() -> None:
    assert any("no Arch package recorded" in problem
               for problem in list_dependencies.mismatches({"nonexistent": ["a.py"]}))


def test_a_package_nothing_imports_is_reported() -> None:
    problems = list_dependencies.mismatches({})
    assert problems and all("nothing imports it" in problem for problem in problems)


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (["helper/a.py"], "`helper/a.py`"),
        (["helper/a.py", "helper/b.py"], "`helper/a.py`, `helper/b.py`"),
    ],
)
def test_few_users_are_named_individually(paths: list[str], expected: str) -> None:
    assert list_dependencies.describe_users(paths) == expected


def test_many_users_collapse_to_their_directory() -> None:
    paths = [f"widgets/{name}.py" for name in "abcde"]
    assert list_dependencies.describe_users(paths) == "`widgets/` (5 files)"


def test_a_directory_contributing_one_file_is_still_named(tmp_path: Path) -> None:
    described = list_dependencies.describe_users(
        ["a/one.py", "b/1.py", "b/2.py", "b/3.py", "b/4.py"]
    )
    assert "`a/one.py`" in described, "a lone file reads better than a count of one"
    assert "`b/` (4 files)" in described


# Every one of these is an ordinary state, not an error: the desktop installs and runs
# uncalibrated, and apply_icc exits 0 in all of them so a session never fails to start.
def test_no_profile_for_any_display_is_a_reason_to_skip() -> None:
    assert "no display profiles configured" in apply_icc.skip_reason([], [("1", "HDMI-1")])


def test_no_displays_is_a_reason_to_skip() -> None:
    assert apply_icc.skip_reason([], []) == "dispwin reported no displays"


def test_a_display_with_a_profile_goes_ahead() -> None:
    assert apply_icc.skip_reason([("1", "u28d590")], [("1", "HDMI-1")]) == ""


def _edid(name: bytes | None, maker: int = 0x4C2D, product: bytes = b"\x80\x0b") -> bytes:
    """A 128-byte EDID from maker ``SAM`` by default, with or without a name descriptor."""
    edid = bytearray(128)
    edid[8:10] = maker.to_bytes(2, "big")
    edid[10:12] = product
    if name is not None:
        edid[72:90] = b"\0\0\0\xfc\0" + name.ljust(13, b" ")
    return bytes(edid)


def test_a_monitor_is_known_by_the_name_in_its_edid() -> None:
    assert apply_icc.edid_identity(_edid(b"U28D590\n")) == "U28D590"
    # A laptop panel carries no name: its maker's three letters and its product code.
    assert apply_icc.edid_identity(_edid(None, maker=0x30E4, product=b"\x21\x05")) == "LGD0521"
    assert apply_icc.edid_identity(b"") == ""


# eridu's dock numbers its outputs anew whenever it resets, so two monitors needed four
# entries, and the next number it picked would have had none.
def test_a_profile_follows_its_monitor_to_whichever_output_it_is_on() -> None:
    listing = "\n".join([
        "Screen 0: minimum 320 x 200, current 6400 x 1440, maximum 16384 x 16384",
        "DP-3-9 connected primary 2560x1440+1920+0 (normal left inverted) 607mm x 345mm",
        "\tEDID: ",
        *(f"\t\t{_edid(b'U28D590\n').hex()[start : start + 32]}" for start in range(0, 256, 32)),
        "\tmax bpc: 12 ",
        "HDMI-2 disconnected (normal left inverted right x axis y axis)",
    ])
    identities = apply_icc.parse_identities(listing)
    assert identities == {"DP-3-9": "U28D590"}
    mapping = {"monitors": {"U28D590": "u28d590"}, "hosts": {}}
    assert apply_icc.resolve(mapping, "anywhere", [("1", "DP-3-9")], identities) == [("1", "u28d590")]


def test_a_display_without_a_recorded_name_falls_back_to_the_hosts_entry() -> None:
    mapping = {"monitors": {"U28D590": "u28d590"}, "hosts": {"nippur": {"1": "hp", "HDMI-1": "x"}}}
    displays = [("1", "eDP-1"), ("2", "HDMI-1"), ("3", "DP-1")]
    assert apply_icc.resolve(mapping, "nippur", displays, {}) == [("1", "hp"), ("2", "x")]
    assert apply_icc.resolve(mapping, "elsewhere", displays, {}) == []


@pytest.mark.parametrize(
    ("given", "expected"),
    [("U28D590.icc", "u28d590"), ("S27B550_v3.icc", "s27b550-v3"), ("HP", "hp")],
)
def test_profile_names_are_canonicalised(given: str, expected: str) -> None:
    assert apply_icc.canonicalise(given) == expected


# A calibration loaded into the video LUT corrects the greyscale response and nothing else. What
# tells an application the panel's gamut is the `_ICC_PROFILE` X atom, and only `dispwin -I`
# publishes it. Without it every colour-managed program assumes sRGB and skips the transform, so
# two panels with different gamuts stay visibly mismatched -- calibrated, and still wrong. That
# is what this ran as for a while: the atoms were simply absent.
def test_profiles_are_installed_not_only_loaded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    commands = []

    def record(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess:
        commands.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(apply_icc.subprocess, "run", record)
    monkeypatch.setattr(apply_icc.shutil, "which", lambda _name: "/usr/bin/dispwin")
    monkeypatch.setattr(apply_icc, "detect_displays", lambda: [("1", "HDMI-1")])
    monkeypatch.setattr(apply_icc, "detect_identities", lambda: {"HDMI-1": "SOME-MONITOR"})
    monkeypatch.setattr(
        apply_icc, "read_displays", lambda: {"monitors": {"SOME-MONITOR": "p"}, "hosts": {}}
    )
    profile = tmp_path / "p.icc"
    profile.write_bytes(b"")
    monkeypatch.setattr(apply_icc, "profile_path", lambda _name: str(profile))
    monkeypatch.setattr(os.path, "exists", lambda path: path != apply_icc.DISABLED_SENTINEL)

    apply_icc.apply_profiles(verbose=False)
    assert commands, "nothing was handed to dispwin"
    assert "-I" in commands[0], (
        "dispwin was given the profile to load but not to install, so no _ICC_PROFILE atom is "
        f"published and colour-managed applications see nothing: {commands[0]}"
    )


def test_it_is_not_the_run_forever_flag() -> None:
    """`-i` is "run forever with random values", which the hand-written .xinitrc lines used."""
    source = pathlib.Path("helper/apply_icc.py").read_text()
    invocation = source[source.index('["dispwin", "-d", index'):]
    assert '"-i"' not in invocation[:120]


# With no sudo timestamp and a terminal attached, DISPLAY being set must not let pkexec win.
# Without a graphical polkit agent it falls back to its text agent, and polkit 127's
# socket-activated helper rejects that with "No session for cookie" -- logged as a failed
# authentication, so it reads as a wrong password however many times the right one is typed.
def test_a_terminal_is_asked_through_sudo_not_pkexec(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(utils.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(utils.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        utils.subprocess, "run",
        lambda argv, **_kwargs: subprocess.CompletedProcess(argv, 1, b"", b""),
    )
    monkeypatch.setattr(utils.sys.stdin, "isatty", lambda: True)
    monkeypatch.setenv("DISPLAY", ":0")

    assert utils.root_prefix(prompt=True) == ["sudo"]


# A token read with input() echoes and stays in the terminal's scrollback; and a backup per
# re-run leaves one more world-unreadable but never-deleted copy of the old secrets each time.
def test_credentials_are_read_without_echo_and_only_one_backup_is_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    prompts = []
    monkeypatch.setattr(utils.getpass, "getpass", lambda prompt: prompts.append(prompt) or "s3")
    monkeypatch.setattr("builtins.input", lambda *_args: pytest.fail("input() echoes secrets"))
    destination = tmp_path / "credentials.json"
    destination.write_text("{}")
    (tmp_path / "credentials.json.1.bak").write_text("{}")
    (tmp_path / "credentials.json.2.bak").write_text("{}")

    utils.install_credentials(["TOKEN"], str(destination))

    assert prompts == ["Enter the value for TOKEN: "]
    assert destination.read_text().strip().startswith("{")
    assert "s3" in destination.read_text()
    backups = list(tmp_path.glob("credentials.json.*.bak"))
    assert len(backups) == 1
    assert backups[0].stat().st_mode & 0o777 == 0o600



# The file is shared with yths.backend-service. Rewriting it with only the names asked for
# here moved its OBS_PASSWORD into a backup, where nothing reads it.
def test_credentials_are_merged_into_the_file_not_written_afresh(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(utils.getpass, "getpass", lambda _prompt: "new")
    destination = tmp_path / "credentials.json"
    destination.write_text(json.dumps({"IPINFO_TOKEN": "old", "OBS_PASSWORD": "kept"}))

    utils.install_credentials(["IPINFO_TOKEN"], str(destination))

    assert json.loads(destination.read_text()) == {"IPINFO_TOKEN": "new", "OBS_PASSWORD": "kept"}
    assert destination.stat().st_mode & 0o777 == 0o600


def test_only_absent_credentials_are_missing(tmp_path: Path) -> None:
    destination = tmp_path / "credentials.json"
    assert utils.missing_credentials(["A", "B"], str(destination)) == ["A", "B"]
    destination.write_text(json.dumps({"A": ""}))
    assert utils.missing_credentials(["A", "B"], str(destination)) == ["B"]
    destination.write_text("{ torn")
    assert utils.missing_credentials(["A"], str(destination)) == ["A"]

# install_folder tested `exists`, which is False for a dangling link, so a directory link left
# behind by a moved clone fell through to os.symlink and raised FileExistsError.
def test_a_dangling_link_to_a_directory_is_replaced(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    destination = tmp_path / "home" / "app"
    destination.parent.mkdir()
    destination.symlink_to(tmp_path / "gone", target_is_directory=True)
    utils.install_link(str(source), str(destination))
    assert destination.resolve() == source.resolve()


def test_anything_else_at_the_destination_is_backed_up_not_lost(tmp_path: Path) -> None:
    source = tmp_path / "source.conf"
    source.write_text("ours")
    destination = tmp_path / "home" / "deep" / "app.conf"
    utils.install_link(str(source), str(destination))
    assert destination.is_symlink()
    destination.unlink()
    destination.write_text("theirs")
    utils.install_link(str(source), str(destination))
    assert destination.resolve() == source.resolve()
    assert [p.read_text() for p in destination.parent.glob("app.conf.*.bak")] == ["theirs"]


# The installer announced "no profiles, runs uncalibrated" on every machine: it looked for
# the host's name at the top of displays.json, where only `monitors` and `hosts` are. A
# profile recorded under the monitor's own name was never looked for at all.
def test_the_installer_announces_the_profile_a_monitor_is_recorded_under(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(apply_icc, "profile_path", lambda name: f"/profiles/{name}.icc")
    mapping = {"monitors": {"U28D590": "u28d590"}, "hosts": {"elsewhere": {"HDMI-1": "other"}}}
    lines = install.display_calibration(
        mapping, "here", [("1", "DP-2-6"), ("2", "eDP-1")], {"DP-2-6": "U28D590"}
    )
    assert lines[0] == "Display 1 (DP-2-6) will use the u28d590 profile."
    assert lines[1] == "Display 2 (eDP-1) has no profile; it stays uncalibrated."


def test_the_installer_says_so_when_this_machine_has_no_profile_at_all() -> None:
    mapping = {"monitors": {}, "hosts": {"elsewhere": {"HDMI-1": "other"}}}
    (line,) = install.display_calibration(mapping, "here", [("1", "eDP-1")], {})
    assert line.startswith("No display profile is recorded")


# ~/.config/config.json was renamed away and then written in place, on a desktop whose
# widgets read it all the time: one that looked in between found no file, or half of one.
def test_a_file_is_replaced_in_one_step_and_survives_a_write_that_fails(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "config.json"
    target.write_text("old")
    utils.replace_file(str(target), "new")
    assert target.read_text() == "new"

    def fail(_descriptor: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(utils.os, "fsync", fail)
    with pytest.raises(OSError, match="disk full"):
        utils.replace_file(str(target), "never")
    assert target.read_text() == "new"
    assert [path.name for path in tmp_path.iterdir()] == ["config.json"]


def test_replacing_a_file_reached_through_a_link_keeps_the_link(tmp_path: pathlib.Path) -> None:
    real = tmp_path / "repository" / "settings.json"
    real.parent.mkdir()
    real.write_text("old")
    link = tmp_path / "settings.json"
    link.symlink_to(real)
    utils.replace_file(str(link), "new")
    assert link.is_symlink() and real.read_text() == "new"
