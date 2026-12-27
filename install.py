"""Install the dot files.

Discovers theme bundles under ``assets/``, picks the one setup.toml names, writes its
``config.json`` (merged with detected monitor geometry, font, and the bundle's palette) to
``~/.config/config.json``, and symlinks each per-app configuration tree from
``configuration/`` into ``~/.config/``. Nothing is copied, so the installed configuration is
this repository. See docs/architecture.md for the full theme-bundle lifecycle.

Two ways in, and the difference is which machine you are on::

    python install.py                 # a new machine: symlink everything, write the
                                      # configuration, apply the theme
    python install.py --migrate       # a machine already installed, after pulling an
                                      # update: refresh the configuration against the
                                      # repository, keeping the state this machine is in

A plain install resets ``state`` to setup.toml's defaults, which is right for a machine that
has none yet and wrong for one that has been running -- a pinned theme would revert to
automatic switching. That is the whole reason migrating is its own path rather than advice to
run the installer again.
"""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from typing import Any

try:
    import loguru

    logger = loguru.logger
except ImportError:
    import logging

    logger = logging.getLogger(__name__)

# helper/ is a directory of scripts that import each other by bare name, so it goes on the
# path once, here, rather than every module there guessing how it was reached.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "helper"))

import apply_icc
import fonts
import git_hooks
import palette_tokens
import patch_configurations
import screen_configuration
import symbols
from utils import (
    authenticate,
    install_credentials,
    install_link,
    merge_overrides,
    missing_credentials,
    read_setup,
    replace_file,
)

#: The repository this installer is part of, resolved through any symlink. Deliberately not
#: DOTFILES_REPOSITORY_PATH: that variable redirects where configuration is *read from*, and
#: following it here could arm the hooks of a clone other than the one being run.
_REPOSITORY_ROOT = os.path.dirname(os.path.realpath(__file__))


def enable_git_hooks() -> None:
    """Arm the pre-commit gate in the repository this installer came from.

    Git will not let a repository configure its own hooks -- ``core.hooksPath`` is local
    configuration, deliberately outside version control, so that cloning can never run code
    the author chose. Every fresh clone therefore starts with the gate off and nothing says
    so. Installing is the one step everyone takes, so the gate is armed from here.

    Never fatal, and never interactive: installing the desktop does not depend on being able
    to commit to the repository it came from, and an installer that stops for a linting gate
    would be worse than one that ships without it.
    """
    enable_script = os.path.join(_REPOSITORY_ROOT, "helper", "hooks", "enable")
    if not os.path.exists(enable_script):
        return
    try:
        # In this clone: the script arms whichever repository it is run inside.
        result = subprocess.run(
            [enable_script], capture_output=True, text=True, check=False, cwd=_REPOSITORY_ROOT
        )
    except OSError as error:
        logger.info(f"Could not arm the pre-commit gate: {error}")
        return
    reported = (result.stdout or result.stderr).strip()
    if result.returncode == 0:
        logger.info(reported or "Armed the pre-commit gate.")
    else:
        logger.info(
            f"The pre-commit gate is not armed ({reported}). Run helper/hooks/enable "
            "from a clone of this repository to arm it."
        )


def install_global_git_hooks() -> None:
    """Install the hooks git runs in every repository, not only in this clone.

    Apart from ``enable_git_hooks``, which arms this repository's gates: these are the
    user's, and go with every commit the machine makes -- see configuration/git/README.md.
    Never fatal, for the same reason: a desktop installs without them.
    """
    if not git_hooks.install():
        logger.info(
            "Run `python helper/git_hooks.py` once the cause is fixed; the desktop does not "
            "depend on it."
        )


def display_calibration(
    mapping: dict[str, dict], host: str, displays: list[tuple[str, str]], identities: dict[str, str]
) -> list[str]:
    """What will happen to display colour here, one line per thing worth saying.

    A profile is found the way ``apply_icc`` finds it at session start -- by the monitor's
    own name first, then by what this host records for the output -- so what is announced is
    what will be applied. ``displays`` is empty when nothing could be asked, as on the
    console a first install runs from.
    """
    recorded = bool(mapping["monitors"] or mapping["hosts"].get(host))
    profiles = dict(apply_icc.resolve(mapping, host, displays, identities))
    if not recorded or (displays and not profiles):
        return [
            f"No display profile is recorded for the monitors of {host!r}. The desktop "
            "installs and runs uncalibrated; to add one, calibrate with displaycal and then "
            "run `python helper/apply_icc.py --import-profile <file>.icc --display <output>`."
        ]
    if not displays:
        lines = [
            "Display profiles are recorded but no display could be queried from here; those "
            "for this machine's monitors will be applied at the next X session start."
        ]
    else:
        lines = []
        for index, output in displays:
            name = profiles.get(index)
            if name and apply_icc.profile_path(name):
                lines.append(f"Display {index} ({output}) will use the {name} profile.")
            elif name:
                lines.append(f"Display {index} ({output}) is mapped to {name}, which is missing.")
            else:
                lines.append(f"Display {index} ({output}) has no profile; it stays uncalibrated.")
    return [*lines, "Create ~/.config/icc/disabled to run uncalibrated without changing anything."]


