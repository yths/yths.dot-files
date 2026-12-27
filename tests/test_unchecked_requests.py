"""The request name qtile hides a window by, on an xcffib that no longer has it.

python-xcffib 1.11.0 dropped the ``__getattr__`` that answered ``UnmapWindowUnchecked``.
qtile 0.37.1 calls it for every window it hides, so a window could not be moved to another
group, and a restart of qtile -- every theme switch is one -- ended the X session.
"""

import functools
from collections.abc import Iterator
from typing import Any

import pytest
import xcffib
import xcffib.xproto
from shared import unchecked_requests


@pytest.fixture
def restored() -> Iterator[bool]:
    """Whether ``restore`` had to act on the xcffib installed here, undone afterwards."""
    acted = unchecked_requests.restore()
    yield acted
    if acted:
        extension: Any = xcffib.Extension
        del extension.__getattr__


def test_the_name_qtile_unmaps_by_is_the_plain_request_sent_unchecked(restored: bool) -> None:
    # Made without a connection: the name is looked up, and nothing is sent.
    core: Any = object.__new__(xcffib.xproto.xprotoExtension)
    request = core.UnmapWindowUnchecked
    if restored:
        assert isinstance(request, functools.partial)
        assert request.func == core.UnmapWindow
        assert request.keywords == {"is_checked": False}


class Requests:
    """An extension with one request, recording how it was sent."""

    def __init__(self) -> None:
        self.sent: list[tuple[int, bool]] = []

    def UnmapWindow(self, window: int, is_checked: bool = True) -> None:
        self.sent.append((window, is_checked))


def test_an_unchecked_name_sends_its_request_unchecked() -> None:
    requests = Requests()
    unchecked_requests.unchecked(requests, "UnmapWindowUnchecked")(7)
    assert requests.sent == [(7, False)]


# The fallback answers for every name the class lacks. One that invented a request for any
# of them would have turned a misspelt call into something sent to the X server.
@pytest.mark.parametrize("name", ["UnmapWindowChecked", "NoSuchRequestUnchecked", "wid"])
def test_any_other_missing_name_is_still_missing(name: str) -> None:
    with pytest.raises(AttributeError):
        unchecked_requests.unchecked(Requests(), name)


def test_an_xcffib_that_answers_is_left_as_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    def theirs(_extension: object, name: str) -> None:
        raise AttributeError(name)

    monkeypatch.setattr(xcffib.Extension, "__getattr__", theirs, raising=False)
    assert unchecked_requests.restore() is False
    assert vars(xcffib.Extension)["__getattr__"] is theirs
