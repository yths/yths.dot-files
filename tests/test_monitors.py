"""Monitor detection, and keeping ``config.json`` in step with a hotplug."""

import json
from pathlib import Path
from typing import Any

import pytest
import shared.state
from shared import monitors


class FakeMonitor:
    """What screeninfo returns, reduced to the attributes the geometry is derived from."""

    def __init__(self, name: str, pixels: tuple[int, int], millimetres: tuple[int, int],
                 is_primary: bool = False) -> None:
        self.name, self.is_primary = name, is_primary
        self.width, self.height = pixels
        self.width_mm, self.height_mm = millimetres


@pytest.fixture(autouse=True)
def identities(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """The monitors' own names by output, in place of asking the X server: none, to begin with.

    And no scales chosen, whatever the machine the tests run on has.
    """
    names: dict[str, str] = {}
    monkeypatch.setattr(monitors, "SCALES_FILE", str(tmp_path / "scales.json"))
    monkeypatch.setattr(monitors.apply_icc, "detect_identities", lambda: names)
    return names


def configuration(monitors_block: dict[str, Any]) -> dict[str, Any]:
    return {"name": "default", "state": {"theme": "dark"}, "monitors": monitors_block}


def write(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload))
    return path


def test_geometry_is_derived_from_the_physical_size(monkeypatch: pytest.MonkeyPatch) -> None:
    # 3840px across 598mm is 163 dpi; every scaled size in the bar is that over 100.
    monkeypatch.setattr(monitors.screeninfo, "get_monitors",
                        lambda: [FakeMonitor("HDMI-0", (3840, 2160), (598, 336), True)])
    detected = monitors.detect()["HDMI-0"]
    assert detected["width_dpi"] == 163
    assert detected["scaling_factor"] == pytest.approx(1.63)
    assert detected["is_primary"] is True


def test_a_monitor_reporting_no_physical_size_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    # Some virtual outputs report 0mm, which would divide by zero on the way to a DPI.
    monkeypatch.setattr(monitors.screeninfo, "get_monitors",
                        lambda: [FakeMonitor("VIRTUAL1", (1920, 1080), (0, 0))])
    assert monitors.detect() == {}


def test_a_failed_query_is_not_an_empty_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_error() -> None:
        raise monitors.screeninfo.ScreenInfoError("no display")
    monkeypatch.setattr(monitors.screeninfo, "get_monitors", raise_error)
    assert monitors.detect() == {}


def test_an_unchanged_layout_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # This is what stops the bar being rebuilt on every screen-change event that is not a plug.
    monkeypatch.setattr(monitors.screeninfo, "get_monitors",
                        lambda: [FakeMonitor("HDMI-0", (3840, 2160), (598, 336), True)])
    detected = monitors.detect()
    path = write(tmp_path / "config.json", configuration(detected))
    assert monitors.refresh(str(path)) is False


def test_a_new_display_is_recorded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(tmp_path / "config.json", configuration({}))
    monkeypatch.setattr(monitors.screeninfo, "get_monitors",
                        lambda: [FakeMonitor("HDMI-0", (3840, 2160), (598, 336), True),
                                 FakeMonitor("DP-1", (1920, 1080), (527, 296))])
    assert monitors.refresh(str(path)) is True
    recorded = json.loads(path.read_text())["monitors"]
    assert sorted(recorded) == ["DP-1", "HDMI-0"]
    assert recorded["DP-1"]["scaling_factor"] > 0


# A failed query must never be mistaken for "every display was unplugged": writing that would
# leave the desktop with no geometry to scale from and nothing able to recover it.
def test_a_failed_query_never_erases_the_recorded_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = {"HDMI-0": {"scaling_factor": 1.63, "is_primary": True}}
    path = write(tmp_path / "config.json", configuration(original))
    monkeypatch.setattr(monitors, "detect", dict)
    assert monitors.refresh(str(path)) is False
    assert json.loads(path.read_text())["monitors"] == original