def report_display_calibration() -> None:
    """Say what will happen to display colour on this machine, and how to change it.

    Calibration is optional and needs a colorimeter, so nothing here prompts or fails.
    The point is that the outcome is stated at install time rather than discovered later
    from a display that looks wrong.
    """
    for line in display_calibration(
        apply_icc.read_displays(),
        platform.node(),
        apply_icc.detect_displays(),
        apply_icc.detect_identities(),
    ):
        logger.info(line)


#: Everything installed verbatim out of ``configuration/``, as (path under configuration/,
#: destination, label). A directory is linked whole, a file on its own. Expressed as data
#: because the alternative is a call pair per entry, in which a missing entry looks exactly
#: like the entries around it.
STATIC_INSTALLS = (
    ("bash/.bashrc", "~/.bashrc", "bash"),
    ("bash/.dircolors", "~/.dircolors", "dircolors"),
    ("xorg/.xinitrc", "~/.xinitrc", "xorg"),
    ("xorg/.Xresources", "~/.Xresources", "xorg"),
    ("hardware/icc", "~/.config/icc", "icc"),
    ("vim/.vimrc", "~/.vimrc", "vim"),
    ("starship/starship.toml", "~/.config/starship.toml", "starship"),
    ("qtile", "~/.config/qtile", "qtile"),
    ("tmux", "~/.config/tmux", "tmux"),
    ("kitty", "~/.config/kitty", "kitty"),
    ("btop", "~/.config/btop", "btop"),
    ("lock", "~/.config/lock", "lock"),
    ("dunst", "~/.config/dunst", "dunst"),
    ("gtk/gtk-3.0", "~/.config/gtk-3.0", "gtk 3"),
    ("gtk/gtk-4.0", "~/.config/gtk-4.0", "gtk 4"),
    ("rofi", "~/.config/rofi", "rofi"),
    ("qutebrowser/config.py", "~/.config/qutebrowser/config.py", "qutebrowser"),
    ("mpv", "~/.config/mpv", "mpv"),
    ("vscode/settings.json", "~/.config/Code/User/settings.json", "Visual Studio Code settings"),
)

#: The four wallpaper variants, as (key in the `wallpapers` block, filename in the bundle).
WALLPAPERS = (
    ("dark", "wallpaper-dark.png"),
    ("light", "wallpaper-light.png"),
    ("dark-highlight", "wallpaper-dark-highlight.png"),
    ("light-highlight", "wallpaper-light-highlight.png"),
)

#: Everything a reader would change lives in setup.toml, not here. See helper/utils.py.
SETUP = read_setup()


class InconsistentBundle(ValueError):
    """A bundle whose directory name and manifest name disagree."""


def discover_themes(assets_folder_path: str) -> dict[str, str]:
    """Map every bundled theme's name to its directory, keyed by the directory.

    The directory name is the identity. ``--theme <name>`` names a directory, so a bundle can
    be picked out of a file listing rather than by opening the JSON inside each one, and
    ``.gitignore`` can carry ``!assets/default/`` and mean something.

    The manifest's ``name`` has to agree, and is checked rather than trusted. The two are
    written from one value by ``yths.themes``, but nothing here can enforce that at the far
    end -- and a disagreement is not cosmetic: ``--theme <name>`` names a directory, while
    everything downstream, ``patch_plymouth``'s boot splash among it, reads the manifest's
    ``name``, so a bundle whose two disagree is installed under one identity and configured
    under another. Refused here, before anything is installed, rather than found later.

    Sorted so the numbering the prompt shows is the same on every machine; ``os.listdir``
    order is not.
    """
    theme_paths = {}
    disagreements = []
    for entry in sorted(os.listdir(assets_folder_path)):
        manifest = os.path.join(assets_folder_path, entry, "config.json")
        if not os.path.isfile(manifest):
            continue
        with open(manifest, encoding="utf-8") as handle:
            declared = json.load(handle).get("name")
        if declared != entry:
            disagreements.append(
                f"  assets/{entry}/ has a manifest naming it {declared!r}"
            )
            continue
        theme_paths[entry] = os.path.dirname(manifest)
    if disagreements:
        raise InconsistentBundle(
            "A theme bundle's directory and its manifest disagree about its name:\n"
            + "\n".join(disagreements)
            + "\nRename the directory, or fix the manifest, so the two match."
        )
    return theme_paths


