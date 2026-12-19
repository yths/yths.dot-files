"""Starting guarded session programs for LightDM and startx.

The guard is the whole of it. This runs from `startup_complete`, which fires on every qtile
start — and qtile restarts on each theme switch, twice a day, and again on a monitor hotplug.
Starting unconditionally would leave one more copy of every program behind each time.
"""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest
import shared.session
from shared.desktop_window import DesktopWidget
from utils import read_setup


class Recorder:
    """Stands in for subprocess, recording what would have been started."""

    def __init__(
        self, *, running: set[str] | None = None, missing: set[str] | None = None
    ) -> None:
        self.running = running or set()
        self.missing = missing or set()
        self.started: list[list[str]] = []
        self.configured: list[list[str]] = []

    def run(self, argv: list[str], **_: object) -> subprocess.CompletedProcess:
        if argv[0] == "xset":
            self.configured.append(argv)
            return subprocess.CompletedProcess(argv, 0)
        assert argv[:2] == ["pgrep", "-x"], argv
        return subprocess.CompletedProcess(argv, 0 if argv[2] in self.running else 1)

    def popen(self, argv: list[str], **_: object) -> None:
        if argv[0] in self.missing:
            raise OSError(2, "No such file or directory")
        self.started.append(argv)


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    made = Recorder()
    monkeypatch.setattr(shared.session.subprocess, "run", made.run)
    monkeypatch.setattr(shared.session.subprocess, "Popen", made.popen)
    return made


PROGRAMS = ((["some-daemon", "--flag"], "some-daemon"),)


def test_a_program_that_is_not_running_is_started(recorder: Recorder) -> None:
    assert shared.session.start_programs(PROGRAMS) == ["some-daemon"]
    assert recorder.started == [["some-daemon", "--flag"]]


def test_a_program_already_running_is_left_alone(recorder: Recorder) -> None:
    """The regression this guard exists for: a second copy per qtile restart."""
    recorder.running = {"some-daemon"}
    assert shared.session.start_programs(PROGRAMS) == []
    assert recorder.started == []


def test_restarting_qtile_repeatedly_starts_one_copy(recorder: Recorder) -> None:
    shared.session.start_programs(PROGRAMS)
    recorder.running = {"some-daemon"}          # it is running now
    for _ in range(5):
        shared.session.start_programs(PROGRAMS)
    assert recorder.started == [["some-daemon", "--flag"]]


def test_a_program_that_died_is_started_again(recorder: Recorder) -> None:
    recorder.running = {"some-daemon"}
    assert shared.session.start_programs(PROGRAMS) == []
    recorder.running = set()                     # it exited
    assert shared.session.start_programs(PROGRAMS) == ["some-daemon"]


def test_a_missing_program_does_not_take_the_session_down(recorder: Recorder) -> None:
    """This runs during startup. A missing status indicator must not stop the desktop."""
    recorder.missing = {"some-daemon"}
    assert shared.session.start_programs(PROGRAMS) == []


def test_one_missing_program_does_not_stop_the_others(recorder: Recorder) -> None:
    recorder.missing = {"absent"}
    programs = ((["absent"], "absent"), (["present"], "present"))
    assert shared.session.start_programs(programs) == ["present"]


