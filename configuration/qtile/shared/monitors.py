"""Detect connected monitors, and keep ``~/.config/config.json`` in step with them.

Every size in this desktop is derived from monitor geometry -- the bar's font, the layout
margins, rofi's width, the X server's DPI -- and ``install.py`` reads that geometry once.
Without this, plugging a display in changes nothing until qtile is restarted by hand.

Lives here rather than in ``helper/`` because qtile has to reach it on a hotplug and
``configuration/qtile`` is already on its path. ``helper/screen_configuration.py`` imports it
from the other side, the way ``helper/preview_audio.py`` reaches ``shared.spectrum``.
"""

import json
import os
from collections.abc import Sequence
from typing import Any

import apply_icc
import screeninfo
import shared.state

MILLIMETRES_PER_INCH = 25.4

#: The sizes of monitors that report a wrong one; see configuration/hardware/README.md.
SIZES_FILE = os.path.join(apply_icc.REPOSITORY_ROOT, "configuration", "hardware", "sizes.json")


#: How much larger than life somebody chose to have things on a monitor: ``{name: scale}``, by
#: the monitor's own name. This machine's and not the repository's, and a file of its own
#: because an install writes ``config.json`` anew.
SCALES_FILE = os.path.expanduser(os.path.join("~", ".config", "monitor-scales.json"))

#: The smallest and the largest scale the keys go to.
SCALES = (0.7, 2.0)


def _read(path: str) -> dict[str, Any]:
    """The object in the JSON file at ``path``, empty where there is none to read."""
    try:
        with open(path, encoding="utf-8") as handle:
            content = json.load(handle)
    except (OSError, ValueError):
        return {}
    return content if isinstance(content, dict) else {}


def rescale(output: str, step: float) -> bool:
    """Make everything on the monitor at ``output`` larger by ``step``, and record it.

    Returns whether that changed anything: not at either end of ``SCALES``, and not for a
    monitor whose name cannot be read, because there is nothing to remember it by.
    """
    identity = apply_icc.detect_identities().get(output)
    if identity is None:
        return False
    scales = _read(SCALES_FILE)
    before = scales.get(identity, 1.0)
    scales[identity] = round(min(max(before + step, SCALES[0]), SCALES[1]), 2)
    if scales[identity] == before:
        return False
    return shared.state.write_state(scales, SCALES_FILE) and refresh()


def _monitor(
    monitor: screeninfo.Monitor, size: Sequence[float] | None = None, scale: float = 1.0
) -> dict[str, Any]:
    """One monitor's geometry, in the shape config.json records.

    ``size`` is its measured size, where the one it reports is wrong, and ``scale`` how much
    larger than life things are to be on it. For a monitor that reports a size at all;
    ``detect`` passes no other.
    """
    width_mm, height_mm = size or (monitor.width_mm or 0, monitor.height_mm or 0)
    diagonal = (monitor.width**2 + monitor.height**2) ** 0.5
    diagonal_mm = (width_mm**2 + height_mm**2) ** 0.5
    diagonal_dpi = round(diagonal / diagonal_mm * MILLIMETRES_PER_INCH)
    return {
        "width": monitor.width,
        "width_mm": width_mm,
        "width_dpi": round(monitor.width / width_mm * MILLIMETRES_PER_INCH),
        "height": monitor.height,
        "height_mm": height_mm,
        "height_dpi": round(monitor.height / height_mm * MILLIMETRES_PER_INCH),
        "diagonal": diagonal,
        "diagonal_mm": diagonal_mm,
        "diagonal_dpi": diagonal_dpi,
        # Every scaled size in the bar and the layouts is this times a base measurement.
        "scaling_factor": round(diagonal_dpi / 100 * scale, 4),
        "scale": scale,
        "is_primary": bool(getattr(monitor, "is_primary", False)),
    }


def detect() -> dict[str, dict[str, Any]]:
    """Every connected monitor, keyed by output name. Empty if none can be queried."""
    try:
        monitors = screeninfo.get_monitors()
    except (screeninfo.ScreenInfoError, OSError):
        return {}
    # Without names, the size a monitor reports is close enough to go on with.
    identities = apply_icc.detect_identities()
    sizes, scales = _read(SIZES_FILE), _read(SCALES_FILE)
    return {
        monitor.name: _monitor(
            monitor,
            sizes.get(identities.get(monitor.name, "")),
            scales.get(identities.get(monitor.name, ""), 1.0),
        )
        for monitor in monitors
        if monitor.name and monitor.width_mm and monitor.height_mm
    }


def refresh(configuration_file_path: str | None = None) -> bool:
    """Record the currently connected monitors. Returns whether anything changed.

    ``False`` for an unchanged layout is what lets the caller skip the reload: a screen-change
    event fires for things that are not a plug or an unplug, and reloading qtile on each one
    would drop the bar for no reason.
    """
    path = configuration_file_path or shared.state.CONFIGURATION_FILE_PATH
    configuration = shared.state.read_state(path)
    if not configuration:
        return False

    detected = detect()
    # An empty result means the query failed, not that every display was unplugged; writing it
    # would leave the desktop with no geometry to scale from and nothing to recover it.
    if not detected or detected == configuration.get("monitors"):
        return False

    configuration["monitors"] = detected
    return shared.state.write_state(configuration, path)
