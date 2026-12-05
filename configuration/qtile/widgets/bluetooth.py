"""Qtile widget: connected bluetooth devices and their battery levels.

Reads the latest entry from the ``bluetooth`` Redis stream and renders one icon per
connected device, followed by its battery level where the device reports one. A device the
theme maps by MAC (``bluetooth_devices`` in ``config.json``) gets that icon; any other gets
``bluetooth.device``. A battery on its last two rungs is drawn in ``highlight_color``: it
wants charging soon, and nothing is broken yet. The devices sit on a block in
``surface_color``, which is there only while something is connected. ``BackgroundPoll`` based.

A meter is a block that fills its cell and an icon starts at the edge of its own, so one
device run straight into the next has its meter touching the next icon. Two cells of space
separate them: four times what separates an icon from its own meter, so that icon and
meter read as one device and the row as so many devices.
"""

from typing import Any

import libqtile.widget.base
import redis
import shared.block
import shared.glyph_gap
import shared.stream
import symbols as vocabulary

#: The clear distance between one device and the next, in cells.
DEVICE_GAP = 2.0


class WidgetBluetooth(shared.block.Block, libqtile.widget.base.BackgroundPoll):

    def __init__(
        self,
        r: redis.Redis | None,
        devices: dict[str, str] | None = None,
        highlight_color: str = "#ff0000",
        surface_color: str | None = None,
        symbols: dict[str, Any] | None = None,
        **config: Any,
    ) -> None:
        libqtile.widget.base.BackgroundPoll.__init__(self, "", **config)
        self.r = r

        self.highlight_color = highlight_color
        #: The block behind the devices; see ``shared/block.py``. ``None`` draws none.
        self.surface_color = surface_color
        #: The active vocabulary, passed down from config.py the same way the colours are.
        #: Defaults to ASCII so a widget built without one still draws something.
        self.symbols = symbols or vocabulary.SYMBOLS
        #: Upper-case MAC -> icon, as ``symbols.bluetooth_devices`` resolves it.
        self.devices = {address.upper(): icon for address, icon in (devices or {}).items()}

    def _scale(
        self, value: float, in_min: float, in_max: float, out_min: float, out_max: float
    ) -> float:
        # Real division: with // the result was already an integer, so the round() below
        # never did anything and the buckets came out skewed — the full block only ever
        # appeared at exactly 100 and everything from 86 up collapsed into one level.
        return (value - in_min) * (out_max - out_min) / (in_max - in_min) + out_min

    def _level_index(self, capacity: float) -> int:
        capacity = min(max(capacity, 0), 100)
        return round(self._scale(capacity, 0, 100, 0, len(self.symbols["meter.ramp"]) - 1))

    def _level(self, capacity: Any) -> str | None:
        """The meter for ``capacity`` as markup, or ``None`` for a device that reports none."""
        if capacity == "Unknown":
            return None
        try:
            index = self._level_index(float(capacity))
        except (TypeError, ValueError):
            return None
        level = self.symbols["meter.ramp"][index]
        if index < 2:
            return f"<span color='{self.highlight_color}'>{level}</span>"
        return level

    def poll(self) -> str:
        measurement = shared.stream.read_measurement(self.r, "bluetooth")
        if measurement is None:
            return ""

        # The backend publishes connected devices only, so every entry is drawn, in the
        # order it reports them.
        output = ""
        separator = ""
        for device, device_state in measurement.items():
            if not isinstance(device_state, dict):
                continue
            icon = self.devices.get(str(device).upper(), self.symbols["bluetooth.device"])
            level = self._level(device_state.get("capacity"))
            output += separator + icon
            # Not plain spaces after an icon: icons overhang their cell by different
            # amounts, so the same space left a different distance after each one.
            if level is None:
                separator = shared.glyph_gap.after(icon, self.font, self.fontsize, DEVICE_GAP)
            else:
                output += shared.glyph_gap.after(icon, self.font, self.fontsize) + level
                separator = shared.glyph_gap.blank(DEVICE_GAP)
        return output
