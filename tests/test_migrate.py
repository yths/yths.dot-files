"""Migrating an installed configuration, as against installing one.

Two machines, two problems. A new one has no configuration, so installing writes one and the
chosen theme is fully applied. One that has been running for months has a configuration that
predates whatever the repository gained since -- and the consumers of a missing field fall
back rather than fail, which is the good behaviour and also the reason nothing announces that
half the desktop is running on defaults.

Telling the second machine to reinstall would fix the file and reset `state` with it: a
pinned theme reverts to automatic switching, an audio mode goes back to default. That is the
property these tests are here to hold, because it is invisible until the next sunset moves
the theme on a machine that was deliberately pinned.
"""

import json
import pathlib

import pytest
import symbols

import install

PALETTE = {"light": {"background": "#ffffff"}, "dark": {"background": "#000000"}}
BUNDLE_FONT = {"family": "Bundled Font", "size": 11}


@pytest.fixture
def bundle(tmp_path: pathlib.Path) -> str:
    """A bundle that overrides exactly one symbol, so its effect is identifiable."""
    directory = tmp_path / "abundle"
    directory.mkdir()
    (directory / "config.json").write_text(
        json.dumps({"name": "abundle", "font": BUNDLE_FONT, "symbols": {"vpn.off": "GONE"}})
    )
    # The bundle carries its own palette, because that is where a migration reads it from --
    # reading the installed symlink instead is what made switching bundles silently wrong.
    (directory / "palette.json").write_text(json.dumps(PALETTE))
    return str(directory)


