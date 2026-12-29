"""Have qtile read the monitors X knows of, without X asking every monitor again.

qtile lists its screens with the RandR request ``GetScreenResources``, at every start, every
reload and every change of screens. X answers that one by reading each monitor anew over its
cable. ``GetScreenResourcesCurrent`` gives the same answer from what X already has, and X
reads a monitor by itself when one is plugged in.

It matters behind a dock: on eridu seven such readings in three seconds preceded a crash of
it, and each crash is a change of screens that has qtile ask again.
"""

from typing import Any

import xcffib.randr


def install() -> None:
    """Send ``GetScreenResourcesCurrent`` wherever ``GetScreenResources`` is asked for."""
    # The checker does not allow a method to be assigned to on the class it reads.
    extension: Any = xcffib.randr.randrExtension
    extension.GetScreenResources = extension.GetScreenResourcesCurrent
