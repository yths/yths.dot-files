"""Patch and install the web-greeter themes LightDM renders at the login screen.

Two stages, for the same reason plymouth has two: the themes are authored here but read from
``/usr/share/web-greeter/themes/``, which is root-owned.

**Patch** generates each theme's ``theme.css`` from the active palette and copies the shared
assets in, so a deployed theme is self-contained. It runs on every theme switch, needs no
privileges, and writes only inside this repository.

**Install** copies a theme into the system directory and, with ``--activate``, points
LightDM at it. Both need root::

    python helper/patch_web_greeter.py --install --activate

Activation is a separate flag because it changes what you see at the next login, and the
theme already deployed may not be one of these.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any

import symbols
from utils import (
    installed_theme_name,
    logger,
    mark_installed,
    remove_previous_installs,
    root_prefix,
)

#: Where web-greeter looks for themes. Root-owned, which is why installing is its own stage.
SYSTEM_THEME_ROOT = "/usr/share/web-greeter/themes"

#: LightDM's greeter configuration, which names the theme it renders.
GREETER_CONFIG = "/etc/lightdm/web-greeter.yml"

#: Where LightDM is told to run nody-greeter at all. A drop-in rather than an edit to
#: /etc/lightdm/lightdm.conf: that file is the package's, and LightDM reads this directory
#: before it, so a `greeter-session` set there by hand still wins. Arch ships it commented out.
LIGHTDM_DROPIN = "/etc/lightdm/lightdm.conf.d/50-nody-greeter.conf"
LIGHTDM_DROPIN_CONTENT = "[Seat:*]\ngreeter-session=nody-greeter\n"

#: The login screen is always rendered dark, whatever the desktop's current theme -- the same
#: rule as plymouth's boot splash, for the same reasons. The installed copy lives under a
#: root-owned directory, so following the twice-daily light/dark switch would mean a password
#: prompt twice a day; without one, the screen would show whichever variant happened to be
#: active at the last ``--install``. And it is drawn before anyone logs in, so ``state.theme``
#: describes a session that does not exist yet.
PALETTE_VARIANT = "dark"

#: The theme installed when none is named. The repository ships one.
DEFAULT_THEME = "standard"

#: This file's repository, resolved through any symlink used to invoke it.
_REPOSITORY_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))

#: Theme sources, one directory per theme; a leading underscore marks shared assets.
THEME_SOURCE_ROOT = os.path.join(_REPOSITORY_ROOT, "configuration", "web-greeter", "themes")


def theme_variables(
    configuration: dict[str, Any], theme_json: dict[str, Any], wallpaper_name: str
) -> dict[str, str]:
    """The custom properties one theme's ``:root`` block holds.

    Separated from the writing so it can be exercised without a repository to write into:
    ``patch_web_greeter`` generates *into* ``configuration/web-greeter/themes/``, so a test
    that called it would leave the installed login screen showing the test's palette.

    Each theme names its own roles in ``theme.json#role_map`` and maps them onto palette
    tokens, which is what lets a second theme use the same palette differently without this
    file knowing anything about it. The palette is always :data:`PALETTE_VARIANT`, never
    ``state.theme``.
    """
    palette = configuration["palette"][PALETTE_VARIANT]
    variables = {f"--{role}": palette[key] for role, key in theme_json["role_map"].items()}
    font = {**configuration["font"], **theme_json.get("font_overrides", {})}
    variables["--font-family"] = f'"{font["family"]}"'
    variables["--font-size"] = f'{font["size"]}px'
    variables["--wallpaper-url"] = f'url("{wallpaper_name}")'
    return variables


def render_theme_css(variables: dict[str, str]) -> str:
    """The whole of a theme's generated stylesheet."""
    body = "".join(f"    {name}: {value};\n" for name, value in variables.items())
    return f":root {{\n{body}}}\n"


def theme_vocabulary(configuration: dict[str, Any]) -> dict[str, dict[str, str]]:
    """The desktop's symbols and strings, under the names a greeter theme uses.

    The vocabulary namespaces the login screen's entries ``greeter.*`` so they cannot collide
    with the bar's; the greeter knows them without that prefix, because its own ``theme.json``
    has always spelled them that way. Written beside the theme as ``vocabulary.json`` and
    merged *under* ``theme.json`` by ``_shared/logic.js`` -- so a login theme keeps the last
    word, and stops having to restate every icon the rest of the desktop already names.
    """
    glyphs, strings = symbols.resolve(configuration)
    prefix = "greeter."
    return {
        "symbols": {
            key.removeprefix(prefix): value
            for key, value in glyphs.items()
            if key.startswith(prefix)
        },
        "strings": {
            key.removeprefix(prefix): value
            for key, value in strings.items()
            if key.startswith(prefix)
        },
    }