def select_theme(theme_paths: dict[str, str], requested: str | None) -> str:
    """Return the theme to install, prompting only when one was not named.

    Resolved before anything is installed, so an unknown ``--theme`` exits without having
    already replaced half the configuration.
    """
    theme_names = sorted(theme_paths)
    if requested is not None:
        if requested not in theme_paths:
            sys.exit(
                f"Unknown theme {requested!r}. Available: {', '.join(theme_names)}."
            )
        return requested

    for index, name in enumerate(theme_names):
        print(f"[{index}] {name}")
    while True:
        user_input = input(
            f"Select a theme by number or name (default = {theme_names[0]}): "
        ).strip()
        if not user_input:
            return theme_names[0]
        if user_input.isdigit() and int(user_input) < len(theme_names):
            return theme_names[int(user_input)]
        if user_input in theme_paths:
            return user_input
        print(
            f"  Not a valid choice. Enter 0-{len(theme_names) - 1}, "
            f"or one of: {', '.join(theme_names)}."
        )


def install_static_configuration(configuration_folder_path: str) -> None:
    """Link every per-app configuration into place. Nothing here depends on the theme."""
    for relative_path, destination, label in STATIC_INSTALLS:
        source = os.path.join(configuration_folder_path, relative_path)
        install_link(source, os.path.expanduser(destination), label)


def install_palette(bundle_path: str) -> None:
    """Link the bundle's ``palette.json`` to ``~/.config/palette.json``.

    JSON and not a pickle: unpickling a file dropped into ``assets/`` by another tool runs
    whatever code it holds, and the palette is plain data. A ``~/.config/palette.pkl``
    symlink left by an older install is removed so nothing finds it.
    """
    palette_path = os.path.join(bundle_path, "palette.json")
    if not os.path.isfile(palette_path):
        sys.exit(
            f"{bundle_path} has no palette.json. Convert an older bundle once with "
            f"`python helper/convert_palette.py {bundle_path}`."
        )
    install_link(
        palette_path,
        os.path.expanduser(os.path.join("~", ".config", "palette.json")),
        "palette",
    )
    legacy = os.path.expanduser(os.path.join("~", ".config", "palette.pkl"))
    if os.path.islink(legacy):
        os.unlink(legacy)
        logger.info(f"Removed the obsolete {legacy} link.")


def read_palette(path: str) -> dict[str, dict[str, str]]:
    """A bundle's palette, with the tokens it predates derived from the ones it has.

    The vocabulary grew three greys -- ``surface``, ``surface_variant``, ``foreground_muted``
    -- and a bundle exported before them is still a theme somebody uses. It gets stand-ins
    mixed from its own greys, and a line saying so: they are an approximation of what the
    generator would choose, and exporting the theme again is what replaces them.
    """
    with open(path, encoding="utf-8") as handle:
        palette = json.load(handle)
    stand_ins = palette_tokens.derived(palette)
    if stand_ins:
        logger.info(
            f"{path} predates {', '.join(stand_ins)}; derived them from its other greys. "
            "Export the theme again to have them chosen by the generator."
        )
    return palette_tokens.complete(palette)


def install_wallpapers(bundle_path: str) -> dict[str, str]:
    """Link the bundle's wallpapers into place and return the `wallpapers` block for them."""
    wallpapers = {}
    for key, filename in WALLPAPERS:
        destination = f"~/.config/qtile/{filename}"
        install_link(
            os.path.join(bundle_path, "wallpapers", filename),
            os.path.expanduser(destination),
            f"wallpaper {key}",
        )
        wallpapers[key] = destination
    return wallpapers


