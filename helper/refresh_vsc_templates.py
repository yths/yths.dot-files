"""Refresh the stock themes the VSCode patcher recolours, from the installed VSCode.

``configuration/vscode/template-<mode>-color-theme.json`` holds the colours ``patch_vsc``
maps onto the palette. They have to be the colours of the theme ``patch_vsc`` pins underneath
-- ``BASE_THEME_FILES``, the Modern pair -- or the editor is drawn from two themes at once:
a status bar in one's blue beside borders in the other's grey.

VSCode writes a theme out itself, with *Developer: Generate Color Theme From Current
Settings*: every colour the theme sets, and, commented out, the default of every colour it
leaves alone. Run by hand, that exports whatever is on screen, this repository's own
recolouring included. So this starts a VSCode of its own, with an empty profile on a virtual
display, has it switch to each base theme and run the command, and reads the two results.

A template keeps the keys it has, each with the value VSCode gives it now: the theme's if the
theme sets it, VSCode's default if it does not, its old value if VSCode has no colour for it
at all. The colours the theme sets and the template lacked are added. The syntax rules are
left alone: they are not the base theme's and are not meant to be.

Run it after a VSCode update that changes the look of the Modern themes::

    python helper/refresh_vsc_templates.py
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import patch_vsc
from utils import logger, template_path

#: A colour the theme leaves to VSCode, as the export writes it: commented out, with the
#: default VSCode fills in.
DEFAULT_LINE = re.compile(r'^\s*//"([^"]+)":\s*"([^"]*)"', re.MULTILINE)

EXTENSION_MANIFEST = {
    "name": "export-base-themes",
    "version": "0.0.1",
    "publisher": "dot-files",
    # Any VSCode that has the Modern themes; a bare "*" is refused as not specific enough.
    "engines": {"vscode": "^1.80.0"},
    "main": "./extension.js",
    "activationEvents": ["onStartupFinished"],
}

#: The extension the staged VSCode runs: for each theme, switch to it, have VSCode generate
#: the theme file, and save what it opened. The pauses are for the theme to be applied and
#: for the generated document to become the active editor; neither announces itself.
EXTENSION_SOURCE = """\
const vscode = require("vscode");
const fs = require("fs");
const path = require("path");

const pause = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));

