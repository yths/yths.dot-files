"""Patch rofi: the launcher's theme colours, font and mode prompts.

Writes ``~/.config/rofi/theme_config.rasi``, which the checked-in rofi theme ``@import``s,
and ``~/.config/rofi/config.rasi``. Geometry is not written here: the qtile key bindings
pass each launch the focused screen's exact width and offset
(``configuration/qtile/shared/launcher.py``). One width written here would be right for
none of the monitors when they differ.
"""

import json
import os
import re
from typing import Any

import symbols
from utils import logger, template_path

#: rofi's font size is in points against the configured size, which is in pixels: the same
#: ratio kitty uses for the same reason. This is the size a launch from anywhere else gets;
#: the qtile key bindings pass each launch the focused screen's own, in pixels.
FONT_SIZE_RATIO = 0.714


def patch_rofi_configuration(configuration: dict[str, Any]) -> None:
    """Write ``config.rasi``, whose two mode prompts are the theme's.

    Line-based rather than parsed: ``.rasi`` has no stdlib parser, and the rest of the file
    is hand-written settings this has no opinion about -- the same reason ``patch_tmux``
    rewrites its four lines and copies the others through.
    """
    glyphs, _ = symbols.resolve(configuration)
    prompts = {
        "display-run": f"{glyphs['rofi.run']} ",
        "display-window": f" {glyphs['rofi.window']} ",
        "display-power": f" {glyphs['rofi.power']} ",
    }
    with open(template_path("rofi", "config.rasi.template")) as input_handle:
        lines = input_handle.readlines()

    with open(os.path.expanduser("~/.config/rofi/config.rasi"), "w") as output_handle:
        for line in lines:
            patched = line
            for option, value in prompts.items():
                patched = re.sub(rf'({option}:\s*)"[^"]*"', rf'\g<1>"{value}"', patched)
            output_handle.write(patched)


def patch_rofi(configuration: dict[str, Any]) -> None:
    theme = configuration["state"]["theme"]

    # config.rasi is generated rather than tracked, and it is what carries `@theme "theme"`:
    # without it rofi loads no theme at all.
    patch_rofi_configuration(configuration)

    patched_configuration = {
        "FONT": f'"{configuration["font"]["family"]} {configuration["font"]["size"] * FONT_SIZE_RATIO:g}"',
        "COLOR0": f"{configuration['palette'][theme]['background']}",
        "COLOR1": f"{configuration['palette'][theme]['neutral']}",
        "COLOR2": f"{configuration['palette'][theme]['failure']}",
        "COLOR3": f"{configuration['palette'][theme]['foreground']}",
        "COLOR4": f"{configuration['palette'][theme]['highlight']}",
        # The matched part of an entry. Style and colour travel as one value because rofi
        # will not parse a style followed by a reference (`bold @COLOR3`) in the theme.
        "MATCH": f"bold {configuration['palette'][theme]['foreground']}",
    }
    with open(
        os.path.expanduser("~/.config/rofi/theme_config.rasi"), "w"
    ) as output_handle:
        output_handle.write("* {\n")
        for key, value in patched_configuration.items():
            output_handle.write(f"    {key}: {value};\n")
        output_handle.write("}\n")
    logger.info("Patched rofi configuration ...")


if __name__ == "__main__":
    with open(os.path.expanduser("~/.config/config.json")) as input_handle:
        patch_rofi(json.load(input_handle))