def test_refresh_on_a_missing_configuration_does_nothing(tmp_path: Path) -> None:
    assert monitors.refresh(str(tmp_path / "absent.json")) is False


def test_refresh_leaves_the_rest_of_the_configuration_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write(tmp_path / "config.json", configuration({}))
    monkeypatch.setattr(monitors.screeninfo, "get_monitors",
                        lambda: [FakeMonitor("HDMI-0", (3840, 2160), (598, 336), True)])
    monitors.refresh(str(path))
    written = shared.state.read_state(str(path))
    assert written["name"] == "default"
    assert written["state"]["theme"] == "dark"


# The U28D590 says 607 mm in its 2560x1440 mode and is 620: a bank card drawn 85.6 mm wide
# measured 88 on the glass.
def test_a_measured_size_replaces_the_reported_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, identities: dict[str, str]
) -> None:
    monkeypatch.setattr(monitors, "SIZES_FILE", str(write(tmp_path / "sizes.json", {"U28D590": [620, 349]})))
    monkeypatch.setattr(monitors.screeninfo, "get_monitors",
                        lambda: [FakeMonitor("DP-2-6", (2560, 1440), (607, 345), True),
                                 FakeMonitor("eDP-1", (1920, 1080), (309, 174))])
    identities.update({"DP-2-6": "U28D590", "eDP-1": "LGD0521"})
    detected = monitors.detect()
    assert (detected["DP-2-6"]["width_mm"], detected["DP-2-6"]["height_mm"]) == (620, 349)
    assert detected["DP-2-6"]["scaling_factor"] == pytest.approx(1.05)
    assert detected["eDP-1"]["width_mm"] == 309


def test_without_the_file_the_reported_size_stands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, identities: dict[str, str]
) -> None:
    monkeypatch.setattr(monitors, "SIZES_FILE", str(tmp_path / "absent.json"))
    monkeypatch.setattr(monitors.screeninfo, "get_monitors",
                        lambda: [FakeMonitor("DP-2-6", (2560, 1440), (607, 345), True)])
    identities["DP-2-6"] = "U28D590"
    assert monitors.detect()["DP-2-6"]["width_mm"] == 607


def test_a_chosen_scale_is_kept_by_the_monitors_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, identities: dict[str, str]
) -> None:
    path = write(tmp_path / "config.json", configuration({}))
    monkeypatch.setattr(monitors.shared.state, "CONFIGURATION_FILE_PATH", str(path))
    monkeypatch.setattr(monitors.screeninfo, "get_monitors",
                        lambda: [FakeMonitor("DP-2-5", (1920, 1080), (598, 336), True),
                                 FakeMonitor("eDP-1", (1920, 1080), (309, 174))])
    identities.update({"DP-2-5": "S27B550", "eDP-1": "LGD0521"})
    assert monitors.rescale("DP-2-5", 0.05) is True
    assert monitors.rescale("DP-2-5", 0.05) is True
    assert json.loads(Path(monitors.SCALES_FILE).read_text()) == {"S27B550": 1.1}
    recorded = json.loads(path.read_text())["monitors"]
    assert recorded["DP-2-5"]["scaling_factor"] == pytest.approx(0.82 * 1.1)
    assert recorded["eDP-1"]["scaling_factor"] == pytest.approx(1.58)

    # On another output it is the same monitor.
    identities.clear()
    identities.update({"HDMI-1": "S27B550"})
    monkeypatch.setattr(monitors.screeninfo, "get_monitors",
                        lambda: [FakeMonitor("HDMI-1", (1920, 1080), (598, 336), True)])
    assert monitors.detect()["HDMI-1"]["scale"] == 1.1


def test_a_scale_stops_at_its_limits_and_needs_a_name(identities: dict[str, str]) -> None:
    write(Path(monitors.SCALES_FILE), {"U28D590": monitors.SCALES[1]})
    identities["DP-2-6"] = "U28D590"
    assert monitors.rescale("DP-2-6", 0.05) is False
    assert monitors.rescale("DP-9", 0.05) is False
