"""qtile's list of screens, read without X asking the monitors again."""

from typing import Any

import pytest
import xcffib.randr
from shared import quiet_outputs


def test_the_request_that_reads_every_monitor_is_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    extension: Any = xcffib.randr.randrExtension
    # Put back afterwards: the assignment is to a class every other test shares.
    monkeypatch.setattr(extension, "GetScreenResources", extension.GetScreenResources)
    quiet_outputs.install()
    assert extension.GetScreenResources is extension.GetScreenResourcesCurrent


def test_both_replies_list_the_outputs_qtile_reads() -> None:
    for reply in (xcffib.randr.GetScreenResourcesReply, xcffib.randr.GetScreenResourcesCurrentReply):
        assert "outputs" in reply.__init__.__code__.co_names
