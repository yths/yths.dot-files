"""The hooks of ``config.py``, loaded and reloaded the way qtile does it.

What the hooks do is in ``shared/`` and tested there. What only ``config.py`` can get wrong
is the wiring, and what only a reload can show is whether anything a hook started is still
whole after it: qtile reloads its configuration on every change of monitors, by running
each module under the configuration again and then ``config.py`` in the namespace it had.
Two defects of one month were there. The idle guard kept its timeout in a class the reload
emptied, and the session stopped locking itself after the first hotplug.

``config.py`` reads ``~/.config/config.json`` and asks for a qtile, so it runs in a process
of its own, with a home of its own and a qtile that only records what it is asked.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import palette_tokens

ROOT = Path(__file__).resolve().parent.parent

#: Runs in the other process. ``xset`` and ``busctl`` are answered there and never run: the
#: guard would otherwise read, and could reset, the idle counter of the desktop in use.
SCRIPT = """
import subprocess
import sys
import types

import libqtile
import libqtile.hook
from libqtile.confreader import Config


class FakeQtile:
    core = types.SimpleNamespace(name="x11")

    def __init__(self):
        self.later = []
        self.screens = []
        self.groups_map = {}

    def call_later(self, delay, func, *args):
        self.later.append((delay, func, args))


timeout = [512]
real_run = subprocess.run


def run(argv, **options):
    if argv[0] == "busctl":
        return subprocess.CompletedProcess(argv, 1, "", "")
    if argv[0] != "xset":
        return real_run(argv, **options)
    if argv[1] == "q":
        return subprocess.CompletedProcess(argv, 0, f"  timeout:  {timeout[0]}    cycle:  512", "")
    if argv[1] == "s" and argv[2].isdigit():
        timeout[0] = int(argv[2])
    return subprocess.CompletedProcess(argv, 0, "", "")


subprocess.run = run
qtile = FakeQtile()
libqtile.init(qtile)
loader = Config(sys.argv[1])
loader.load()
import config
import shared.idle_guard
import shared.monitors
import shared.screens

# A change of monitors: the events of one hotplug reach the handler, and one look follows.
for _ in range(3):
    libqtile.hook.fire("screen_change", None)
(delay, look, arguments), = qtile.later
assert (delay, arguments) == (config.SCREEN_SETTLE_SECONDS, (qtile,)), (delay, arguments)
assert look == config.screen_changes.apply
changes = config.screen_changes
assert changes.changed is shared.monitors.refresh
assert changes.attempts == config.SCREEN_RELOAD_ATTEMPTS
assert changes.layout() == (int(sys.argv[2]), len(config.subscript_characters))

# The idle guard: started once, with the timeout the session has.
qtile.later.clear()
config.start_idle_guard()
(delay, look, arguments), = qtile.later
assert (delay, arguments) == (shared.idle_guard.CHECK_SECONDS, (qtile, 512)), (delay, arguments)

# The reload a change of monitors makes. Then something sets the timeout to 0, and the
# look that was arranged before the reload runs.
loader.load()
assert config.screen_changes is not changes, "the reload did not run config.py again"
timeout[0] = 0
qtile.later.clear()
look(*arguments)
assert timeout[0] == 512, "the guard lost its timeout in the reload"
(delay, again, arguments), = qtile.later
assert again is shared.idle_guard.watch, "the next look is not the reloaded module's"
assert arguments == (qtile, 512)

# And the handler the reload subscribed is the only one: one hotplug, one look.
qtile.later.clear()
libqtile.hook.fire("screen_change", None)
assert [look for _, look, _ in qtile.later] == [config.screen_changes.apply]
"""


def _home(tmp_path: Path, monitors: int) -> Path:
    """A home whose ``config.json`` is the tracked bundle's, with ``monitors`` monitors."""
    configuration = json.loads((ROOT / "assets/default/config.json").read_text(encoding="utf-8"))
    configuration["monitors"] = {
        str(index): {"scaling_factor": 1, "is_primary": index == 0} for index in range(monitors)
    }
    configuration["palette"] = {
        configuration["state"]["theme"]: dict.fromkeys(palette_tokens.TOKENS, "#111111")
    }
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "config.json").write_text(json.dumps(configuration), encoding="utf-8")
    return tmp_path


def test_the_hooks_are_wired_and_what_they_started_survives_a_reload(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(ROOT / "configuration/qtile/config.py"), "2"],
        env=os.environ | {"HOME": str(_home(tmp_path, 2)), "PYTHONPATH": str(ROOT / "configuration/qtile")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
