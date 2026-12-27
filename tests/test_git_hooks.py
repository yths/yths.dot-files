"""The git hooks installed for every repository: what the one there is takes out of a commit
message, and that installing it makes git run it.

The hook is shell and awk, so it is run as git runs it, on a message in a file. The
installer is run against a home directory of its own, with a git of its own: nothing here
reads or writes the configuration of whoever runs the tests.
"""

import os
import subprocess
from pathlib import Path

import git_hooks
import pytest
import utils
from conftest import environment_without_git

HOOK = Path(utils.REPOSITORY_ROOT) / "configuration" / "git" / "hooks" / "strip-ai-coauthor"

MESSAGE = "fix(qtile): a thing\n\nWhy it is right.\n"


def strip(tmp_path: Path, message: str) -> str:
    """``message`` after the hook has been run on it."""
    path = tmp_path / "COMMIT_EDITMSG"
    path.write_text(message)
    subprocess.run([str(HOOK), str(path)], check=True)
    return path.read_text()


@pytest.mark.parametrize(
    "trailer",
    [
        "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>",
        "Co-authored-by: Claude Opus 4.8 (1M context) <noreply@anthropic.com>",
        "Co-authored-by: GitHub Copilot <copilot@github.com>",
        # The account number in front of a GitHub no-reply address is not part of who it is.
        "Co-authored-by: Copilot <175728472+Copilot@users.noreply.github.com>",
        "Co-authored-by: Cursor <cursoragent@cursor.com>",
        "Co-authored-by: Codex <noreply@openai.com>",
        "CO-AUTHORED-BY: aider (gpt-5) <aider@aider.chat>",
        # In no list by address: a tool's name on an address nobody reads.
        "Co-authored-by: Windsurf <noreply@windsurf.com>",
    ],
)
def test_an_ai_tool_is_taken_out_and_the_message_ends_where_it_did(
    tmp_path: Path, trailer: str
) -> None:
    assert strip(tmp_path, f"{MESSAGE}\n{trailer}\n") == MESSAGE


@pytest.mark.parametrize(
    "trailer",
    [
        "Co-authored-by: Alice Smith <alice@example.com>",
        # A name is not enough: these are people, and the hook would have dropped their
        # credit from every commit they helped with.
        "Co-authored-by: Claude Monet <claude@monet.fr>",
        "Co-authored-by: Devin Smith <1234+devin@users.noreply.github.com>",
        "Co-authored-by: Cody Jules <cody.jules@anthropic.com>",
        "Signed-off-by: Claude <noreply@anthropic.com>",
    ],
)
def test_a_person_stays(tmp_path: Path, trailer: str) -> None:
    message = f"{MESSAGE}\n{trailer}\n"
    assert strip(tmp_path, message) == message


def test_only_the_tool_goes_from_a_block_of_trailers(tmp_path: Path) -> None:
    kept = "Signed-off-by: A <a@example.com>\nCo-authored-by: B <b@example.com>\n"
    message = f"{MESSAGE}\n{kept}Co-Authored-By: Claude <noreply@anthropic.com>\n"
    assert strip(tmp_path, message) == f"{MESSAGE}\n{kept}"


# A message that quotes the trailer, as the one introducing this hook does, lost the
# quotation; and under `git commit -v` the diff below the scissors line is not the message.
def test_a_quoted_trailer_and_the_diff_under_the_scissors_are_left_alone(tmp_path: Path) -> None:
    trailer = "Co-Authored-By: Claude <noreply@anthropic.com>"
    scissors = "# ------------------------ >8 ------------------------"
    kept = f"fix: x\n\nIt removes this:\n\n    {trailer}\n"
    rest = f"# Please enter the commit message.\n{scissors}\n {trailer}\n\n+added\n"
    assert strip(tmp_path, f"{kept}\n{trailer}\n{rest}") == f"{kept}\n{rest}"


# A hook that fails refuses the commit, and this one is in every repository.
@pytest.mark.parametrize("arguments", [[], ["/nonexistent/COMMIT_EDITMSG"]])
def test_it_never_refuses_a_commit(arguments: list[str]) -> None:
    assert subprocess.run([str(HOOK), *arguments], check=False).returncode == 0


# ------------------------------------------------------------------------- the installer


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home directory git reads its configuration from, and nothing of the real one.

    Every ``GIT_*`` variable goes too, for the reason ``environment_without_git`` gives: a
    commit made in a temporary repository would otherwise land in the one being committed to.
    """
    kept = environment_without_git()
    for variable in os.environ:
        if variable not in kept or variable == "XDG_CONFIG_HOME":
            monkeypatch.delenv(variable)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):
        subprocess.run(["git", "config", "--global", key, value], check=True)
    return tmp_path


def commit(repository: Path, *arguments: str) -> str:
    """The message of a commit made in ``repository`` with a tool's trailer on it."""
    message = f"{MESSAGE}\nCo-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>\n"
    subprocess.run(
        ["git", "commit", "--quiet", "--allow-empty", "-m", message, *arguments],
        cwd=repository, check=True, capture_output=True,
    )
    log = subprocess.run(
        ["git", "log", "-1", "--format=%B"],
        cwd=repository, check=True, capture_output=True, text=True,
    )
    return log.stdout.rstrip("\n") + "\n"


def test_installed_it_runs_beside_a_repositorys_own_hooks_and_past_no_verify(home: Path) -> None:
    assert git_hooks.install()
    assert (home / ".config/git/hooks/strip-ai-coauthor").resolve() == HOOK

    repository = home / "repository"
    repository.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=repository, check=True)
    # As this repository is set up: with core.hooksPath of its own, which is what a hook
    # installed through the global core.hooksPath never ran in.
    hooks = repository / "hooks"
    hooks.mkdir()
    (hooks / "commit-msg").write_text("#!/bin/sh\ntouch own-hook-ran\n")
    (hooks / "commit-msg").chmod(0o755)
    subprocess.run(["git", "config", "core.hooksPath", "hooks"], cwd=repository, check=True)

    assert commit(repository) == MESSAGE
    assert (repository / "own-hook-ran").exists()
    # --no-verify is how a commit is made past the pre-commit gate, and it skips commit-msg.
    assert commit(repository, "--no-verify") == MESSAGE


# `event` is a key with several values. Added to on every run, the hook ran once more per
# event for each time the installer had been run.
def test_installing_twice_registers_it_once(home: Path) -> None:
    assert git_hooks.install()
    assert git_hooks.install()
    events = subprocess.run(
        ["git", "config", "--global", "--get-all", "hook.strip-ai-coauthor.event"],
        check=True, capture_output=True, text=True,
    )
    assert events.stdout.split() == list(git_hooks.HOOKS["strip-ai-coauthor"])


def test_every_hook_that_ships_is_registered_and_executable() -> None:
    shipped = {path.name for path in HOOK.parent.iterdir()}
    assert shipped == set(git_hooks.HOOKS)
    assert all(os.access(HOOK.parent / name, os.X_OK) for name in shipped)
