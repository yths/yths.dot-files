"""Patch btop: the system monitor's colour theme, and the settings that select it.

Writes two files under ``~/.config/btop/``, which ``install.py`` links to ``configuration/btop/``:
``themes/palette.theme``, every colour btop draws, and ``btop.conf``, which names that theme.
The theme file keeps one name whatever the palette, so ``btop.conf`` is the same on every
switch and a running btop only has to re-read it -- ``patch_configurations.reload_btop``
sends the ``SIGUSR2`` that makes it.
"""

import json
import os
from typing import Any

from utils import logger

#: The name btop knows the generated theme by: ``themes/<name>.theme``, and the value of
#: ``color_theme``. Fixed rather than the bundle's name, so switching bundles rewrites one
#: file instead of leaving the previous bundle's theme behind in the menu.
THEME_NAME = "palette"

#: Settings that are not derived from the palette, in btop.conf's own syntax: strings quoted,
#: booleans capitalised. A preference set from btop's options menu does not survive -- see
#: ``save_config_on_exit`` -- so one worth keeping goes here.
BASE_SETTINGS: dict[str, str] = {
    "color_theme": f'"{THEME_NAME}"',
    # Paint the palette's background rather than leave the terminal's showing through, so
    # btop matches the palette in a terminal that is not themed from it.
    "theme_background": "True",
    "truecolor": "True",
    # Load-bearing, not a preference. btop otherwise rewrites btop.conf on exit with every
    # setting it has, and ~/.config/btop is a symlink into this repository.
    "save_config_on_exit": "False",
}


def btop_theme(configuration: dict[str, Any]) -> dict[str, str]:
    """Return every ``theme[...]`` key the theme file holds, in the order it is written.

    An empty value is btop's own "no midpoint": the gradient runs straight from its start to
    its end colour.
    """
    palette = configuration["palette"][configuration["state"]["theme"]]
    return {
        "main_bg": palette["background"],
        "main_fg": palette["foreground"],
        "title": palette["foreground_variant"],
        "hi_fg": palette["notification"],
        # The selected process has focus: a filled highlight block with background text.
        "selected_bg": palette["highlight"],
        "selected_fg": palette["background"],
        "inactive_fg": palette["neutral"],
        "graph_text": palette["foreground_muted"],
        "meter_bg": palette["surface"],
        "proc_misc": palette["blue_variant"],
        "cpu_box": palette["neutral"],
        "mem_box": palette["neutral"],
        "net_box": palette["neutral"],
        "proc_box": palette["neutral"],
        "div_line": palette["neutral"],
        # Levels, so hues rather than the outcome tokens: a busy CPU has not failed.
        "temp_start": palette["blue_variant"],
        "temp_mid": palette["magenta_variant"],
        "temp_end": palette["red_variant"],
        "cpu_start": palette["green_variant"],
        "cpu_mid": palette["yellow_variant"],
        "cpu_end": palette["red_variant"],
        "process_start": palette["green_variant"],
        "process_mid": palette["yellow_variant"],
        "process_end": palette["red_variant"],
        "free_start": palette["green_variant"],
        "free_mid": "",
        "free_end": palette["green"],
        "cached_start": palette["blue_variant"],
        "cached_mid": "",
        "cached_end": palette["blue"],
        "available_start": palette["cyan_variant"],
        "available_mid": "",
        "available_end": palette["cyan"],
        "used_start": palette["red_variant"],
        "used_mid": "",
        "used_end": palette["red"],
        "download_start": palette["blue_variant"],
        "download_mid": "",
        "download_end": palette["blue"],
        "upload_start": palette["magenta_variant"],
        "upload_mid": "",
        "upload_end": palette["magenta"],
        "proc_pause_bg": palette["notification"],
        "proc_follow_bg": palette["highlight"],
        "proc_banner_bg": palette["surface"],
        "proc_banner_fg": palette["foreground_variant"],
        "followed_bg": palette["highlight"],
        "followed_fg": palette["background"],
    }


def patch_btop(configuration: dict[str, Any]) -> None:
    directory = os.path.expanduser("~/.config/btop")
    # The themes directory is generated, so a fresh clone has none to write into.
    os.makedirs(os.path.join(directory, "themes"), exist_ok=True)
    with open(os.path.join(directory, "themes", f"{THEME_NAME}.theme"), "w") as output_handle:
        for key, value in btop_theme(configuration).items():
            output_handle.write(f'theme[{key}]="{value}"\n')
    with open(os.path.join(directory, "btop.conf"), "w") as output_handle:
        for key, value in BASE_SETTINGS.items():
            output_handle.write(f"{key} = {value}\n")

    logger.info("Patched btop configuration ...")


if __name__ == "__main__":
    with open(os.path.expanduser("~/.config/config.json")) as input_handle:
        patch_btop(json.load(input_handle))
