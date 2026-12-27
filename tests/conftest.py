"""Make the repository's own modules importable.

Nothing here is a package: qtile puts ``configuration/qtile`` on ``sys.path`` at startup and
the helpers run as scripts from ``helper/``. Tests import them the same way rather than
inventing a packaging layout that production never uses.
"""

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

for path in (REPO_ROOT, REPO_ROOT / "helper", REPO_ROOT / "configuration" / "qtile"):
    sys.path.insert(0, str(path))

import patch_configurations  # noqa: E402 -- importable only once the paths above are set


def environment_without_git() -> dict[str, str]:
    """The environment of the tests, without the variables that tell git where to work.

    For every git a test runs on a repository of its own. Git hands its hooks ``GIT_DIR``
    and ``GIT_INDEX_FILE``, absolute when the commit or push is made from a linked worktree,
    and the gates run the tests from those hooks. A git that inherits them works on the
    repository being committed to whatever directory it is started in: ``git init`` in a
    temporary directory then marks the real repository bare, and ``git add`` there replaces
    the real index.
    """
    return {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}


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
