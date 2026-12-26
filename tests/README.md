# Tests

The pure logic: functions that take values and return values, with no X server, no Redis, no
sound card and no filesystem beyond a temporary directory. That is most of what this
repository gets wrong, and all of what can be checked without a running desktop. Nothing
here may reach the desktop it runs on: `conftest.py` replaces the one function that reloads
the running programs, for every test.

```bash
pytest                    # from the repository root
pytest tests/test_state.py -v
```

`helper/hooks/pre-commit` runs them alongside `ruff`, `ty` and `gendocs.py`, so a commit that
breaks one is refused. It leaves out the tests marked `slow` (seconds each) and `network`
(asks a package repository); `helper/hooks/pre-push` runs every one. Mark a new test that
way when it belongs there:

```python
@pytest.mark.slow
def test_the_whole_document_is_the_same_on_a_second_run() -> None: ...
```

## What Is Covered

Mostly one file per module under test, named for it; a few are named for what they hold together
instead (`test_patchers`, `test_migrate`, `test_setup`). Every test here guards a defect that actually
occurred — the glyph ramp that skipped a block, the state key rename that would have
silently stopped the theme switch, the monitor average that divided by zero and truncated
`~/.Xresources` on the way. The comment above each names the failure it prevents, because a
test whose purpose is not obvious gets deleted the first time it is inconvenient.

## What Is Not

Anything needing a running desktop: a widget drawn in a real bar, qtile's hooks in
`config.py`, the programs actually reloading. The patchers' file output, the installer's
links and plymouth's images are covered, each into a temporary home directory.

Taking the README's screenshots is not run here either — it starts a desktop. What
`test_tour.py` holds to account is everything around the capture: that each image is the
one captured and small enough to serve, and that the staged session cannot reach the real
one.

The lock renderer is checked separately by the
[feedback package](../configuration/lock/pam/PKGBUILD), not by pytest. `makepkg` runs
pixel-comparison tests in Xvfb with Xft and core fonts: old password or lockout text must
not survive a transition or dialog closure, even without background repainting. These
checks do not run the real locker or authenticate against PAM.
