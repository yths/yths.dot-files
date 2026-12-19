"""``shared.stream``: every failure a bar cell has to survive, and the rename fallback."""

import json
from typing import Any

import pytest
import redis.exceptions
from shared import stream


class FakeRedis:
    """Just enough of the client for ``xrevrange``, plus a way to make it misbehave."""

    def __init__(
        self, entries: dict[str, list] | None = None, raises: Exception | None = None
    ) -> None:
        self.entries = entries or {}
        self.raises = raises
        self.asked: list[str] = []

    def xrevrange(self, name: str, count: int | None = None) -> list:
        self.asked.append(name)
        if self.raises is not None:
            raise self.raises
        return self.entries.get(name, [])


def entry(payload: Any) -> list:
    return [(b"1-0", {b"measurement": json.dumps(payload).encode()})]


def test_reads_the_newest_measurement() -> None:
    client = FakeRedis({"vpn": entry({"connected": True})})
    assert stream.read_measurement(client, "vpn") == {"connected": True}


def test_no_client_is_not_an_error() -> None:
    # config.py passes None when Redis was unreachable at startup; the bar still renders.
    assert stream.read_measurement(None, "vpn") is None


@pytest.mark.parametrize(
    ("name", "client"),
    [
        ("empty stream", FakeRedis({"vpn": []})),
        ("absent stream", FakeRedis({})),
        ("server unreachable", FakeRedis(raises=redis.exceptions.ConnectionError("down"))),
        ("field missing", FakeRedis({"vpn": [(b"1-0", {})]})),
        ("payload not json", FakeRedis({"vpn": [(b"1-0", {b"measurement": b"{not json"})]})),
        ("payload not utf-8", FakeRedis({"vpn": [(b"1-0", {b"measurement": b"\xff\xfe"})]})),
    ],
)
def test_every_survivable_failure_returns_none(name: str, client: FakeRedis) -> None:
    # None, never an exception: one escaping poll() stops qtile rescheduling that cell for
    # the rest of the session, and says so in a single log line.
    assert stream.read_measurement(client, "vpn") is None, name


@pytest.mark.parametrize("payload", [[], "a string", 3, None])
def test_a_payload_that_is_not_an_object_returns_none(payload: Any) -> None:
    assert stream.read_measurement(FakeRedis({"vpn": entry(payload)}), "vpn") is None


# One cell, one read per poll: a stream that answers nothing is not retried under another name.
def test_a_missing_stream_costs_one_read() -> None:
    client = FakeRedis({})
    assert stream.read_measurement(client, "vpn") is None
    assert client.asked == ["vpn"]


class FakeHistory:
    """A stream as ``xrange`` reads it: entries after an id, a page at a time."""

    def __init__(self, entries: list[tuple[bytes, dict]], fails_after: int | None = None) -> None:
        self.entries = entries
        self.fails_after = fails_after
        self.calls = 0

    def xrange(self, name: str, min: str = "-", max: str = "+", count: int | None = None) -> list:
        self.calls += 1
        if self.fails_after is not None and self.calls > self.fails_after:
            raise redis.exceptions.TimeoutError("slow")
        after = min[1:].encode() if min.startswith("(") else None
        ids = [entry_id for entry_id, _fields in self.entries]
        rest = self.entries[ids.index(after) + 1 :] if after else self.entries
        return rest[:count]


def recorded(count: int) -> list[tuple[bytes, dict]]:
    return [(f"{1000 + i}-0".encode(), {b"measurement": json.dumps({"n": i}).encode()}) for i in range(count)]


# A record of months is tens of thousands of entries; asked for in one answer it did not
# arrive within the timeout, and asked for again each minute it never arrived at all.
def test_a_long_record_is_read_a_page_at_a_time_and_in_order() -> None:
    measurements, last = stream.read_after(FakeHistory(recorded(7)), "portfolio", page=3)

    assert [measurement["n"] for _written, measurement in measurements] == list(range(7))
    assert [written for written, _measurement in measurements] == [1000 + i for i in range(7)]
    assert last == "1006-0"


def test_the_next_read_brings_only_what_was_added() -> None:
    history = FakeHistory(recorded(5))
    _measurements, last = stream.read_after(history, "portfolio")
    history.entries += [(b"2000-0", {b"measurement": b'{"n": 99}'})]

    assert stream.read_after(history, "portfolio", last) == ([(2000, {"n": 99})], "2000-0")
    assert stream.read_after(history, "portfolio", "2000-0") == ([], "2000-0")


# A server that stops answering halfway must not cost what was already read, nor raise:
# the widget is a program with nobody to restart it.
def test_a_read_that_fails_halfway_keeps_what_it_had_and_says_where_it_got_to() -> None:
    history = FakeHistory(recorded(7), fails_after=1)

    measurements, last = stream.read_after(history, "portfolio", page=3)

    assert len(measurements) == 3
    assert last == "1002-0"


# One entry that is not a measurement must be passed over, and not read again every time.
def test_an_entry_that_is_not_a_measurement_is_skipped_and_counted_as_read() -> None:
    entries = [*recorded(1), (b"1500-0", {b"measurement": b"{not json"}), (b"1600-0", {})]

    assert stream.read_after(FakeHistory(entries), "portfolio") == ([(1000, {"n": 0})], "1600-0")
