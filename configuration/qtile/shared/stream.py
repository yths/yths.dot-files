"""Shared Redis stream access for the qtile bar cells.

Every cell in the bar reads the newest entry of one Redis stream, whose single
``measurement`` field holds a UTF-8 JSON object. This module owns that read so the cells do
not each carry their own transcription of it. A widget on the desktop reads a stream's
past as well, and opens its own connection, being a program of its own.
"""

import json
import os
from collections.abc import Callable
from typing import Any, Protocol

import redis
import redis.exceptions


class Client(Protocol):
    """What a stream is read through: the one call this module makes of ``redis.Redis``."""

    def xrevrange(self, name: str, /, *, count: int | None = None) -> Any: ...


class History(Protocol):
    """What a stream's past is read through: ``redis.Redis.xrange``."""

    def xrange(self, name: str, /, min: str = "-", max: str = "+", count: int | None = None) -> Any: ...


#: Everything a malformed entry, an absent stream or an unreachable server can raise.
#: ``json.JSONDecodeError`` subclasses ``ValueError`` and is listed for the reader's benefit.
STREAM_ERRORS = (
    IndexError,
    KeyError,
    AttributeError,
    TypeError,
    ValueError,
    UnicodeDecodeError,
    json.JSONDecodeError,
    redis.exceptions.RedisError,
)


def _read_one(r: Client, stream: str) -> dict[str, Any] | None:
    """The newest ``measurement`` object from exactly ``stream``, or ``None``."""
    try:
        entries: Any = r.xrevrange(stream, count=1)
        _entry_id, fields = entries[-1]
        measurement = json.loads(fields[b"measurement"].decode("utf-8"))
    except STREAM_ERRORS:
        return None
    return measurement if isinstance(measurement, dict) else None


def read_measurement(r: Client | None, stream: str) -> dict[str, Any] | None:
    """Return the newest ``measurement`` object from ``stream``, or ``None``.

    ``None`` covers every failure a cell should survive: no client, an unreachable server,
    an empty stream, a missing field, or a payload that is not a JSON object. Callers render
    an empty string rather than raising — an exception escaping ``poll()`` stops qtile
    rescheduling that cell for the rest of the session.
    """
    if r is None:
        return None
    return _read_one(r, stream)


def read_latest(
    r: Client | None,
    stream: str,
    accept: Callable[[dict[str, Any]], bool],
    scan: int = 48,
) -> dict[str, Any] | None:
    """The newest ``measurement`` in ``stream`` that ``accept`` takes, or ``None``.

    For a stream where the newest entry may be one to skip -- a location looked up through
    the VPN is the exit server's -- and an older one is still the right answer. Looks at the
    newest ``scan`` entries, newest first; the location stream, at one entry an hour, keeps
    two days of VPN use within that. Fails like ``read_measurement``: ``None``, never raises.
    """
    if r is None:
        return None
    try:
        entries: Any = r.xrevrange(stream, count=scan)
    except redis.exceptions.RedisError:
        return None
    for _entry_id, fields in entries:
        try:
            measurement = json.loads(fields[b"measurement"].decode("utf-8"))
        except STREAM_ERRORS:
            continue
        if isinstance(measurement, dict) and accept(measurement):
            return measurement
    return None


def connect(timeout: float = 5.0) -> redis.Redis:
    """A client for the backend's Redis, from the same ``BACKEND_REDIS_*`` ``config.py`` reads.

    For a program outside qtile; a bar cell is handed the client ``config.py`` made. Nothing
    is connected here: an unreachable server shows at the first read, as a read that failed.
    """
    return redis.Redis(
        host=os.environ.get("BACKEND_REDIS_HOST", "localhost"),
        port=int(os.environ.get("BACKEND_REDIS_PORT", "6379")),
        db=int(os.environ.get("BACKEND_REDIS_DB", "1")),
        socket_connect_timeout=timeout,
        socket_timeout=timeout,
    )


def read_after(
    r: History, stream: str, after: str | None = None, page: int = 2000
) -> tuple[list[tuple[int, dict[str, Any]]], str | None]:
    """Every ``measurement`` in ``stream`` newer than entry ``after``, oldest first.

    Each comes with the time its entry was written, in milliseconds since the epoch.
    The second result is the id of the last entry looked at, to pass as ``after`` the next
    time, so a long record is read once and then only added to. An entry that is not a
    measurement is skipped, and still counts as looked at.

    Never raises. A server that stops answering ends the read where it got to, and the next
    one carries on from there.
    """
    measurements: list[tuple[int, dict[str, Any]]] = []
    while True:
        try:
            entries: Any = r.xrange(stream, min=f"({after}" if after else "-", max="+", count=page)
        except redis.exceptions.RedisError:
            return measurements, after
        for entry_id, fields in entries:
            try:
                after = entry_id.decode("ascii")
                written = int(after.partition("-")[0])
                measurement = json.loads(fields[b"measurement"].decode("utf-8"))
            except STREAM_ERRORS:
                continue
            if isinstance(measurement, dict):
                measurements.append((written, measurement))
        if len(entries) < page:
            return measurements, after