def assemble_configuration(bundle_path: str, wallpapers: dict[str, str]) -> dict[str, Any]:
    """Build ``~/.config/config.json`` from the bundle plus what this machine reports.

    ``name`` survives from the bundle's own manifest, and so do its ``symbols`` and
    ``strings`` -- but as overrides rather than as values: they are merged over the ASCII
    vocabulary in ``helper/symbols.py``, so a bundle carrying neither still produces a
    desktop that renders without a Nerd Font. Monitors come from the detected hardware, the
    palette from the installed ``palette.json``, and the wallpaper paths from wherever the
    installer just put them -- which is why a bundle's copy of any of *those* can rot without
    anything failing. See docs/architecture.md for the contract.
    """
    with open(os.path.join(bundle_path, "config.json"), encoding="utf-8") as handle:
        configuration = json.load(handle)
    configuration.pop("colors", None)

    configuration["monitors"] = screen_configuration.get()
    configuration["palette"] = read_palette(
        os.path.expanduser(os.path.join("~", ".config", "palette.json"))
    )

    configuration["wallpapers"] = wallpapers
    # The bundle's font, if this machine has it; setup.toml's fallback at the bundle's size
    # if not. See helper/fonts.py for why a missing font is a warning and not a failure.
    configuration["font"] = fonts.resolve(configuration.get("font"), SETUP)
    configuration["state"] = dict(SETUP["state"])
    configuration.update(theme_vocabulary(configuration))
    return configuration


#: What ``~/.config/config.json`` holds that this machine decided rather than the repository:
#: the runtime state qtile writes back to, the detected hardware, and the wallpaper paths the
#: installer resolved. A migration keeps these and re-derives everything else, which is the
#: whole difference between migrating and reinstalling -- a reinstall resets ``state``, so a
#: pinned theme quietly reverts to automatic switching.
MACHINE_OWNED = ("state", "monitors", "wallpapers")


