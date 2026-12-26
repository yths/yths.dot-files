"""Qtile widget: IP-derived geolocation with current sunrise/sunset.

Reads the newest entry of the ``location`` Redis stream that was not looked up through the
VPN -- behind one, the IP geolocates to the exit server -- and surfaces the day/night
transition that drives the automatic theme switch, with the next one in
``notification_color``. It also moves the system timezone to that
location's, through ``shared.timezone``; see ``configuration/timezone/README.md``.
``InLoopPollText`` based, so ``poll()`` must never raise: ``timer_setup``
reschedules only after ``tick()`` returns, and one escaped exception freezes the cell — and
with it the automatic theme switch — for the rest of the session.
"""

import datetime
import os
import subprocess
import zoneinfo
from typing import Any

import libqtile.widget.base
import redis
import shared.state
import shared.stream
import shared.timezone
import symbols as vocabulary

#: Repository root, resolved through the ~/.config/qtile symlink qtile loads this file
#: through. Reaching helper/ directly is what lets the patcher symlinks in this directory
#: -- which existed only to be reachable from here -- be removed.
REPOSITORY_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
)


class WidgetLocation(libqtile.widget.base.InLoopPollText):
    # Nerd Font Private Use Area glyphs. They render as blank in most editors and
    # diffs, so they are named here rather than inlined into the format strings below.

    def __init__(
        self,
        r: redis.Redis | None,
        notification_color: str = "#ff0000",
        configuration_file_path: str | None = None,
        symbols: dict[str, Any] | None = None,
        **config: Any,
    ) -> None:
        libqtile.widget.base.InLoopPollText.__init__(self, **config)
        self.r = r
        self.configuration_file_path = (
            configuration_file_path
            if configuration_file_path is not None
            else shared.state.CONFIGURATION_FILE_PATH
        )

        self.timezone = shared.timezone.TimezoneFollower()

        self.notification_color = notification_color
        #: The active vocabulary, passed down from config.py the same way the colours are.
        #: Defaults to ASCII so a widget built without one still draws something.
        self.symbols: dict[str, Any] = symbols or vocabulary.SYMBOLS

        self.add_callbacks(
            {"Button2": self.toggle_mode, "Button3": self.toggle_theme_manually}
        )

    def toggle_mode(self) -> None:
        state = shared.state.read_state(self.configuration_file_path).get("state", {})
        mode = "manual" if state.get("theme_mode") == "automatic" else "automatic"
        shared.state.update_state(self.configuration_file_path, theme_mode=mode)

    def toggle_theme_manually(self) -> None:
        state = shared.state.read_state(self.configuration_file_path).get("state", {})
        theme = "light" if state.get("theme") == "dark" else "dark"
        shared.state.update_state(self.configuration_file_path, theme_mode="manual")
        self.apply_theme(theme)

    def apply_theme(self, theme: str) -> None:
        """Set the theme to ``theme`` and re-patch every application.

        Takes the target rather than flipping whatever is on disk, so repeated calls
        converge instead of cancelling each other out.
        """
        shared.state.update_state(self.configuration_file_path, theme=theme)
        subprocess.Popen(
            args=[
                "python",
                os.path.join(REPOSITORY_ROOT, "helper", "patch_configurations.py"),
            ]
        )

    def _now(self, timezone: str | None) -> datetime.time:
        """Local time in the *geolocated* zone, which is what sunrise/sunset are given in."""
        if timezone:
            try:
                return datetime.datetime.now(zoneinfo.ZoneInfo(timezone)).time()
            except (zoneinfo.ZoneInfoNotFoundError, ValueError):
                pass
        return datetime.datetime.now().astimezone().time()

    def poll(self) -> str:
        measurement = shared.stream.read_latest(
            self.r, "location", lambda entry: not entry.get("vpn")
        )
        if measurement is None:
            return ""
        timezone = measurement.get("timezone")
        self.timezone.follow(timezone if isinstance(timezone, str) else None)

        sunrise = measurement.get("sunrise")
        sunset = measurement.get("sunset")
        if not isinstance(sunrise, str) or not isinstance(sunset, str):
            return ""
        try:
            sunrise_ts = datetime.time.fromisoformat(sunrise)
            sunset_ts = datetime.time.fromisoformat(sunset)
        except ValueError:
            return ""

        # The backend queries sunrisesunset.io with the IP-derived timezone, so these are
        # wall-clock times *there* — compare against that zone, not the machine's.
        now = self._now(measurement.get("timezone"))
        is_night = now < sunrise_ts or now > sunset_ts
        theme = "dark" if is_night else "light"

        state = shared.state.read_state(self.configuration_file_path).get("state", {})
        if theme != state.get("theme") and state.get("theme_mode") == "automatic":
            self.apply_theme(theme)

        mode_icon = f" {self.symbols['location.manual']}" if state.get("theme_mode") == "manual" else ""

        if is_night:
            return (
                f"<span color='{self.notification_color}'>"
                f"{self.symbols['location.sunrise']} {sunrise}</span> "
                f"{self.symbols['location.sunset']} {sunset}{mode_icon}"
            )
        return (
            f"{self.symbols['location.sunrise']} {sunrise} "
            f"<span color='{self.notification_color}'>"
            f"{self.symbols['location.sunset']} {sunset}</span>{mode_icon} "
        )
