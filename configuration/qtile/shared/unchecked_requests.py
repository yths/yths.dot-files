"""Answer the ``<Request>Unchecked`` names that xcffib 1.11 stopped answering and qtile calls.

xcffib sends a request checked or unchecked, and a request with no reply is unchecked
unless asked otherwise: ``UnmapWindow(window)`` already is. Up to 1.10 every extension also
answered ``UnmapWindowUnchecked`` and any other ``<Request>Unchecked``, through a
``__getattr__`` that passed ``is_checked=False`` to the request of that name. 1.11 writes
the ``Checked`` variants out and has no ``__getattr__``, so the name is gone.

qtile 0.37.1 unmaps a window by that name, and unmapping is how it hides one. With 1.11
every hide raises ``AttributeError``: moving a window to another group fails, and a
restart, which hides the windows of every group not on a screen as it takes them over,
raises out of ``load_config`` and takes the X session with it.

``restore`` puts the ``__getattr__`` back, for the ``Unchecked`` names only. The
configuration calls it as it is loaded, which is before qtile looks at a window, on a start
and on a reload alike. On an xcffib that still answers, it does nothing.
"""

import functools
from typing import Any

import xcffib


def unchecked(extension: Any, name: str) -> Any:
    """``extension``'s request ``name`` without its ``Unchecked``, to be sent unchecked."""
    if not name.endswith("Unchecked"):
        raise AttributeError(f"{type(extension).__name__!r} object has no attribute {name!r}")
    request = getattr(extension, name[: -len("Unchecked")])
    return functools.partial(request, is_checked=False)


def restore() -> bool:
    """Have every xcffib extension answer ``<Request>Unchecked``. True if none did."""
    if "__getattr__" in vars(xcffib.Extension):
        return False
    # The checker reads xcffib's source, where the class has no such method to assign to.
    extension: Any = xcffib.Extension
    extension.__getattr__ = unchecked
    return True
