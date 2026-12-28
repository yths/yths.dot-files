"""Audio capture failures must not block or crash the window manager."""

import json
import pathlib
import threading
from multiprocessing.connection import Connection
from typing import Any, cast

import numpy
import preview_audio
import pytest
import shared.audio_capture
import shared.spectrum
import widgets.audio
from widgets.audio import WidgetAudio

OUTPUTS = [
    {"index": 1, "name": "speakers", "monitor_source": "speakers.monitor"},
    {"index": 2, "name": "dock", "monitor_source": "dock.monitor"},
]


@pytest.mark.parametrize(
    ("name", "direction", "expected"),
    [(None, 0, 10), ("dock", 0, 20), ("speakers", 1, 20), ("speakers", -1, 20), ("headset", 0, 10)],
)
def test_output_selection_uses_only_sink_monitors(name: str | None, direction: int, expected: int) -> None:
    sinks = [
        {"index": 10, "name": "speakers", "monitor_source": "speakers.monitor"},
        {"index": 20, "name": "dock", "monitor_source": "dock.monitor"},
        {"index": 30, "name": "not-a-monitor"},
    ]
    selected = shared.audio_capture.select_output(sinks, "speakers", name, direction)
    assert selected is not None
    assert selected["index"] == expected
    assert shared.audio_capture.select_output(sinks, "missing", None, 0) is None


