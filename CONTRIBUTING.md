# Contributing

Everything needed to make a change to this repository and have it accepted by its own
checks.

## Setup

The development packages are the `development` group in [setup.toml](setup.toml): `ruff`,
`ty` and `python-pytest` for the gate, `base-devel` and `bubblewrap` for the lock screen's PAM
test, and `xorg-server-xvfb` for taking the README's screenshots. A plain `./bootstrap.sh` leaves them out and says so. `--dev` also passes `--dev` to
the backend service's installer, which installs that repository's own development packages
and arms its gate.

On a new machine, install them with the rest:

```bash
./bootstrap.sh --dev
```

On a machine that already runs the desktop, install the group on its own from the clone,
without re-running the bootstrap, then arm the gate:

```bash
yay -S --needed $(python -c 'import tomllib; print(" ".join(tomllib.load(open("setup.toml", "rb"))["packages"]["development"]))')
helper/hooks/enable
```

`helper/hooks/enable` arms the pre-commit gate for your clone. Git keeps hook configuration
out of version control on purpose — cloning a repository must never run code its author
chose — so a fresh clone starts with the gate off and nothing says so. `install.py` runs
this for you; a clone made only to edit needs the command.

## The Gate

Four checks run on every commit and refuse it if any fails:

```bash
ruff check .                              # lint, and that every function is annotated
ty check                                  # that the annotations hold
pytest -m 'not slow and not network'      # the pure logic; see tests/README.md
python helper/gendocs.py                  # regenerate the marker blocks in the docs
python helper/gendocs.py --check          # ...or just fail if they are stale
```

A push runs plain `pytest`: every test, including the few marked `slow` or `network` that a
commit leaves out so that it takes seconds.

`gendocs.py` does more than regenerate: it refuses to run while a structural rule is
broken — a non-widget under `configuration/qtile/widgets/`, a module named in
`docs/dependencies.md` that does not resolve, an import with no Arch package recorded. The
error names the offending file and what to do about it. It also warns, without refusing,
about what a commit cannot fix from where it stands: a procedure past its verification
date, and README screenshots taken from a palette that has since changed.

Both run against the working tree rather than the staged snapshot, because qtile loads its
configuration live from this tree: a clean tree is the property worth defending, not a clean
diff. `git commit --no-verify` bypasses them for one commit.

This is a git hook rather than a CI workflow by choice. The working copy *is* the running
desktop, so the moment worth catching a broken tree is before the commit, on the machine —
not minutes later in a hosted runner. It also keeps the checks runnable with nothing but a
clone and `ruff`.

`ty` checks the tests as well. Where qtile types something as optional that is set by the
time the code runs, say so with a `cast`; an `Any` is for the boundaries where the type
really is unknown — JSON, and a mixin's next class. Code that a test hands a stand-in says
what it needs of the real thing as a `Protocol`, as `shared/stream.py` does of a redis
client, so the stand-in is checked against that; a `Mock` or a `SimpleNamespace` is held in
a variable typed `Any`.

Lint and type-check configuration lives in `pyproject.toml`, which holds tool configuration
and nothing else. Prefer fixing a finding to suppressing it; where a rule genuinely cannot be satisfied,
add a per-file entry under `[tool.ruff.lint.per-file-ignores]` with the reason, rather than
an inline `# noqa`.

## Commits

[Conventional Commits](https://www.conventionalcommits.org): `type(scope): summary`, where
the scope is the component touched.

```
fix(qtile/audio): reopen the stream after a device disappears
refactor(helper): one module per patched application
docs: one word for the palette
```

Explain in the body why the change is right, not what the diff already shows.

That is also where a change's history belongs. A comment may say why the code is the way it
is — present tense, aimed at the reader who would otherwise undo it — but not when or how it
got that way. Git holds the chronology and cannot go stale; a docstring retelling it can, and
a module that narrates its own past grows a paragraph per fix. The same story told in a
docstring, a tracker entry and a commit message is one story with two copies to maintain.

## Where the Conventions Live

Each component documents its own, next to the code it governs:

| Adding a… | Read |
|---|---|
| qtile widget | [configuration/qtile/widgets/README.md](configuration/qtile/widgets/README.md) |
| per-app patcher | [helper/README.md](helper/README.md) |
| document | [docs/style.md](docs/style.md) |
| screenshot | [docs/tips.md](docs/tips.md#retake-the-screenshots) |
