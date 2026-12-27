"""The commit gate's own checks. Nothing else tests the thing that tests everything.

The link check exists because a bulk replacement across ninety-five files tore a sentence in
half and left `](../nuunamnir/README.md)` with no opening bracket, pointing at a directory
the same commit deleted. It sat in the tree through a green gate, and an ordinary link
checker would have passed it too: with the bracket gone it is not a link, so there is nothing
to resolve.
"""

import datetime
import pathlib
import subprocess
import sys

import gendocs
import pytest
from conftest import environment_without_git


@pytest.fixture
def docs(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    monkeypatch.setattr(gendocs, "REPO_ROOT", tmp_path)
    return tmp_path


def test_a_resolving_link_is_not_reported(docs: pathlib.Path) -> None:
    (docs / "target.md").write_text("# Target\n")
    (docs / "index.md").write_text("See [the target](target.md).\n")
    assert gendocs.broken_documentation_links() == []


def test_a_dead_link_is_reported(docs: pathlib.Path) -> None:
    (docs / "index.md").write_text("See [the target](gone.md).\n")
    assert gendocs.broken_documentation_links() == ["index.md — gone.md"]


def test_a_link_that_lost_its_bracket_is_reported(docs: pathlib.Path) -> None:
    """The regression: not a broken link, damaged text, and reported by nothing else."""
    (docs / "target.md").write_text("# Target\n")
    (docs / "index.md").write_text("the theme this repository ships../target.md](target.md)\n")
    assert gendocs.broken_documentation_links() == [
        "index.md:1 — a link lost its opening bracket"
    ]


def test_an_anchor_is_checked_as_far_as_the_file(docs: pathlib.Path) -> None:
    (docs / "notes.md").write_text("# Notes\n")
    (docs / "index.md").write_text("[a](notes.md#palette-design) [b](gone.md#x)\n")
    assert gendocs.broken_documentation_links() == ["index.md — gone.md#x"]


def test_a_bare_anchor_needs_no_file(docs: pathlib.Path) -> None:
    (docs / "index.md").write_text("[back to the top](#top)\n")
    assert gendocs.broken_documentation_links() == []


def test_external_links_are_not_fetched(docs: pathlib.Path) -> None:
    """Reachability is somebody else's uptime, not a property of this commit."""
    (docs / "index.md").write_text(
        "[a](https://example.invalid/x) [b](http://x) [c](mailto:x@y.z)\n"
    )
    assert gendocs.broken_documentation_links() == []


def test_an_image_has_to_resolve_too(docs: pathlib.Path) -> None:
    (docs / "index.md").write_text("![preview](preview/light.png)\n")
    assert gendocs.broken_documentation_links() == ["index.md — preview/light.png"]


def test_links_in_subdirectories_resolve_from_their_own_file(docs: pathlib.Path) -> None:
    (docs / "notes.md").write_text("# Notes\n")
    nested = docs / "palettes" / "default"
    nested.mkdir(parents=True)
    (nested / "README.md").write_text("[up](../../notes.md) [sideways](../../missing.md)\n")
    assert gendocs.broken_documentation_links() == [
        "palettes/default/README.md — ../../missing.md"
    ]


def test_unmaintained_directories_are_skipped(docs: pathlib.Path) -> None:
    cache = docs / ".pytest_cache"
    cache.mkdir()
    (cache / "README.md").write_text("[dead](nowhere.md)\n")
    assert gendocs.broken_documentation_links() == []


@pytest.mark.parametrize("build_directory", ["src", "pkg"])
def test_makepkg_build_documentation_is_not_maintained(
    docs: pathlib.Path, build_directory: str,
) -> None:
    recipe = docs / "configuration" / "lock" / "pam"
    generated = recipe / build_directory / "upstream"
    generated.mkdir(parents=True)
    (recipe / "PKGBUILD").write_text("pkgname=xsecurelock-pam-feedback\n")
    (generated / "README.md").write_text("[upstream](not-shipped.md)\n")
    (recipe / "README.md").write_text("[ours](missing.md)\n")
    assert gendocs.broken_documentation_links() == ["configuration/lock/pam/README.md — missing.md"]


def test_source_directories_without_a_pkgbuild_are_still_checked(docs: pathlib.Path) -> None:
    source = docs / "src"
    source.mkdir()
    (source / "README.md").write_text("[ours](missing.md)\n")
    assert gendocs.broken_documentation_links() == ["src/README.md — missing.md"]


def test_the_real_documentation_has_no_broken_links() -> None:
    """The check, against the tree it guards."""
    assert gendocs.broken_documentation_links() == []


# ------------------------------------------------- documentation past its verification date

TODAY = datetime.date(2026, 8, 30)


def test_a_recent_claim_is_not_reported(docs: pathlib.Path) -> None:
    (docs / "guide.md").write_text("> Last verified 2026-08-01 on Arch ISO 2026.08.01\n")
    assert gendocs.stale_verification_markers(TODAY) == []


def test_a_claim_past_the_interval_is_reported(docs: pathlib.Path) -> None:
    """docs/os-build.md's real date when this check was written: 106 days, one quarter past."""
    (docs / "guide.md").write_text("> Last verified 2026-05-16 on Arch ISO 2026.04.01\n")
    reported = gendocs.stale_verification_markers(TODAY)
    assert reported == ["guide.md — last verified 2026-05-16, 106 days ago"]


def test_the_boundary_is_not_reported(docs: pathlib.Path) -> None:
    edge = TODAY - gendocs.VERIFICATION_INTERVAL
    (docs / "guide.md").write_text(f"> Last verified {edge} on something\n")
    assert gendocs.stale_verification_markers(TODAY) == []


def test_a_document_without_a_claim_is_not_reported(docs: pathlib.Path) -> None:
    (docs / "notes.md").write_text("# Notes\n\nNothing is claimed here.\n")
    assert gendocs.stale_verification_markers(TODAY) == []


def test_an_unreadable_date_is_reported_rather_than_skipped(docs: pathlib.Path) -> None:
    """A marker that cannot be parsed is the one most likely to be quietly wrong."""
    (docs / "guide.md").write_text("> Last verified 2026-13-45 on something\n")
    assert gendocs.stale_verification_markers(TODAY) == [
        "guide.md — unreadable date '2026-13-45'"
    ]


def test_the_marker_is_only_recognised_as_a_blockquote(docs: pathlib.Path) -> None:
    """docs/style.md specifies the blockquote form; prose mentioning a date is not a claim."""
    (docs / "guide.md").write_text("We last verified 2020-01-01, roughly.\n")
    assert gendocs.stale_verification_markers(TODAY) == []


def test_staleness_is_a_warning_and_not_an_invariant() -> None:
    """Nobody can re-verify a bare-metal Arch install to satisfy a commit hook, and a gate
    that failed on a date would start refusing unrelated work overnight -- with editing the
    date as the only remedy, which teaches the marker to lie."""
    titles = [title for title, _, _ in gendocs.invariants()]
    assert not any("verified" in title.lower() for title in titles)


def test_the_gate_passes_while_the_real_documentation_is_stale() -> None:
    """End to end, against whatever the tree actually holds."""
    if not gendocs.stale_verification_markers():
        pytest.skip("nothing in the tree is past its verification date")
    result = subprocess.run(
        [sys.executable, "helper/gendocs.py", "--check"],
        cwd=gendocs.REPO_ROOT, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0
    assert "verification date" in result.stderr


# ------------------------------------------------ the generators run without an install
#
# `gendocs.py` had never run on a clone the installer had not touched. `list_keybindings` read
# `configuration/tmux/tmux.conf` and the drift report read four more patcher outputs -- all
# gitignored, so all absent, so `read_text()` raised and took the whole script, and the
# pre-commit hook with it. A contributor's first commit failed on a repository they had only
# cloned to edit.
#
# Asserted by doing it rather than by reading the source. A scan for
# `"configuration/..."` literals passes with the bug present, because
# `list_keybindings` builds its paths one path component at a time and the pattern matches
# none of them. Copying the tracked files out and running the real script cannot be fooled
# that way.


def _git(directory: pathlib.Path, *arguments: str) -> str:
    """What git prints, asked in ``directory`` about the repository found there and no other."""
    return subprocess.run(
        ["git", *arguments], cwd=directory, capture_output=True, text=True, check=True,
        env={**environment_without_git(),
             "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"},
    ).stdout


def _tracked_checkout(destination: pathlib.Path) -> pathlib.Path:
    """The working tree's *tracked* files only -- a fresh clone of this state."""
    listing = _git(gendocs.REPO_ROOT, "ls-files", "-z").split("\0")
    for name in filter(None, listing):
        source = gendocs.REPO_ROOT / name
        if not source.is_file():          # a gitignored path git still lists, or a dead symlink
            continue
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())

    # It has to be a repository, not just a directory of files: `list_dependencies` and
    # `utils.tracked_bundles` both ask git what this repository ships, so without an index they
    # see nothing and every recorded package looks unused. An index is enough; no commit needed.
    _git(destination, "init", "-q")
    _git(destination, "add", "-A")
    return destination


@pytest.mark.slow
def test_gendocs_runs_on_a_checkout_the_installer_has_never_touched(
    tmp_path: pathlib.Path,
) -> None:
    checkout = _tracked_checkout(tmp_path / "clone")
    # The property under test, stated as a precondition so the test cannot pass by accident.
    assert not (checkout / "configuration/tmux/tmux.conf").exists(), (
        "tmux.conf is generated output; if it is tracked, this test proves nothing"
    )

    result = subprocess.run(
        [sys.executable, "helper/gendocs.py", "--check"],
        cwd=checkout, capture_output=True, text=True, check=False,
        # The generators ask git what the copy tracks, and have to be told about the copy.
        env=environment_without_git(),
    )
    assert "Traceback" not in result.stderr, (
        f"a generator raised with no generated files present:\n{result.stderr}"
    )
    assert "FileNotFoundError" not in result.stderr, result.stderr
    assert result.returncode == 0, (
        f"the blocks a fresh clone generates differ from the committed ones, so they depend on "
        f"this machine:\n{result.stdout}{result.stderr}"
    )


# A push from a linked worktree runs the tests with `GIT_DIR` naming that worktree's
# directory inside the repository pushed from, and a commit adds `GIT_INDEX_FILE`. The copy
# was made by a git that inherited both: `git init` in the temporary directory wrote
# `core.bare = true` into the configuration every worktree of the real repository shares, and
# `git add -A` replaced the real worktree's index with the copy's. The repository below
# stands in for the real one, and is compared file by file.


def _files(directory: pathlib.Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*")) if path.is_file()
    }


@pytest.mark.parametrize(
    "exported",
    [
        pytest.param(("GIT_DIR",), id="pre-push"),
        pytest.param(("GIT_DIR", "GIT_INDEX_FILE"), id="pre-commit"),
        # Not from a hook: `git --work-tree`, or an alias that runs the tests.
        pytest.param(("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"), id="work-tree-named"),
    ],
)
def test_the_copy_is_a_repository_of_its_own_when_git_names_another(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, exported: tuple[str, ...],
) -> None:
    main, linked = tmp_path / "main", tmp_path / "linked"
    main.mkdir()
    (main / "tracked.md").write_text("# Tracked\n")
    for command in (
        ["init", "--quiet", "--initial-branch", "main"],
        ["add", "tracked.md"],
        ["-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "--quiet", "-m", "one"],
        ["worktree", "add", "--quiet", "-b", "linked", str(linked)],
    ):
        _git(main, *command)
    (linked / "untracked.md").write_text("# Untracked\n")
    before = _files(main)

    # As git exports them to a hook run from the linked worktree, which is where the tests
    # run from and so what they copy.
    worktree_directory = main / ".git" / "worktrees" / "linked"
    values = {
        "GIT_DIR": str(worktree_directory),
        "GIT_INDEX_FILE": str(worktree_directory / "index"),
        "GIT_WORK_TREE": str(linked),
    }
    for variable in exported:
        monkeypatch.setenv(variable, values[variable])
    monkeypatch.setattr(gendocs, "REPO_ROOT", linked)

    checkout = _tracked_checkout(tmp_path / "clone")

    after = _files(main)
    assert sorted(name for name in before.keys() | after.keys()
                  if before.get(name) != after.get(name)) == []
    assert (checkout / ".git").is_dir()
    assert _git(checkout, "ls-files").split() == ["tracked.md"]