def test_without_pgrep_the_program_is_started_rather_than_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Skipping would silently start nothing, which is the worse of the two failures."""
    def no_pgrep(*_: object, **__: object) -> None:
        raise OSError(2, "No such file or directory")
    monkeypatch.setattr(shared.session.subprocess, "run", no_pgrep)
    assert shared.session.is_running("anything") is False


def test_the_match_is_exact(recorder: Recorder) -> None:
    """`pgrep -x`, not a substring: a loose match finds an unrelated process and skips."""
    shared.session.is_running("some-daemon")
    # Recorder.run asserts the -x flag is present; reaching here is the assertion.


def test_the_session_starts_the_locker_and_bridge(recorder: Recorder) -> None:
    assert shared.session.start_programs() == ["xss-lock", "inhibit-bridge"]
    locker = recorder.started[0]
    assert locker[:3] == ["xss-lock", "--transfer-sleep-lock", "--"]
    assert Path(locker[3]).parts[-2:] == ("lock", "lock.sh")
    assert recorder.started[1] == ["inhibit-bridge"]
    assert recorder.configured == [
        ["xset", "s", "512", "512"], ["xset", "dpms", "512", "512", "1024"],
    ]


def test_a_running_locker_keeps_its_timers_on_reload(recorder: Recorder) -> None:
    recorder.running = {"xss-lock", "inhibit-bridge"}
    assert shared.session.start_programs() == []
    assert recorder.configured == []


def test_missing_xset_does_not_prevent_suspend_locking(
    recorder: Recorder, monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = recorder.run

    def missing_xset(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        if argv[0] == "xset":
            raise FileNotFoundError("xset")
        return run(argv, **kwargs)

    monkeypatch.setattr(shared.session.subprocess, "run", missing_xset)
    assert shared.session.start_programs() == ["xss-lock", "inhibit-bridge"]


def test_the_bridge_is_in_the_install_list() -> None:
    """qtile starting it is no use if bootstrap.sh never installed it."""
    assert "inhibit-bridge-git" in read_setup()["packages"]["core"]


WIDGETS = (("cpu", "--focus-above", "90"), ("body",))


def test_a_desktop_widget_is_started_as_a_module_from_the_qtile_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``desktop`` and ``shared`` resolve from that directory and from nowhere else."""
    started: list[tuple[list[str], str]] = []
    monkeypatch.setattr(shared.session, "is_running", lambda _process: False)
    monkeypatch.setattr(
        shared.session.subprocess, "Popen", lambda argv, cwd: started.append((argv, cwd))
    )

    assert shared.session.start_desktop_widgets(WIDGETS) == ["cpu", "body"]

    assert started[0][0][1:] == ["-m", "desktop.cpu", "--focus-above", "90"]
    assert started[1][0][1:] == ["-m", "desktop.body"]
    assert all((Path(directory) / "desktop" / "cpu.py").is_file() for _, directory in started)


def test_a_desktop_widget_already_running_is_left_alone(recorder: Recorder) -> None:
    """A widget outlives a restart of qtile, and a second copy draws a second window."""
    recorder.running = {shared.session.widget_process("cpu")}

    assert shared.session.start_desktop_widgets(WIDGETS) == ["body"]


def test_a_widget_is_looked_for_by_a_name_of_its_own() -> None:
    """Every widget is ``python -m ...``. Asked for by that name, the guard found the first
    Python program on the machine and started no widget at all; so a widget renames its
    process, and here one does, and is found by ``pgrep -x`` under the name the guard uses.
    """
    script = (
        "import os, subprocess, sys\n"
        "from shared.desktop_window import name_process\n"
        "name_process('cpu')\n"
        "print(subprocess.run(['pgrep', '-x', sys.argv[1]], capture_output=True, text=True).stdout)\n"
        "print(open('/proc/self/comm').read().strip(), os.getpid())\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, shared.session.widget_process("cpu")],
        cwd=shared.session.QTILE_DIRECTORY, capture_output=True, text=True, check=True,
    )
    *found, name, process = result.stdout.split()
    assert name == shared.session.widget_process("cpu")
    assert process in found, "pgrep -x did not find the process under that name"


def test_every_widget_qtile_starts_names_its_process_as_the_guard_expects() -> None:
    """The guard matches exactly. A widget that does not name itself, or names itself
    something else, is never found, and every restart of qtile starts one more copy. So is
    one whose name the kernel cuts."""
    for name, *_ in shared.session.DESKTOP_WIDGETS:
        module = importlib.import_module(f"desktop.{name}")
        named = [
            each for each in vars(module).values()
            if isinstance(each, type) and issubclass(each, DesktopWidget) and each.name == name
        ]
        assert named, f"desktop/{name}.py has no widget named {name!r}"
        assert callable(module.main)
        assert len(shared.session.widget_process(name)) <= shared.session.PROCESS_NAME_LENGTH