def patch_web_greeter(configuration: dict[str, Any]) -> None:
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    themes_dir = os.path.join(repo, "configuration", "web-greeter", "themes")
    shared_src = os.path.join(themes_dir, "_shared")

    for theme_name in sorted(os.listdir(themes_dir)):
        if theme_name.startswith("_"):
            continue
        theme_dir = os.path.join(themes_dir, theme_name)
        theme_json_path = os.path.join(theme_dir, "theme.json")
        if not os.path.isfile(theme_json_path):
            continue
        with open(theme_json_path) as fh:
            tj = json.load(fh)

        wp_path = os.path.expanduser(configuration["wallpapers"][tj["wallpaper_key"]])
        ext = os.path.splitext(wp_path)[1] or ".png"
        link = os.path.join(theme_dir, f"wallpaper{ext}")
        if os.path.lexists(link):
            os.unlink(link)
        os.symlink(wp_path, link)

        variables = theme_variables(configuration, tj, os.path.basename(link))
        with open(os.path.join(theme_dir, "theme.css"), "w") as fh:
            fh.write(render_theme_css(variables))

        with open(os.path.join(theme_dir, "vocabulary.json"), "w") as fh:
            json.dump(theme_vocabulary(configuration), fh, indent=4)

        shared_dst = os.path.join(theme_dir, "_shared")
        if os.path.lexists(shared_dst):
            if os.path.islink(shared_dst) or os.path.isfile(shared_dst):
                os.unlink(shared_dst)
            else:
                shutil.rmtree(shared_dst)
        shutil.copytree(shared_src, shared_dst)

    logger.info("Patched web-greeter configuration ...")


def available_themes() -> list[str]:
    """Every theme this repository ships, in name order."""
    return sorted(
        entry
        for entry in os.listdir(THEME_SOURCE_ROOT)
        if not entry.startswith("_")
        and os.path.isfile(os.path.join(THEME_SOURCE_ROOT, entry, "theme.json"))
    )


def activate(name: str, prefix: list[str]) -> bool:
    """Point LightDM at ``name``, leaving the rest of its configuration alone.

    The file is edited rather than rewritten: it is LightDM's, not ours, and carries settings
    -- the screensaver timeout, secure mode, the image paths -- that nothing here should have
    an opinion about. Only the value on the ``theme:`` line changes.
    """
    try:
        with open(GREETER_CONFIG) as handle:
            original = handle.read()
    except OSError as error:
        logger.warning(f"Cannot read {GREETER_CONFIG}: {error}")
        return False

    edited, replacements = re.subn(
        r"(?m)^(\s*theme:\s*).*$", lambda match: f"{match.group(1)}{name}", original, count=1
    )
    if replacements == 0:
        logger.warning(f"No `theme:` line in {GREETER_CONFIG}; left it alone.")
        return False
    if edited == original:
        logger.info(f"LightDM already renders {name}.")
        return True

    descriptor, staged = tempfile.mkstemp(suffix=".yml")
    with os.fdopen(descriptor, "w") as handle:
        handle.write(edited)
    try:
        result = subprocess.run(
            [*prefix, "cp", staged, GREETER_CONFIG], capture_output=True, text=True, check=False
        )
    finally:
        os.unlink(staged)
    if result.returncode != 0:
        logger.warning(f"Could not update {GREETER_CONFIG}: {result.stderr.strip()}")
        return False
    logger.info(f"LightDM will render {name} at the next login.")
    return True