exports.activate = async () => {
    const out = process.env.EXPORT_TO;
    try {
        for (const [mode, theme] of JSON.parse(process.env.EXPORT_THEMES)) {
            await vscode.workspace
                .getConfiguration()
                .update("workbench.colorTheme", theme, vscode.ConfigurationTarget.Global);
            await pause(4000);
            await vscode.commands.executeCommand("workbench.action.generateColorTheme");
            await pause(1500);
            const text = vscode.window.activeTextEditor.document.getText();
            fs.writeFileSync(path.join(out, `${mode}.jsonc`), text);
            await vscode.commands.executeCommand("workbench.action.revertAndCloseActiveEditor");
        }
    } catch (error) {
        fs.writeFileSync(path.join(out, "error.txt"), String(error.stack || error));
    }
    await vscode.commands.executeCommand("workbench.action.quit");
};
"""

#: How long the staged VSCode gets, in seconds. It takes about twenty.
TIMEOUT = 180


def parse_export(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """A generated theme as ``(set by the theme, VSCode's defaults for the rest)``."""
    explicit = patch_vsc.parse_jsonc(text).get("colors", {})
    return explicit, dict(DEFAULT_LINE.findall(text))


def refreshed(template: dict, explicit: dict[str, str], defaults: dict[str, str]) -> dict:
    """``template`` with every colour VSCode has a value for brought to that value.

    Keys stay in the order they are in, and the theme's own that the template lacked follow
    them, so what changes in the file is what changed in VSCode.
    """
    colors = {
        key: explicit.get(key, defaults.get(key, value))
        for key, value in template.get("colors", {}).items()
    }
    colors.update({key: explicit[key] for key in sorted(explicit) if key not in colors})
    return {**template, "colors": colors}


def export(themes: dict[str, str], timeout: int = TIMEOUT) -> dict[str, str]:
    """Each theme as VSCode generates it, keyed like ``themes``: mode to the theme's id.

    The staged VSCode gets a home directory of its own as well as a profile: it keeps some
    state outside the profile, and nothing here may reach the user's.
    """
    for program in ("code", "xvfb-run"):
        if shutil.which(program) is None:
            raise RuntimeError(f"{program} is not installed")
    # VSCode's helper processes can still be writing their caches when the window has
    # closed, so what the cleanup cannot remove at once is left to the system's own.
    with tempfile.TemporaryDirectory(prefix="vsc-templates-", ignore_cleanup_errors=True) as stage:
        extension = os.path.join(stage, "extension")
        out = os.path.join(stage, "out")
        for directory in (extension, out):
            os.makedirs(directory)
        with open(os.path.join(extension, "package.json"), "w") as handle:
            json.dump(EXTENSION_MANIFEST, handle)
        with open(os.path.join(extension, "extension.js"), "w") as handle:
            handle.write(EXTENSION_SOURCE)
        # Something to open, so that --wait has a window whose closing it can wait for.
        opened = os.path.join(stage, "opened.txt")
        with open(opened, "w"):
            pass
        environment = {
            **os.environ,
            "HOME": stage,
            "XDG_CONFIG_HOME": os.path.join(stage, ".config"),
            "EXPORT_TO": out,
            "EXPORT_THEMES": json.dumps(list(themes.items())),
        }
        subprocess.run(
            [
                "xvfb-run", "-a", "code", "--no-sandbox", "--disable-gpu",
                f"--user-data-dir={os.path.join(stage, 'profile')}",
                f"--extensions-dir={os.path.join(stage, 'extensions')}",
                f"--extensionDevelopmentPath={extension}",
                "--disable-workspace-trust", "--skip-welcome", "--skip-release-notes",
                "--disable-updates", "--wait", opened,
            ],
            env=environment, timeout=timeout, check=False,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        failure = os.path.join(out, "error.txt")
        if os.path.exists(failure):
            with open(failure) as handle:
                raise RuntimeError(f"VSCode could not generate a theme: {handle.read()}")
        exported = {}
        for mode in themes:
            path = os.path.join(out, f"{mode}.jsonc")
            if not os.path.exists(path):
                raise RuntimeError(f"VSCode wrote no theme for {mode}")
            with open(path) as handle:
                exported[mode] = handle.read()
        return exported


def refresh(directory: str) -> int:
    """Rewrite both templates in ``directory``. Returns how many colours changed."""
    bases = {mode: patch_vsc.base_theme(mode) for mode in patch_vsc.MODES}
    missing = [mode for mode, base in bases.items() if base is None]
    if missing:
        raise RuntimeError(f"no VSCode installation holds the base theme for {missing}")
    exported = export({mode: base[0] for mode, base in bases.items() if base is not None})
    changed = 0
    for mode in patch_vsc.MODES:
        path = os.path.join(directory, f"template-{mode}-color-theme.json")
        with open(path) as handle:
            template = json.load(handle)
        result = refreshed(template, *parse_export(exported[mode]))
        before, after = template.get("colors", {}), result["colors"]
        changed += sum(before.get(key) != value for key, value in after.items())
        with open(path, "w") as handle:
            json.dump(result, handle, indent=2)
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--directory",
        default=os.path.dirname(template_path("vscode", "settings.json.template")),
        help="Where the two templates are (default: configuration/vscode).",
    )
    arguments = parser.parse_args(argv)
    try:
        changed = refresh(arguments.directory)
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        logger.error(f"The templates were left as they are: {error}")
        return 1
    if changed:
        logger.info(f"{changed} colours changed. A theme switch, or the patcher, applies them.")
    else:
        logger.info("The templates already hold what VSCode generates.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
