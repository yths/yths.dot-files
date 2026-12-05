"""Qtile widget: audio level visualisation.

Renders a bar-style level meter sampled by an isolated capture process and overlays a
notification colour when the system mute state (read from the ``audio`` Redis stream)
is active. Implements ``libqtile.widget.base.InLoopPollText``.

In automatic mode the meter follows the default output. Middle-click makes it manual, and
it then stays on the output it shows; the wheel steps to the next one. The output chosen
is kept in ``state.audio_output``, by the sink's name, so manual mode is on the same output
after a restart.
"""

import time
from typing import Any

import libqtile.widget.base
import numpy
import redis
import shared.audio_capture
import shared.spectrum
import shared.state
import shared.stream
import symbols as vocabulary


class WidgetAudio(libqtile.widget.base.InLoopPollText):
    def __init__(
        self,
        r: redis.Redis | None,
        num_bars: int = 16,
        notification_color: str = "#ff0000",
        configuration_file_path: str | None = None,
        symbols: dict[str, Any] | None = None,
        **config: Any,
    ) -> None:
        libqtile.widget.base.InLoopPollText.__init__(self, **config)
        self.r = r

        self.notification_color = notification_color
        self.configuration_file_path = (
            configuration_file_path
            if configuration_file_path is not None
            else shared.state.CONFIGURATION_FILE_PATH
        )

        self.MAX_DECAY = 32

        self.NUM_BARS = num_bars
        self.visualization = shared.spectrum.SILENCE * self.NUM_BARS
        self.last_frame_at = time.monotonic()
        #: The active vocabulary, passed down from config.py the same way the colours are.
        #: Defaults to ASCII so a widget built without one still draws a meter.
        self.symbols: dict[str, Any] = symbols or vocabulary.SYMBOLS
        state = shared.state.read_state(self.configuration_file_path).get("state", {})
        self.mode = state.get("audio_mode", "automatic")
        #: The output the meter shows: the sink's index for the marker, and its name. Both
        #: come with the first frame.
        self.device_id: int | None = None
        self.output: str | None = None
        #: Set while manual mode has no output yet: the next frame's is the one to stay on.
        self.choosing = False
        chosen = state.get("audio_output")
        self.capture = shared.audio_capture.AudioCapture(
            self.NUM_BARS, chosen if self.mode == "manual" and isinstance(chosen, str) else None,
        )

        self.add_callbacks({
            "Button2": self.toggle_mode,
            "Button4": self.device_up,
            "Button5": self.device_down,
        })
        self.decay = 0

    def _set_mode(self, mode: str) -> None:
        if mode == self.mode:
            return
        self.mode = mode
        shared.state.update_state(self.configuration_file_path, audio_mode=mode)

    def _stay_on(self, output: str) -> None:
        """Record ``output`` as the one manual mode stays on, also after a restart."""
        self.choosing = False
        shared.state.update_state(self.configuration_file_path, audio_output=output)

    def toggle_mode(self) -> None:
        self.decay = self.MAX_DECAY
        if self.mode == "manual":
            self._set_mode("automatic")
            self.choosing = False
            self.capture.select(None)
            return
        self._set_mode("manual")
        if self.output is None:
            # No frame has arrived yet, so there is nothing to stay on until one does.
            self.choosing = True
            return
        self._stay_on(self.output)
        self.capture.select(self.output)

    def _step(self, direction: int) -> None:
        self.decay = self.MAX_DECAY
        self._set_mode("manual")
        # The worker takes the step, on a list of outputs it reads itself. Which output
        # that is comes back with its first frame.
        self.choosing = True
        self.capture.select(self.output, direction=direction)

    def device_up(self) -> None:
        self._step(1)

    def device_down(self) -> None:
        self._step(-1)

    def poll(self) -> str:
        frame = self.capture.read()
        if frame is not None:
            self.device_id, self.output, levels = frame
            if self.choosing:
                self._stay_on(self.output)
                if self.capture.output != self.output:
                    self.capture.select(self.output)
            self.visualization = shared.spectrum.render(levels, self.symbols["meter.ramp"])
            self.last_frame_at = time.monotonic()
        elif time.monotonic() - self.last_frame_at >= 1.0:
            self.visualization = shared.spectrum.SILENCE * self.NUM_BARS

        measurement = shared.stream.read_measurement(self.r, "audio")
        if measurement is None:
            return ""

        output = f"<span letter_spacing='1024'>|{self.visualization}|</span>"

        if measurement.get("muted") or measurement.get("volume", 0) <= 1:
            output = f"<span color='{self.notification_color}'>{output}</span>"
        alpha = numpy.clip(round(measurement.get("volume", 0) / 100 * 65536), 6554, 65535)
        output = f"<span alpha='{alpha}'>{output}</span>"
        if self.decay > 0:
            self.decay -= 1
            self.decay = max(self.decay, 0)
            mode_marker = "A" if self.mode == "automatic" else "M"
            fgalpha = max(self.decay * round(65535 / self.MAX_DECAY), 1)
            output = (
                f"<span fgalpha='{fgalpha}'>{mode_marker}:{self.device_id}</span>"
                + output
            )
        return output


    def finalize(self) -> None:
        self.capture.close()
        libqtile.widget.base.InLoopPollText.finalize(self)