class FakeCapture:
    """Record capture requests without starting native audio."""

    def __init__(self, num_bars: int, output: str | None = None) -> None:
        self.num_bars = num_bars
        self.output = output
        self.reads = 0
        self.selections: list[tuple[str | None, int]] = []
        self.closed = False
        self.frame: tuple[int, str, list[float]] | None = None

    def read(self) -> tuple[int, str, list[float]] | None:
        self.reads += 1
        if self.frame is not None and self.selections and self.selections[-1][1]:
            # As the real capture does: where a step arrived is the output it stays on.
            self.output = self.frame[1]
        return self.frame

    def select(self, output: str | None = None, direction: int = 0) -> None:
        self.output = output
        self.selections.append((output, direction))

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def capture(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(widgets.audio.shared.audio_capture, "AudioCapture", FakeCapture)
    monkeypatch.setattr(widgets.audio.shared.stream, "read_measurement", lambda _r, _s: None)


def _widget(tmp_path: pathlib.Path, mode: str = "automatic", output: str | None = None) -> WidgetAudio:
    """A widget on a configuration of its own, with ``output`` as the one chosen earlier."""
    state = {"audio_mode": mode} | ({} if output is None else {"audio_output": output})
    configuration = tmp_path / "config.json"
    configuration.write_text(json.dumps({"state": state}))
    return WidgetAudio(r=None, configuration_file_path=str(configuration))


def _state(tmp_path: pathlib.Path) -> dict[str, Any]:
    return json.loads((tmp_path / "config.json").read_text())["state"]


def _show(widget: WidgetAudio, index: int, name: str) -> None:
    """Have a frame of the output called ``name`` arrive, and the widget read it."""
    _fake(widget).frame = (index, name, [0.5] * widget.NUM_BARS)
    widget.poll()


def _fake(widget: WidgetAudio) -> FakeCapture:
    """The capture the widget was built with, which the ``capture`` fixture made a fake."""
    assert isinstance(widget.capture, FakeCapture)
    return widget.capture


def test_building_the_widget_starts_no_capture(tmp_path: pathlib.Path, capture: None) -> None:
    widget = _widget(tmp_path)
    assert _fake(widget).reads == 0


# An output chosen earlier is not followed in automatic mode: the mode decides, and the name
# is only kept for the next time the mode is manual.
def test_automatic_mode_selects_default_in_the_worker(tmp_path: pathlib.Path, capture: None) -> None:
    widget = _widget(tmp_path, output="dock")
    assert _fake(widget).output is None
    widget.poll()
    assert _fake(widget).reads == 1


# Manual mode once remembered only that it was manual. The widget was built with no output,
# so after every restart it followed the default exactly as automatic does.
def test_manual_mode_opens_the_output_chosen_before_the_restart(tmp_path: pathlib.Path, capture: None) -> None:
    widget = _widget(tmp_path, mode="manual", output="dock")
    assert _fake(widget).output == "dock"


def test_a_chosen_output_of_the_wrong_type_is_no_output(tmp_path: pathlib.Path, capture: None) -> None:
    (tmp_path / "config.json").write_text(json.dumps({"state": {"audio_mode": "manual", "audio_output": 31}}))
    widget = WidgetAudio(r=None, configuration_file_path=str(tmp_path / "config.json"))
    assert _fake(widget).output is None


@pytest.mark.parametrize(("method", "direction"), [("device_up", 1), ("device_down", -1)])
def test_wheel_only_requests_a_worker_device_change(
    tmp_path: pathlib.Path, capture: None, method: str, direction: int,
) -> None:
    widget = _widget(tmp_path)
    _show(widget, 1, "speakers")
    reads = _fake(widget).reads
    getattr(widget, method)()
    assert _fake(widget).selections == [("speakers", direction)]
    assert _fake(widget).reads == reads
    assert widget.mode == "manual"


def test_the_output_the_wheel_arrives_at_is_remembered(tmp_path: pathlib.Path, capture: None) -> None:
    widget = _widget(tmp_path)
    _show(widget, 1, "speakers")
    widget.device_up()
    assert "audio_output" not in _state(tmp_path), "the worker has not said where the step arrived"
    _show(widget, 2, "dock")
    assert _state(tmp_path) == {"audio_mode": "manual", "audio_output": "dock"}
    assert _fake(widget).selections == [("speakers", 1)], "the worker is on that output already"


def test_making_the_meter_manual_stays_on_the_output_it_shows(tmp_path: pathlib.Path, capture: None) -> None:
    widget = _widget(tmp_path)
    _show(widget, 2, "dock")
    widget.toggle_mode()
    assert _state(tmp_path) == {"audio_mode": "manual", "audio_output": "dock"}
    assert _fake(widget).selections == [("dock", 0)]


def test_a_meter_made_manual_before_its_first_frame_stays_on_that_frame(
    tmp_path: pathlib.Path, capture: None,
) -> None:
    widget = _widget(tmp_path)
    widget.toggle_mode()
    assert _fake(widget).selections == []
    _show(widget, 1, "speakers")
    assert _state(tmp_path) == {"audio_mode": "manual", "audio_output": "speakers"}
    assert _fake(widget).selections == [("speakers", 0)]


# The default stands in while the chosen output is away, and must not replace it: a headset
# that is switched on again is the output to go back to.
def test_a_stand_in_does_not_replace_the_chosen_output(tmp_path: pathlib.Path, capture: None) -> None:
    widget = _widget(tmp_path, mode="manual", output="headset")
    _show(widget, 1, "speakers")
    assert _state(tmp_path)["audio_output"] == "headset"
    assert _fake(widget).output == "headset"


def test_automatic_toggle_discards_the_manual_device(tmp_path: pathlib.Path, capture: None) -> None:
    widget = _widget(tmp_path, mode="manual", output="dock")
    widget.toggle_mode()
    assert _fake(widget).selections == [(None, 0)]
    assert _state(tmp_path)["audio_mode"] == "automatic"


def test_meter_renders_frames_from_the_worker(tmp_path: pathlib.Path, capture: None) -> None:
    widget = _widget(tmp_path)
    _show(widget, 2, "dock")
    assert (widget.device_id, widget.output) == (2, "dock")
    assert len(widget.visualization) == widget.NUM_BARS
    assert widget.visualization == shared.spectrum.render(
        [0.5] * widget.NUM_BARS, widget.symbols["meter.ramp"],
    )


def test_meter_clears_a_stale_capture_frame(
    tmp_path: pathlib.Path, capture: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    widget = _widget(tmp_path)
    widget.visualization = "x" * widget.NUM_BARS
    widget.last_frame_at = 10.0
    monkeypatch.setattr(widgets.audio.time, "monotonic", lambda: 11.0)
    widget.poll()
    assert widget.visualization == shared.spectrum.SILENCE * widget.NUM_BARS


def test_finalize_stops_the_worker(
    tmp_path: pathlib.Path, capture: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(widgets.audio.libqtile.widget.base.InLoopPollText, "finalize", lambda _self: None)
    widget = _widget(tmp_path)
    widget.finalize()
    assert _fake(widget).closed


def _waiting_worker(connection: Connection, num_bars: int, name: str | None, direction: int) -> None:
    connection.send((1, "speakers", [0.5] * num_bars))
    threading.Event().wait(timeout=10)


# Each start of the worker is a new interpreter that imports this module again, which takes
# seconds on a busy machine. The 30 seconds are the most a start may take there, not a wait:
# a run that passes goes on as soon as the first frame arrives.
@pytest.mark.slow
def test_native_worker_death_is_contained_and_capture_recovers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shared.audio_capture, "capture_worker", _waiting_worker)
    capture = shared.audio_capture.AudioCapture(16)
    try:
        capture.read()
        assert capture._connection is not None
        assert capture._connection.poll(timeout=30)
        assert capture.read() == (1, "speakers", [0.5] * 16)
        process = capture._process
        assert process is not None
        process.kill()
        process.join(timeout=5)
        assert not process.is_alive()
        assert capture.read() is None
        assert capture._process is None
        assert capture.read() is None
        assert capture._process is None, "a crashed device must not cause a restart storm"
        capture._next_start = 0
        capture.read()
        assert capture._connection is not None
        assert capture._connection.poll(timeout=30)
        assert capture.read() == (1, "speakers", [0.5] * 16)
    finally:
        capture.close()


@pytest.mark.parametrize(
    ("name", "direction", "expected"),
    [(None, 0, "speakers"), ("dock", 0, "dock"), ("speakers", 1, "dock"), ("speakers", -1, "dock")],
)
def test_worker_captures_only_the_selected_output_monitor(
    monkeypatch: pytest.MonkeyPatch, name: str | None, direction: int, expected: str,
) -> None:
    frames = []
    sources = []

    class FakeMonitor:
        def __init__(self, source: str) -> None:
            sources.append(source)

        def read(self) -> numpy.ndarray:
            return numpy.zeros((2048, 2))

        def close(self) -> None:
            pass

    class FakeConnection:
        def send(self, frame: tuple[int, str, list[float]]) -> None:
            frames.append(frame)
            raise BrokenPipeError

        def close(self) -> None:
            pass

    monkeypatch.setattr(shared.audio_capture, "default_output", lambda: "speakers")
    monkeypatch.setattr(shared.audio_capture, "output_monitors", lambda: OUTPUTS)
    monkeypatch.setattr(shared.audio_capture, "OutputMonitor", FakeMonitor)
    shared.audio_capture.capture_worker(cast("Connection", FakeConnection()), 16, name, direction)
    index = next(output["index"] for output in OUTPUTS if output["name"] == expected)
    assert frames == [(index, expected, [0.0] * 16)]
    assert sources == [f"{expected}.monitor"]


def test_worker_follows_default_output_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    defaults = iter(["speakers", "dock", "dock"])
    sources = []
    closed = []
    frames = []

    class FakeMonitor:
        def __init__(self, source: str) -> None:
            self.source = source
            sources.append(source)

        def read(self) -> numpy.ndarray:
            return numpy.zeros((2048, 2))

        def close(self) -> None:
            closed.append(self.source)

    class FakeConnection:
        def send(self, frame: tuple[int, str, list[float]]) -> None:
            frames.append(frame)
            if len(frames) == 2:
                raise BrokenPipeError

        def close(self) -> None:
            pass

    monkeypatch.setattr(shared.audio_capture, "default_output", lambda: next(defaults))
    monkeypatch.setattr(shared.audio_capture, "output_monitors", lambda: OUTPUTS)
    monkeypatch.setattr(shared.audio_capture, "OutputMonitor", FakeMonitor)
    monkeypatch.setattr(shared.audio_capture, "SINK_CHECK_SECONDS", 0)
    shared.audio_capture.capture_worker(cast("Connection", FakeConnection()), 16, None, 0)
    assert sources == ["speakers.monitor", "dock.monitor"]
    assert closed == sources
    assert [frame[0] for frame in frames] == [1, 2]


class _Worker:
    """What a worker run needs replaced: the outputs there are, and the monitors it opens."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, frames_wanted: int) -> None:
        self.outputs = list(OUTPUTS)
        self.sources: list[str] = []
        self.frames: list[tuple[int, str, list[float]]] = []
        self.frames_wanted = frames_wanted
        self.on_frame: Any = lambda _count: None
        worker = self

        class FakeMonitor:
            def __init__(self, source: str) -> None:
                worker.sources.append(source)

            def read(self) -> numpy.ndarray:
                return numpy.zeros((2048, 2))

            def close(self) -> None:
                pass

        monkeypatch.setattr(shared.audio_capture, "default_output", lambda: "speakers")
        monkeypatch.setattr(shared.audio_capture, "output_monitors", lambda: self.outputs)
        monkeypatch.setattr(shared.audio_capture, "OutputMonitor", FakeMonitor)
        monkeypatch.setattr(shared.audio_capture, "SINK_CHECK_SECONDS", 0)

    def send(self, frame: tuple[int, str, list[float]]) -> None:
        self.frames.append(frame)
        self.on_frame(len(self.frames))
        if len(self.frames) == self.frames_wanted:
            raise BrokenPipeError

    def close(self) -> None:
        pass

    def run(self, name: str | None, direction: int = 0) -> list[str]:
        shared.audio_capture.capture_worker(cast("Connection", self), 16, name, direction)
        return [frame[1] for frame in self.frames]


HEADSET = {"index": 7, "name": "headset", "monitor_source": "headset.monitor"}


def test_worker_shows_the_default_while_the_chosen_output_is_away(monkeypatch: pytest.MonkeyPatch) -> None:
    worker = _Worker(monkeypatch, frames_wanted=3)
    assert worker.run("headset") == ["speakers"] * 3
    assert worker.sources == ["speakers.monitor"], "nothing changed, so nothing is opened again"


def test_worker_goes_back_to_the_chosen_output_when_it_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    worker = _Worker(monkeypatch, frames_wanted=3)

    def switch_on(count: int) -> None:
        if count == 2:
            worker.outputs.append(HEADSET)

    worker.on_frame = switch_on
    assert worker.run("headset") == ["speakers", "speakers", "headset"]


def test_worker_stays_on_a_chosen_output_when_the_default_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    worker = _Worker(monkeypatch, frames_wanted=3)
    worker.on_frame = lambda _count: monkeypatch.setattr(shared.audio_capture, "default_output", lambda: "speakers-2")
    assert worker.run("dock") == ["dock"] * 3
    assert worker.sources == ["dock.monitor"]


# A step that was taken again each time the worker reselected would walk through the outputs.
def test_worker_takes_a_step_once(monkeypatch: pytest.MonkeyPatch) -> None:
    worker = _Worker(monkeypatch, frames_wanted=3)
    assert worker.run("speakers", direction=1) == ["dock"] * 3
    assert worker.sources == ["dock.monitor"]


def test_worker_reports_output_signal(monkeypatch: pytest.MonkeyPatch) -> None:
    frames = []
    tone = numpy.sin(2 * numpy.pi * 440 * numpy.arange(2048) / 48000) * 0.1

    class FakeMonitor:
        def __init__(self, source: str) -> None:
            assert source == "speakers.monitor"

        def read(self) -> numpy.ndarray:
            return numpy.column_stack((tone, tone))

        def close(self) -> None:
            pass

    class FakeConnection:
        def send(self, frame: tuple[int, str, list[float]]) -> None:
            frames.append(frame)
            raise BrokenPipeError

        def close(self) -> None:
            pass

    monkeypatch.setattr(shared.audio_capture, "default_output", lambda: "speakers")
    monkeypatch.setattr(shared.audio_capture, "output_monitors", lambda: OUTPUTS)
    monkeypatch.setattr(shared.audio_capture, "OutputMonitor", FakeMonitor)
    shared.audio_capture.capture_worker(cast("Connection", FakeConnection()), 16, None, 0)
    assert frames[0][:2] == (1, "speakers")
    assert max(frames[0][2]) > 0


@pytest.mark.parametrize("device", [2, "dock"])
def test_preview_selects_output_monitor(monkeypatch: pytest.MonkeyPatch, device: int | str) -> None:
    sources = []

    class FakeMonitor:
        def __init__(self, source: str) -> None:
            sources.append(source)

        def read(self) -> numpy.ndarray:
            raise KeyboardInterrupt

        def close(self) -> None:
            pass

    monkeypatch.setattr(shared.audio_capture, "default_output", lambda: "speakers")
    monkeypatch.setattr(shared.audio_capture, "output_monitors", lambda: OUTPUTS)
    monkeypatch.setattr(shared.audio_capture, "OutputMonitor", FakeMonitor)
    assert preview_audio.preview(device, 16) == 0
    assert sources == ["dock.monitor"]
