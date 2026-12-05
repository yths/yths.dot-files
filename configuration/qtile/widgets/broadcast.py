"""Qtile widget: OBS broadcast and recording state.

Reads the latest entry from the ``broadcast`` Redis stream (``streaming``, ``obs``
booleans) and renders a recording dot when OBS is running -- in ``highlight_color`` while it
is live, since being on air is the one thing here worth looking at now -- switching every
screen to the highlight wallpaper while broadcasting. ``InLoopPollText`` based, so ``poll()`` must never
raise.

Named ``broadcast`` rather than ``stream`` because every other widget's module name is its
Redis stream name, and this one could not be: ``stream`` already means the transport. The
old name made ``read_measurement(self.r, "stream")`` say two different things in one
line.
"""

import os
from typing import Any

import libqtile.widget.base
import redis
import shared.state
import shared.stream
import symbols as vocabulary


class WidgetBroadcast(libqtile.widget.base.InLoopPollText):
    def __init__(
        self,
        r: redis.Redis | None,
        highlight_color: str = "#ff0000",
        configuration_file_path: str | None = None,
        symbols: dict[str, Any] | None = None,
        **config: Any,
    ) -> None:
        libqtile.widget.base.InLoopPollText.__init__(self, **config)
        self.r = r

        self.highlight_color = highlight_color
        #: The active vocabulary, passed down from config.py the same way the colours are.
        #: Defaults to ASCII so a widget built without one still draws something.
        self.symbols: dict[str, Any] = symbols or vocabulary.SYMBOLS

        self.configuration_file_path = (
            configuration_file_path
            if configuration_file_path is not None
            else shared.state.CONFIGURATION_FILE_PATH
        )

        state = shared.state.read_state(self.configuration_file_path).get("state", {})
        self.condition = state.get("condition", "normal")

    def _apply_condition(self, condition: str) -> None:
        """Persist the wallpaper condition and repaint every screen.

        The key is ``state.condition`` and the wallpaper suffix is ``-highlight``. Both have
        to match what ``config.py`` reads at startup and what ``install.py`` writes: a name
        that exists only here persists nothing, and the missing wallpaper key then raises
        ``KeyError`` out of ``poll()``, which freezes the cell for the rest of the session.
        """
        configuration = shared.state.update_state(
            self.configuration_file_path, condition=condition
        )
        self.condition = condition

        theme = configuration.get("state", {}).get("theme")
        wallpapers = configuration.get("wallpapers", {})
        key = theme if condition == "normal" else f"{theme}-highlight"
        path_to_wallpaper = wallpapers.get(key)
        if not path_to_wallpaper:
            return
        path_to_wallpaper = os.path.expanduser(path_to_wallpaper)
        for screen in self.qtile.screens:
            # In the screen's own mode: without one the image is drawn at its native size
            # from the corner, and a wallpaper larger than the screen shows as a crop.
            screen.set_wallpaper(path_to_wallpaper, screen.wallpaper_mode)

    def poll(self) -> str:
        measurement = shared.stream.read_measurement(self.r, "broadcast")
        if measurement is None:
            return ""
        # Default to not-streaming: a payload missing the key must not flip the desktop
        # into the urgent wallpaper.
        streaming = measurement.get("streaming", False)
        obs = measurement.get("obs", False)

        icon = self.symbols["broadcast.on" if obs else "broadcast.off"]

        if streaming:
            if self.condition != "urgent":
                self._apply_condition("urgent")
            return f"<span color='{self.highlight_color}'>{icon}</span>"

        if self.condition != "normal":
            self._apply_condition("normal")
        return icon
