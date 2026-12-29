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
from typing import Any

import apply_icc
import screeninfo
import shared.state

MILLIMETRES_PER_INCH = 25.4

#: The sizes of monitors that report a wrong one; see configuration/hardware/README.md.
SIZES_FILE = os.path.join(apply_icc.REPOSITORY_ROOT, "configuration", "hardware", "sizes.json")


def measured_sizes() -> dict[str, tuple[float, float]]:
    """Width and height in millimetres of the connected monitors ``SIZES_FILE`` names, by output.

    A monitor is found by its own name, as its colour profile is. Empty where the file or the
    names cannot be read: the size a monitor reports is close enough to go on with.
    """
    try:
        with open(SIZES_FILE, encoding="utf-8") as handle:
            sizes = json.load(handle)
    except (OSError, ValueError):
        return {}
    return {
        output: (sizes[identity][0], sizes[identity][1])
        for output, identity in apply_icc.detect_identities().items()
        if identity in sizes
    }


def _monitor(monitor: screeninfo.Monitor, size: tuple[float, float] | None = None) -> dict[str, Any]:
    """One monitor's geometry, in the shape config.json records.

    ``size`` is its measured size, where the one it reports is wrong. For a monitor that
    reports one at all; ``detect`` passes no other.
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
        "scaling_factor": diagonal_dpi / 100,
        "is_primary": bool(getattr(monitor, "is_primary", False)),
    }


def detect() -> dict[str, dict[str, Any]]:
    """Every connected monitor, keyed by output name. Empty if none can be queried."""
    try:
        monitors = screeninfo.get_monitors()
    except (screeninfo.ScreenInfoError, OSError):
        return {}
    sizes = measured_sizes()
    return {
        monitor.name: _monitor(monitor, sizes.get(monitor.name))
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
