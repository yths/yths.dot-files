"""Install the git hooks that run in every repository on this machine.

Links each hook under ``configuration/git/hooks/`` into ``~/.config/git/hooks/`` and names
it in the user's git configuration, as a ``[hook "<name>"]`` section with the events it
runs on. ``install.py`` does this on a plain install; on a machine that is already
installed, run it on its own::

    python helper/git_hooks.py

Named in the configuration, and not put in a directory that ``core.hooksPath`` points every
repository at: that setting is one directory for all hooks, so a global one takes each
repository's own ``.git/hooks`` away, and a repository that sets its own -- this one does,
for its gates -- never looks at the global one. A hook the configuration names runs beside
whatever the repository has.

Safe to run again: the links are re-pointed and the section is rewritten, not added to.
See configuration/git/README.md for what the hooks do and how to switch one off.
"""

import os
import shutil
import subprocess
import sys

from utils import REPOSITORY_ROOT, install_link, logger

#: Every hook under ``configuration/git/hooks/``, and the events git runs it on.
#:
#: strip-ai-coauthor is on two. commit-msg sees the message as it will be committed, after
#: an editor; ``--no-verify`` skips it, and that is how a commit past this repository's gate
#: is made. prepare-commit-msg is never skipped, and sees the whole of a message given with
#: ``-m`` or ``-F``, which is how a tool gives one.
HOOKS = {
    "strip-ai-coauthor": ("prepare-commit-msg", "commit-msg"),
}

#: Where the hooks are linked. Written to the configuration with the tilde in it -- git runs
#: the command through a shell, which expands it -- so the setting names no home directory
#: and no clone, and survives either being moved.
INSTALLED = "~/.config/git/hooks"


def _git(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *arguments], capture_output=True, text=True, check=False)


def register(name: str, events: tuple[str, ...]) -> str | None:
    """Name one hook in the user's git configuration. Returns what went wrong, if anything.

    ``event`` holds several values, so the first replaces whatever was there and the rest
    are added: run twice, the section is the same as run once.
    """
    key = f"hook.{name}"
    writes = [
        ("--global", f"{key}.command", f"{INSTALLED}/{name}"),
        ("--global", "--replace-all", f"{key}.event", events[0]),
        *(("--global", "--add", f"{key}.event", event) for event in events[1:]),
    ]
    for arguments in writes:
        result = _git("config", *arguments)
        if result.returncode != 0:
            return result.stderr.strip() or f"git config {' '.join(arguments)} failed"

    # Asked of git rather than assumed: a git from before hooks could be named in the
    # configuration stores the section without complaint and never runs it.
    for event in events:
        if name not in _git("hook", "list", event).stdout.split():
            version = _git("--version").stdout.strip()
            return f"{version} does not run a hook named in its configuration; update git"
    return None


def install() -> bool:
    """Link every hook into place and register it. False if any is not going to run."""
    if shutil.which("git") is None:
        logger.info("git is not installed, so there are no hooks to install.")
        return False
    installed = True
    for name, events in HOOKS.items():
        source = os.path.join(REPOSITORY_ROOT, "configuration", "git", "hooks", name)
        install_link(source, os.path.join(os.path.expanduser(INSTALLED), name))
        problem = register(name, events)
        if problem:
            logger.warning(f"The git hook {name} is not installed: {problem}.")
            installed = False
        else:
            logger.info(f"Installed the git hook {name}, on {' and '.join(events)}.")
    return installed


def main() -> int:
    return 0 if install() else 1


if __name__ == "__main__":
    sys.exit(main())