@pytest.fixture
def installed(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    """A configuration as an older install left it: no vocabulary, and a state to protect."""
    monkeypatch.setenv("HOME", str(tmp_path))
    palette = tmp_path / ".config" / "palette.json"
    palette.parent.mkdir(parents=True, exist_ok=True)
    palette.write_text(json.dumps(PALETTE))
    return {
        "name": "abundle",
        "palette": {"dark": {}, "light": {}},
        "font": {"family": "Stale", "size": 1},
        "monitors": {"HDMI-0": {"width": 3840}},
        "wallpapers": {"dark": "~/.config/qtile/wallpaper-dark.png"},
        "state": {"theme": "dark", "condition": "normal",
                  "theme_mode": "manual", "audio_mode": "manual"},
        "colors": {"legacy": "#000000"},
    }


# The failure this whole path exists for: a machine installed before the vocabulary existed
# runs an ASCII desktop, silently, until something refreshes the file.
def test_migrating_adds_a_vocabulary_the_configuration_never_had(
    bundle: str, installed: dict
) -> None:
    migrated, changes = install.migrate_configuration(bundle, installed)
    assert migrated["symbols"]["vpn.off"] == "GONE", "the bundle's override must win"
    assert migrated["symbols"]["vpn.on"] == symbols.SYMBOLS["vpn.on"], "the rest are defaults"
    assert migrated["strings"] == symbols.STRINGS
    assert "added symbols" in changes


# The reason migrating is its own path rather than advice to reinstall.
def test_migrating_keeps_the_state_this_machine_is_in(bundle: str, installed: dict) -> None:
    migrated, changes = install.migrate_configuration(bundle, installed)
    assert migrated["state"] == installed["state"]
    assert migrated["state"]["theme_mode"] == "manual", "a pinned theme must survive"
    assert migrated["monitors"] == installed["monitors"]
    assert migrated["wallpapers"] == installed["wallpapers"]
    assert "kept state" in changes


def test_installing_would_have_reset_that_state() -> None:
    """The contrast, asserted so the two paths cannot quietly converge."""
    assert install.SETUP["state"]["theme_mode"] != "manual", (
        "if setup.toml ever pins the theme this test stops meaning anything"
    )
    assert "state" not in ("name", "palette", "font", "symbols", "strings")
    assert "state" in install.MACHINE_OWNED


def test_migrating_drops_a_field_the_schema_no_longer_has(
    bundle: str, installed: dict
) -> None:
    migrated, changes = install.migrate_configuration(bundle, installed)
    assert "colors" not in migrated
    assert any("dropped colors" in change for change in changes)


# Each of these is a copy taken at install time that goes stale when the repository moves.
def test_migrating_re_derives_what_the_repository_owns(bundle: str, installed: dict) -> None:
    migrated, _ = install.migrate_configuration(bundle, installed)
    assert migrated["palette"] == PALETTE, "the palette is re-read from the bundle"
    # "Bundled Font" is on no machine, so this is the fallback -- at the bundle's size, since
    # the size is the theme's whatever family ends up drawing it.
    assert migrated["font"] == {
        "family": install.SETUP["desktop"]["fallback_font_family"], "size": BUNDLE_FONT["size"]
    }
    assert migrated["font"] != installed["font"]


# An install and a migration that disagreed would make a machine look different before and
# after an update with nothing to say why.
def test_installing_and_migrating_agree_on_the_vocabulary(bundle: str) -> None:
    manifest = json.loads((pathlib.Path(bundle) / "config.json").read_text())
    assert install.theme_vocabulary(manifest)["symbols"]["vpn.off"] == "GONE"
    assert set(install.theme_vocabulary(manifest)["symbols"]) == set(symbols.SYMBOLS)


# ------------------------------------------------------------------------ the entry point


def test_migrating_without_a_configuration_says_to_install_instead(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    assert install.run_migration(str(tmp_path / "assets"), None) == 1


def test_migrating_to_a_theme_that_does_not_ship_is_refused(
    tmp_path: pathlib.Path, installed: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".config" / "config.json").write_text(json.dumps(installed))
    assets = tmp_path / "assets"
    assets.mkdir()
    assert install.run_migration(str(assets), "nonesuch") == 1


def test_the_installed_theme_is_migrated_when_none_is_named(
    tmp_path: pathlib.Path, installed: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a machine that has been running, the installed theme and setup.toml's may differ."""
    assets = tmp_path / "assets"
    (assets / "abundle").mkdir(parents=True)
    (assets / "abundle" / "config.json").write_text(
        json.dumps({"name": "abundle", "font": BUNDLE_FONT, "symbols": {"vpn.off": "GONE"}})
    )
    (assets / "abundle" / "palette.json").write_text(json.dumps(PALETTE))
    (tmp_path / ".config" / "config.json").write_text(json.dumps(installed))
    monkeypatch.setattr(install, "generate_application_configuration", lambda _c: None)

    assert install.run_migration(str(assets), None) == 0
    written = json.loads((tmp_path / ".config" / "config.json").read_text())
    assert written["name"] == "abundle"
    assert written["symbols"]["vpn.off"] == "GONE"
    assert written["state"]["theme_mode"] == "manual"


# --------------------------------------------------------------- switching bundles, not just
#
# `--migrate --theme other` is how a personal bundle gets applied without resetting the state a
# full install would. The palette has to come from the bundle asked for: read from
# `~/.config/palette.json`, which points at whichever bundle was installed *last*, the result
# is a configuration named for the new theme wearing the old one's colours. Silently, because
# both are valid palettes and nothing downstream can tell which was asked for.


@pytest.fixture
def two_bundles(tmp_path: pathlib.Path) -> pathlib.Path:
    """Two bundles whose palettes are unmistakably different."""
    assets = tmp_path / "assets"
    for name, colour in (("installed", "#111111"), ("wanted", "#222222")):
        directory = assets / name
        (directory / "wallpapers").mkdir(parents=True)
        (directory / "config.json").write_text(json.dumps({"name": name}))
        (directory / "palette.json").write_text(
            json.dumps({"dark": {"background": colour}, "light": {"background": colour}})
        )
        for filename in ("wallpaper-dark.png", "wallpaper-light.png",
                         "wallpaper-dark-highlight.png", "wallpaper-light-highlight.png"):
            (directory / "wallpapers" / filename).write_bytes(b"png")
    return assets


def test_migrating_to_another_bundle_takes_its_palette(
    two_bundles: pathlib.Path, installed: dict
) -> None:
    migrated, _ = install.migrate_configuration(str(two_bundles / "wanted"), installed)
    assert migrated["name"] == "wanted"
    assert migrated["palette"]["dark"]["background"] == "#222222", (
        "the palette came from the previously installed bundle, not the one asked for"
    )


def test_the_palette_is_read_from_the_bundle_not_the_installed_symlink(
    two_bundles: pathlib.Path, installed: dict, tmp_path: pathlib.Path
) -> None:
    """The symlink points at whichever bundle went in last; the bundle is the truth."""
    stale = tmp_path / ".config" / "palette.json"
    stale.write_text(json.dumps({"dark": {"background": "#deadbe"}, "light": {}}))
    migrated, _ = install.migrate_configuration(str(two_bundles / "wanted"), installed)
    assert migrated["palette"]["dark"]["background"] != "#deadbe"


def test_switching_relinks_the_palette_and_the_wallpapers(
    two_bundles: pathlib.Path, installed: dict, tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A config naming a new theme while the symlinks point at the old one is the same mismatch."""
    installed["name"] = "installed"
    (tmp_path / ".config" / "config.json").write_text(json.dumps(installed))
    (tmp_path / ".config" / "qtile").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(install, "generate_application_configuration", lambda _c: None)

    assert install.run_migration(str(two_bundles), "wanted") == 0

    palette = tmp_path / ".config" / "palette.json"
    assert palette.is_symlink()
    assert palette.resolve() == (two_bundles / "wanted" / "palette.json").resolve()
    wallpaper = tmp_path / ".config" / "qtile" / "wallpaper-dark.png"
    assert wallpaper.resolve() == (two_bundles / "wanted" / "wallpapers"
                                   / "wallpaper-dark.png").resolve()


# A migration runs against a desktop that is already up, which is the whole difference from an
# install. Writing the files and reloading nothing leaves dunst on the old colours, tmux on
# the old status line, qtile on the old bar and kitty on the old palette.
def test_migrating_reloads_the_running_programs(
    two_bundles: pathlib.Path, installed: dict, tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed["name"] = "installed"
    (tmp_path / ".config" / "config.json").write_text(json.dumps(installed))
    (tmp_path / ".config" / "qtile").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(install, "generate_application_configuration", lambda _c: None)

    reloaded = []
    monkeypatch.setattr(install.patch_configurations, "reload_applications",
                        reloaded.append)
    assert install.run_migration(str(two_bundles), "wanted") == 0
    assert reloaded, "a migration that reloads nothing refreshes nothing you can see"


def test_no_reload_leaves_the_running_programs_alone(
    two_bundles: pathlib.Path, installed: dict, tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """For a scripted run, or a machine whose session is not the one being configured."""
    installed["name"] = "installed"
    (tmp_path / ".config" / "config.json").write_text(json.dumps(installed))
    (tmp_path / ".config" / "qtile").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(install, "generate_application_configuration", lambda _c: None)

    reloaded = []
    monkeypatch.setattr(install.patch_configurations, "reload_applications",
                        reloaded.append)
    assert install.run_migration(str(two_bundles), "wanted", reload_applications=False) == 0
    assert reloaded == []


# kitty sets `auto_reload_config` and does watch the file, but relying on that alone left
# terminals on the previous palette. SIGUSR1 is what kitty's own reload_conf_in_all_kitties
# sends, so this asserts the mechanism rather than the nudge.
def test_reloading_signals_kitty_rather_than_trusting_its_watcher() -> None:
    source = pathlib.Path("helper/patch_configurations.py").read_text()
    assert "signal.SIGUSR1" in source
    body = source[source.index("def reload_applications("):source.index("def main(")]
    assert "reload_kitty()" in body


# An install from before the palette became JSON has a `palette.pkl` link and no
# `palette.json`, and `--migrate` on the same theme is how such a machine catches up.
def test_migrating_in_place_replaces_the_legacy_palette_link(
    two_bundles: pathlib.Path, installed: dict, tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed["name"] = "wanted"
    (tmp_path / ".config" / "config.json").write_text(json.dumps(installed))
    legacy = tmp_path / ".config" / "palette.pkl"
    legacy.symlink_to(two_bundles / "wanted" / "config.json")
    (tmp_path / ".config" / "palette.json").unlink()
    monkeypatch.setattr(install, "generate_application_configuration", lambda _c: None)

    assert install.run_migration(str(two_bundles), "wanted") == 0

    assert not legacy.is_symlink()
    palette = tmp_path / ".config" / "palette.json"
    assert palette.resolve() == (two_bundles / "wanted" / "palette.json").resolve()


# A migration reads the file, works for seconds, and writes it back. A widget that recorded
# a state in between -- the theme at sunset, a pinned audio mode -- had it overwritten with
# what the migration read before.
def test_a_state_recorded_while_migrating_is_not_overwritten(
    two_bundles: pathlib.Path, installed: dict, tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed["name"] = "wanted"
    path = tmp_path / ".config" / "config.json"
    path.write_text(json.dumps(installed))
    monkeypatch.setattr(install, "generate_application_configuration", lambda _c: None)
    migrate = install.migrate_configuration

    def migrate_while_a_widget_writes(bundle_path: str, existing: dict) -> tuple[dict, list[str]]:
        current = json.loads(path.read_text())
        current["state"]["theme"] = "recorded-meanwhile"
        path.write_text(json.dumps(current))
        return migrate(bundle_path, existing)

    monkeypatch.setattr(install, "migrate_configuration", migrate_while_a_widget_writes)
    assert install.run_migration(str(two_bundles), "wanted") == 0
    assert json.loads(path.read_text())["state"]["theme"] == "recorded-meanwhile"


def test_the_configuration_is_backed_up_by_copy_and_never_absent(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / ".config" / "config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"name": "before"}')
    seen = []
    replace = install.replace_file

    def replace_and_look(target: str, text: str) -> None:
        seen.append(json.loads(path.read_text())["name"])
        replace(target, text)

    monkeypatch.setattr(install, "replace_file", replace_and_look)
    install.write_configuration({"name": "after"})
    assert seen == ["before"], "the old file has to be there until the new one replaces it"
    assert json.loads(path.read_text())["name"] == "after"
    (backup,) = path.parent.glob("config.json.*.bak")
    assert json.loads(backup.read_text())["name"] == "before"