def theme_vocabulary(bundle: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The symbol and string vocabulary, ASCII defaults with the bundle's overrides on top,
    and the bundle's per-device bluetooth icons.

    One definition, called from both paths below, because an install and a migration have to
    produce the same thing -- a machine where the two disagreed would look different before
    and after an update with nothing to say why.
    """
    return {
        "symbols": merge_overrides(symbols.SYMBOLS, bundle.get("symbols") or {}),
        "strings": merge_overrides(symbols.STRINGS, bundle.get("strings") or {}),
        "bluetooth_devices": dict(bundle.get("bluetooth_devices") or {}),
    }


def migrate_configuration(
    bundle_path: str, existing: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """Bring an existing ``~/.config/config.json`` up to what the repository now expects.

    An installed configuration is written once and then lived in. When the repository gains a
    field -- the symbol vocabulary is the newest -- every machine already installed keeps a
    file that predates it, and the consumers fall back rather than fail, so nothing announces
    that half the desktop is running on defaults. This re-derives what the repository owns,
    keeps what the machine owns, and reports both.

    Returns the configuration and a line per change, so an explicit command can say what it
    did instead of rewriting the file silently.
    """
    with open(os.path.join(bundle_path, "config.json"), encoding="utf-8") as handle:
        bundle = json.load(handle)

    migrated = {key: existing[key] for key in MACHINE_OWNED if key in existing}
    changes = []

    # Re-derived: the bundle names it, fonts it and colours it. Each is a copy taken at
    # install time, and each goes stale when the repository moves under it.
    migrated["name"] = bundle.get("name", existing.get("name"))
    # From the bundle, not from ``~/.config/palette.json``. That symlink points at whichever
    # bundle was installed last, so reading it makes ``--migrate --theme other`` produce a
    # configuration named for one theme wearing another's colours -- silently, because both are
    # valid palettes and nothing downstream can tell which it asked for.
    migrated["palette"] = read_palette(os.path.join(bundle_path, "palette.json"))
    migrated["font"] = fonts.resolve(bundle.get("font"), SETUP)
    migrated.update(theme_vocabulary(bundle))

    for field in ("name", "palette", "font", "symbols", "strings", "bluetooth_devices"):
        if existing.get(field) != migrated[field]:
            was = "added" if field not in existing else "refreshed"
            changes.append(f"{was} {field}")
    for field in sorted(set(existing) - set(migrated)):
        changes.append(f"dropped {field}, which the schema no longer has")
    for field in MACHINE_OWNED:
        if field in migrated:
            changes.append(f"kept {field}")

    return migrated, changes


def write_configuration(configuration: dict[str, Any]) -> None:
    """Write ``~/.config/config.json``, backing up whatever was there first."""
    path = os.path.expanduser(os.path.join("~", ".config", "config.json"))
    if os.path.exists(path):
        logger.info(f"Global configuration already exists at {path}.")
        timestamp = int(time.time())
        # A copy, and the new file renamed over the old: on a running desktop the widgets
        # read this file all the time, and one that found it moved away, or half written,
        # dropped whatever it was about to record.
        shutil.copy2(path, f"{path}.{timestamp}.bak")
        logger.info(f"Backed up existing global configuration to {path}.{timestamp}.bak.")
    replace_file(path, json.dumps(configuration, indent=4))
    logger.info(f"Installed global configuration to {path}.")


#: What qtile itself writes into ``~/.config/config.json`` while the desktop runs: the state
#: a widget records, and the monitors as they were last plugged.
RUNTIME_OWNED = ("state", "monitors")


def with_runtime_changes(configuration: dict[str, Any], path: str) -> dict[str, Any]:
    """``configuration`` with what qtile has written to ``path`` since it was read.

    A migration reads the file, asks fontconfig, relinks the palette, and only then writes
    it back -- seconds, on a desktop whose widgets are writing to the same file. Whatever
    they recorded in that time was overwritten with what had been read before it. So the two
    blocks qtile owns are taken from the file once more, immediately before it is replaced.
    """
    try:
        with open(path, encoding="utf-8") as handle:
            current = json.load(handle)
    except (OSError, ValueError):
        return configuration
    kept = {key: current[key] for key in RUNTIME_OWNED if key in current}
    return {**configuration, **kept}


def generate_application_configuration(configuration: dict[str, Any]) -> None:
    """Write the palette-derived half of every app's configuration.

    Installing symlinks the static files; this produces the ones computed from the palette,
    which are gitignored and therefore absent from a fresh clone. Without it rofi would start
    with no colour variables to import and kitty with no configuration at all, until the
    first theme switch happened to generate them.
    """
    failed = patch_configurations.patch_all(configuration)
    if failed:
        logger.warning(
            f"These applications were not configured: {', '.join(failed)}. "
            "Run `python helper/patch_configurations.py` once the cause is fixed."
        )


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Install these dot files and one of the bundled themes."
    )
    parser.add_argument(
        "--theme",
        type=str,
        default=None,
        help="Install this theme by name, overriding setup.toml's [desktop] theme.",
    )
    parser.add_argument(
        "--no-reload",
        action="store_true",
        help="with --migrate, write the files but leave the running programs alone",
    )
    parser.add_argument(
        "--system",
        action="store_true",
        help="also install the login screen and boot splash for the theme, and the rule that "
             "lets the timezone follow the location; needs root, asked for once, before "
             "anything changes",
    )
    parser.add_argument(
        "--migrate",
        action="store_true",
        help="Refresh an existing ~/.config/config.json against the current repository and "
             "re-run the patchers, keeping this machine's state. Symlinks nothing and "
             "prompts for nothing unless --system. Use after pulling an update; use a plain install for a "
             "new machine.",
    )
    parser.add_argument(
        "--credentials",
        action="store_true",
        help="only collect the credentials setup.toml lists into ~/.config/credentials.json, "
             "for a machine that declined them at install; nothing else is touched",
    )
    return parser.parse_args(argv)


def run_migration(
    assets_folder_path: str, theme: str | None, *, reload_applications: bool = True
) -> int:
    """Refresh this machine's configuration without reinstalling it.

    Deliberately explicit and deliberately narrow. It does not symlink, prompt, or detect
    hardware: those are install-time decisions, and a migration that quietly redid them would
    be a reinstall wearing a different name. The theme it migrates to is the one already
    installed unless ``--theme`` names another, because on a machine that has been running a
    while the installed theme and setup.toml's need not agree.
    """
    path = os.path.expanduser(os.path.join("~", ".config", "config.json"))
    if not os.path.exists(path):
        logger.info(f"No configuration at {path}; run the installer instead of migrating.")
        return 1
    with open(path, encoding="utf-8") as handle:
        existing = json.load(handle)

    try:
        theme_paths = discover_themes(assets_folder_path)
    except InconsistentBundle as error:
        logger.info(str(error))
        return 1
    selected = theme or existing.get("name")
    if selected not in theme_paths:
        logger.info(
            f"{selected!r} is not a bundle under {assets_folder_path}; "
            f"this repository ships {sorted(theme_paths)}."
        )
        return 1

    bundle_path = theme_paths[selected]
    # Relinked on every migration, not only on a switch: an install from before the palette
    # became JSON has a ``palette.pkl`` link and no ``palette.json``, and refreshing is how it
    # gets one.
    install_palette(bundle_path)
    if selected != existing.get("name"):
        # Switching bundles, not just refreshing one. The four wallpapers are symlinks into
        # `assets/<name>/`, and a configuration that named a new theme while they still pointed
        # at the old one is the same silent mismatch as reading the stale palette.
        logger.info(f"Switching from {existing.get('name')!r} to {selected!r}.")
        existing["wallpapers"] = install_wallpapers(bundle_path)

    configuration, changes = migrate_configuration(bundle_path, existing)
    logger.info(f"Migrating {path} against the {selected} bundle:")
    for change in changes:
        logger.info(f"  {change}")
    configuration = with_runtime_changes(configuration, path)
    write_configuration(configuration)
    generate_application_configuration(configuration)

    # Migrating is the one path here that runs against a desktop already up, so the programs
    # holding the old palette have to be told. Installing does not: on a fresh machine there is
    # nothing running to reload, and restarting qtile mid-install would be restarting nothing.
    # Without this a migration wrote every file and refreshed nothing you could see -- dunst
    # kept its colours, tmux its status line, qtile its bar.
    if reload_applications:
        patch_configurations.reload_applications(configuration)
    else:
        logger.info("Patched only; the running programs still hold the previous theme.")
    return 0


def install_system_surfaces() -> int:
    """Install the login screen, the boot splash and the timezone rule.

    Read back from ``~/.config/config.json`` rather than passed in, so it covers an install
    and a migration alike: both end with that file describing the theme now in place.
    """
    path = os.path.expanduser(os.path.join("~", ".config", "config.json"))
    with open(path, encoding="utf-8") as handle:
        configuration = json.load(handle)
    failed = patch_configurations.install_system(configuration, prompt=True)
    if failed:
        logger.warning(
            f"Not installed: {', '.join(failed)}. The desktop is switched; re-run with "
            "--system once the cause is fixed."
        )
        return 1
    logger.info(f"The login screen and boot splash are {configuration.get('name')!r}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    enable_git_hooks()

    # Root first, before anything changes: a refused password then leaves the machine as it
    # was, rather than switched in the session and not at the login screen.
    if arguments.system and authenticate() is None:
        logger.warning("--system needs root, which was not granted; nothing was changed.")
        return 1

    # This clone, wherever it was made, unless the variable redirects it: bootstrap.sh runs
    # from any path without complaint, so no path can be assumed.
    repository_folder_path = os.path.expanduser(
        os.environ.get("DOTFILES_REPOSITORY_PATH", _REPOSITORY_ROOT)
    )
    configuration_folder_path = os.path.join(repository_folder_path, "configuration")
    assets_folder_path = os.path.join(repository_folder_path, "assets")

    if arguments.credentials:
        wanted = SETUP["credentials"]["prompt"]
        if not wanted:
            logger.info("setup.toml lists no credentials to collect.")
            return 0
        install_credentials(wanted)
        return 0

    if arguments.migrate:
        result = run_migration(
            assets_folder_path, arguments.theme,
            reload_applications=not arguments.no_reload,
        )
        if result != 0 or not arguments.system:
            return result
        return install_system_surfaces()

    try:
        theme_paths = discover_themes(assets_folder_path)
    except InconsistentBundle as error:
        sys.exit(str(error))
    if not theme_paths:
        sys.exit(f"No theme bundles found under {assets_folder_path}.")
    selected_theme = select_theme(
        theme_paths, arguments.theme or SETUP["desktop"]["theme"] or None
    )
    print(f"Selected theme: {selected_theme}")
    bundle_path = theme_paths[selected_theme]

    install_static_configuration(configuration_folder_path)
    install_global_git_hooks()
    report_display_calibration()

    # Only what the file lacks: a re-run, or yths.backend-service's installer having asked
    # first, must not prompt again for a token that is already there.
    wanted = missing_credentials(SETUP["credentials"]["prompt"])
    if wanted and input(f"Collect credentials ({', '.join(wanted)})? (y/n): ").lower() == "y":
        install_credentials(wanted)

    install_palette(bundle_path)
    wallpapers = install_wallpapers(bundle_path)
    configuration = assemble_configuration(bundle_path, wallpapers)
    write_configuration(configuration)
    generate_application_configuration(configuration)
    return install_system_surfaces() if arguments.system else 0


if __name__ == "__main__":
    sys.exit(main())