def configure_lightdm(prefix: list[str]) -> bool:
    """Name nody-greeter as LightDM's greeter and enable the service -- without starting it.

    Enabled and not started, deliberately. This runs from the console at the end of an
    install; a display manager started here takes that console over, and the session it
    offers is one qtile has never run in. It starts at the reboot, with everything in place.
    Writing the drop-in is skipped when it already says this, so a theme switch is quiet.
    """
    try:
        with open(LIGHTDM_DROPIN, encoding="utf-8") as handle:
            current = handle.read()
    except OSError:
        current = None
    if current != LIGHTDM_DROPIN_CONTENT:
        descriptor, staged = tempfile.mkstemp(suffix=".conf")
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(LIGHTDM_DROPIN_CONTENT)
        try:
            result = subprocess.run(
                [*prefix, "install", "-Dm644", staged, LIGHTDM_DROPIN],
                capture_output=True, text=True, check=False,
            )
        finally:
            os.unlink(staged)
        if result.returncode != 0:
            logger.warning(f"Could not write {LIGHTDM_DROPIN}: {result.stderr.strip()}")
            return False
        logger.info(f"LightDM runs nody-greeter ({LIGHTDM_DROPIN}).")

    if shutil.which("systemctl") is None:
        logger.info("No systemctl; enable the display manager by hand.")
        return True
    result = subprocess.run(
        [*prefix, "systemctl", "enable", "lightdm.service"],
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        logger.warning(f"Could not enable lightdm.service: {result.stderr.strip()}")
        return False
    logger.info("lightdm.service is enabled; it starts at the next boot.")
    return True


def install_theme(
    name: str, installed_as: str, *, prompt: bool = False, make_active: bool = False
) -> bool:
    """Install the patched source theme ``name`` as ``installed_as``. Returns whether it landed.

    ``installed_as`` is the active theme's name (``utils.installed_theme_name``), so the login
    screen is named for the theme it shows. With ``make_active`` LightDM is pointed at it, and
    the login screens this repository installed before it are then removed; directories
    without ``utils.INSTALL_MARKER`` -- the greeter package's own themes -- are never touched.
    """
    source = os.path.join(THEME_SOURCE_ROOT, name)
    if not os.path.isdir(source):
        logger.warning(f"No theme named {name!r}; this repository ships {available_themes()}.")
        return False

    destination = os.path.join(SYSTEM_THEME_ROOT, installed_as)
    prefix = root_prefix(prompt=prompt)
    if prefix is None:
        logger.info(
            f"Patched {name}, but writing {destination} needs root. Run "
            "`python install.py --migrate --system` to be asked for it."
        )
        return False

    # -L dereferences the wallpaper symlink the patch stage leaves behind: the greeter runs
    # before login and cannot read an image out of a home directory.
    result = subprocess.run(
        [*prefix, "cp", "-RLT", source, destination], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        logger.warning(f"Installing {name} failed: {result.stderr.strip()}")
        return False
    mark_installed(destination, prefix)
    logger.info(f"Installed the {name} theme to {destination}.")

    if make_active:
        if not activate(installed_as, prefix):
            return False
        for previous in remove_previous_installs(SYSTEM_THEME_ROOT, installed_as, prefix):
            logger.info(f"Removed the previous login screen {previous}.")
        return True
    logger.info(f"Pass --activate to have LightDM render it; {GREETER_CONFIG} is unchanged.")
    return True


def install_system(configuration: dict[str, Any], *, prompt: bool = False) -> bool:
    """Patch the login screen for ``configuration``, install it and point LightDM at it.

    The system patchers' common entry point; ``patch_plymouth.install_system`` is another,
    and ``helper/patch_configurations.SYSTEM_PATCHERS`` lists them all. Installs the default
    source theme under the active theme's name, then makes sure LightDM runs nody-greeter and
    is enabled. ``prompt`` decides whether root may be asked for. Returns whether the login
    screen will show it at the next boot.
    """
    patch_web_greeter(configuration)
    if not install_theme(
        DEFAULT_THEME, installed_theme_name(configuration), prompt=prompt, make_active=True
    ):
        return False
    # install_theme found a prefix, or it would have returned False; the same one serves here
    # without a second prompt, since sudo's timestamp is live.
    return configure_lightdm(root_prefix(prompt=prompt) or [])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--configuration", default="~/.config/config.json", dest="configuration_file_path",
        help="path to the active configuration (default: ~/.config/config.json)",
    )
    parser.add_argument(
        "--theme", default=DEFAULT_THEME,
        help=f"which theme to install (default: {DEFAULT_THEME})",
    )
    parser.add_argument(
        "--install", action="store_true",
        help=f"copy the patched theme into {SYSTEM_THEME_ROOT}, prompting for root if needed",
    )
    parser.add_argument(
        "--activate", action="store_true",
        help="with --install, also point LightDM at it",
    )
    arguments = parser.parse_args()

    with open(os.path.expanduser(arguments.configuration_file_path)) as handle:
        configuration = json.load(handle)
    patch_web_greeter(configuration)

    if not arguments.install:
        logger.info("Patched only; pass --install to copy into place.")
        return 0
    return 0 if install_theme(
        arguments.theme, installed_theme_name(configuration),
        prompt=True, make_active=arguments.activate,
    ) else 1


if __name__ == "__main__":
    sys.exit(main())
