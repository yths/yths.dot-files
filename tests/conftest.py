"""Make the repository's own modules importable.

Nothing here is a package: qtile puts ``configuration/qtile`` on ``sys.path`` at startup and
the helpers run as scripts from ``helper/``. Tests import them the same way rather than
inventing a packaging layout that production never uses.
"""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

for path in (REPO_ROOT, REPO_ROOT / "helper", REPO_ROOT / "configuration" / "qtile"):
    sys.path.insert(0, str(path))

import patch_configurations  # noqa: E402 -- importable only once the paths above are set


@pytest.fixture(autouse=True)
def no_reload_of_the_running_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test away from the programs of the session it runs in.

    ``reload_applications`` kills dunst, signals kitty, btop and qutebrowser and restarts
    qtile -- by name, so a redirected ``HOME`` does not contain it. A migration ends with it,
    and a test that migrates into a temporary directory therefore reloaded the desktop of
    whoever ran the tests, at every commit. A test that wants to see the call replaces this
    with a recorder of its own.
    """
    monkeypatch.setattr(patch_configurations, "reload_applications", lambda _configuration: None)


#: The reload itself, for the test that exercises it with every command it runs replaced.
reload_applications = patch_configurations.reload_applications
