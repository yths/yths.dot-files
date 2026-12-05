"""``setup.toml``: the one file a reader edits, and everything that reads it."""

import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import list_dependencies
import pytest
import utils


@pytest.fixture(scope="module")
def setup() -> dict:
    return utils.read_setup()


def test_setup_parses_and_has_the_sections_everything_reads(setup: dict) -> None:
    assert set(setup) >= {"desktop", "state", "credentials", "packages"}


def test_the_configured_theme_is_one_that_ships(setup: dict) -> None:
    # An unknown name here sends install.py to sys.exit on a fresh machine, after the user
    # has already waited for the package install.
    configured = setup["desktop"]["theme"]
    if not configured:
        return
    bundles = (Path(utils.REPOSITORY_ROOT) / "assets").glob("*/config.json")
    names = {json.loads(path.read_text())["name"] for path in bundles}
    assert configured in names, f"setup.toml names {configured!r}; bundles are {sorted(names)}"


def test_the_configured_state_matches_the_documented_schema(setup: dict) -> None:
    assert set(setup["state"]) == {"theme", "condition", "theme_mode", "audio_mode"}
    assert setup["state"]["theme"] in {"light", "dark"}
    assert setup["state"]["condition"] in {"normal", "urgent"}
    assert setup["state"]["theme_mode"] in {"automatic", "manual"}
    assert setup["state"]["audio_mode"] in {"automatic", "manual"}


def test_package_groups_hold_plain_strings(setup: dict) -> None:
    for group, names in setup["packages"].items():
        assert names, f"[packages] {group} is empty; delete it rather than leaving it"
        assert all(isinstance(name, str) and name for name in names), group


def test_no_package_is_listed_twice_across_groups(setup: dict) -> None:
    # bootstrap.sh de-duplicates, but a name in two groups means one of them is wrong about
    # what stops working without it.
    seen: dict[str, str] = {}
    for group, names in setup["packages"].items():
        for name in names:
            assert name not in seen, f"{name} is in both {seen[name]} and {group}"
            seen[name] = group


# The point of consolidating: a dependency added to the code has to reach a fresh machine.
def test_every_dependency_is_installed_by_the_bootstrap() -> None:
    assert list_dependencies.mismatches(list_dependencies.third_party_imports()) == []


def test_a_dependency_missing_from_setup_is_reported(tmp_path: Path) -> None:
    imports = {"toml": ["helper/patch_starship.py"]}
    package, _ = list_dependencies.ARCH_PACKAGES["toml"]
    installed = list_dependencies.installed_packages()
    assert package in installed, "precondition: the real setup.toml installs it"
    # Simulate it being dropped from setup.toml.
    original = list_dependencies.installed_packages
    list_dependencies.installed_packages = lambda: installed - {package}
    try:
        problems = list_dependencies.mismatches(imports)
    finally:
        list_dependencies.installed_packages = original
    assert any("never installs it" in problem for problem in problems)


def test_read_setup_accepts_an_explicit_path(tmp_path: Path) -> None:
    path = tmp_path / "setup.toml"
    path.write_text('[desktop]\ntheme = "x"\n')
    assert utils.read_setup(str(path))["desktop"]["theme"] == "x"


def test_the_development_group_is_not_needed_to_run_the_desktop(setup: dict) -> None:
    # bootstrap.sh installs it only with --dev; nothing in the running desktop imports it.
    recorded = {package for package, _ in list_dependencies.ARCH_PACKAGES.values()}
    assert not (set(setup["packages"]["development"]) & recorded)


def test_default_bootstrap_installs_vpn_and_editor(setup: dict) -> None:
    assert set(setup["packages"]["optional"]) >= {"nordvpn-bin", "visual-studio-code-bin"}


def test_the_linter_is_a_development_package(setup: dict) -> None:
    # Only the pre-commit gate runs ruff, so a machine that just runs the desktop needs none.
    assert "ruff" in setup["packages"]["development"]
    assert "ruff" not in setup["packages"]["optional"]


def test_the_backend_service_is_installed_by_its_own_installer() -> None:
    # bootstrap.sh copied the unit and the hook files and listed the service's packages
    # itself, a second copy of yths.backend-service's install that drifted from the first.
    script = (Path(utils.REPOSITORY_ROOT) / "bootstrap.sh").read_text()
    assert '"$backend_path/install.sh"' in script
    for duplicated in ("backend.service", "redis-updates.hook", "pacman_post_transaction.py"):
        assert duplicated not in script, f"bootstrap.sh still installs {duplicated} itself"


def test_the_bar_installs_its_own_redis_client(setup: dict) -> None:
    # Every cell reads Redis; that client is this repository's dependency, not the backend's.
    assert "python-redis" in setup["packages"]["python"]


@pytest.mark.parametrize(
    ("console_keymap", "x11_layout", "expected"),
    [("de", "", "sudo localectl set-keymap de\n"), ("de", "us", ""), ("", "", "")],
)
def test_bootstrap_derives_only_missing_x11_layouts(
    tmp_path: Path, console_keymap: str, x11_layout: str, expected: str,
) -> None:
    script = (Path(utils.REPOSITORY_ROOT) / "bootstrap.sh").read_text()
    start = script.index('console_keymap_to_convert="$(python')
    keyboard_setup = script[start:].split("# --- the packages this repository", 1)[0]
    busctl = tmp_path / "busctl"
    busctl.write_text(
        "#!/bin/sh\ncase \"$*\" in\n"
        f"*X11Layout) printf '%s\\n' '{json.dumps({'data': x11_layout})}' ;;\n"
        f"*VConsoleKeymap) printf '%s\\n' '{json.dumps({'data': console_keymap})}' ;;\n"
        "*) exit 1 ;;\nesac\n"
    )
    busctl.chmod(0o755)
    probe = 'set -euo pipefail\nsay() { :; }\nrun() { printf "%s\\n" "$*"; }\n' + keyboard_setup
    result = subprocess.run(
        ["bash", "-c", probe], capture_output=True, text=True, check=True,
        env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
    )
    assert result.stdout == expected


def test_bootstrap_reads_the_same_file() -> None:
    script = (Path(utils.REPOSITORY_ROOT) / "bootstrap.sh").read_text()
    assert "setup.toml" in script, "the script must not carry a package list of its own"
    for group in ("core", "boot", "python", "optional"):
        assert group in script, f"bootstrap.sh installs no {group} group"


@pytest.mark.parametrize(
    ("bundle_name", "expected"), [("Autumn Theme", "autumn-theme"), ("default", "dot-files-default")],
)
@pytest.mark.parametrize("should_repair", [False, True])
def test_bootstrap_verifies_the_configured_plymouth_theme(
    tmp_path: Path, bundle_name: str, expected: str, should_repair: bool,
) -> None:
    script = (Path(utils.REPOSITORY_ROOT) / "bootstrap.sh").read_text()
    start = script.index('        expected_plymouth_theme="$(python')
    end = script.index("\n        fi\n    fi\nelse\n", start) + len("\n        fi")
    theme_check = script[start:end]
    config_directory = tmp_path / ".config"
    config_directory.mkdir()
    (config_directory / "config.json").write_text(json.dumps({"name": bundle_name}))
    theme_file = tmp_path / "plymouth-theme"
    theme_file.write_text("bgrt\n" if should_repair else f"{expected}\n")
    repair_log = tmp_path / "repairs"
    probe = textwrap.dedent("""
        set -euo pipefail
        REPOSITORY_PATH="$1"
        HOME="$2"
        theme_file="$3"
        repair_log="$4"
        plymouth-set-default-theme() { cat "$theme_file"; }
        say() { :; }
        run() {
            printf '%s\\n' "$*" >> "$repair_log"
            printf '%s\\n' "$expected_plymouth_theme" > "$theme_file"
        }
    """) + theme_check + '\nprintf "finished\\n"\n'
    result = subprocess.run(
        ["bash", "-c", probe, "_", utils.REPOSITORY_ROOT, str(tmp_path),
         str(theme_file), str(repair_log)],
        capture_output=True, text=True, check=True,
    )
    assert result.stdout == "finished\n"
    assert theme_file.read_text().strip() == expected
    assert repair_log.exists() is should_repair
    if should_repair:
        assert "helper/patch_plymouth.py" in repair_log.read_text()


@pytest.mark.parametrize(
    ("mode", "development", "expected_stdout", "expected_stderr"),
    [
        # The backend's installer is run with the bootstrap's own flags passed through.
        ("install", False, "installer \n", ""),
        ("install", True, "installer --dev\n", ""),
        ("dry-run", True, "installer --dry-run --dev\n", ""),
        # A failure costs the bar its metrics, not the rest of the bootstrap.
        ("failure", False, "installer \n", "did not install"),
        # A clone older than its installer is reported rather than half-installed by hand.
        ("missing", False, "", "No install.sh"),
        ("missing-dry-run", False, "would run:", ""),
    ],
)
def test_bootstrap_runs_the_backend_installer(
    tmp_path: Path, mode: str, development: bool, expected_stdout: str, expected_stderr: str,
) -> None:
    script = (Path(utils.REPOSITORY_ROOT) / "bootstrap.sh").read_text()
    block = "backend_flags=()" + script.split("backend_flags=()", 1)[1].split("# --- the dot files", 1)[0]
    if not mode.startswith("missing"):
        installer = tmp_path / "install.sh"
        status = 1 if mode == "failure" else 0
        installer.write_text(f'#!/bin/sh\nprintf "installer %s\\n" "$*"\nexit {status}\n')
        installer.chmod(0o755)
    probe = textwrap.dedent("""
        set -euo pipefail
        backend_path="$1"
        dry_run="$2"
        development="$3"
        say() { :; }
    """) + block + '\nprintf "finished\\n"\n'
    result = subprocess.run(
        ["bash", "-c", probe, "_", str(tmp_path),
         str(mode.endswith("dry-run")).lower(), str(development).lower()],
        capture_output=True, text=True, check=True,
    )
    assert result.stdout.endswith("finished\n")
    assert expected_stdout in result.stdout.removesuffix("finished\n")
    assert expected_stderr in result.stderr
    if not expected_stderr:
        assert result.stderr == ""


def test_bootstrap_installs_pipewire_packages(setup: dict) -> None:
    assert set(setup["packages"]["core"]) >= {
        "pipewire", "pipewire-audio", "pipewire-pulse", "wireplumber", "libpulse",
    }


@pytest.mark.parametrize("failed_command", ["", "systemctl", "pactl"])
def test_bootstrap_enables_and_checks_pipewire(failed_command: str) -> None:
    script = (Path(utils.REPOSITORY_ROOT) / "bootstrap.sh").read_text()
    audio_setup = script.split('say "Enabling PipeWire audio"', 1)[1].split(
        "# --- the services the bar reads from", 1,
    )[0]
    probe = textwrap.dedent("""
        set -euo pipefail
        failed_command="$1"
        run() { printf '%s\\n' "$*"; [[ "$1" != "$failed_command" ]]; }
    """) + audio_setup + '\nprintf "finished\\n"\n'
    result = subprocess.run(
        ["bash", "-c", probe, "_", failed_command],
        capture_output=True, text=True, check=True,
    )
    assert result.stdout.splitlines() == [
        "systemctl --user enable --now pipewire.socket pipewire-pulse.socket wireplumber.service",
        "pactl info",
        "finished",
    ]
    assert bool(result.stderr) == bool(failed_command)


def test_every_recorded_import_resolves_here() -> None:
    # The development machine has the packages, so the preflight bootstrap.sh runs before
    # install.py has nothing to report; what this checks is that the check itself is sound.
    assert list_dependencies.missing_imports() == []


def test_a_missing_import_is_named_with_its_package(monkeypatch: pytest.MonkeyPatch) -> None:
    real = list_dependencies.importlib.util.find_spec
    monkeypatch.setattr(
        list_dependencies.importlib.util, "find_spec",
        lambda name, *a: None if name == "cairo" else real(name, *a),
    )
    assert list_dependencies.missing_imports() == [("cairo", "python-cairo")]


def test_a_missing_dependency_is_not_reported_as_a_missing_patcher() -> None:
    # The orchestrator once had an import guard for running as a script, and with cairo
    # absent it failed on its first name -- "No module named 'patch_dunst'" -- leaving the
    # dependency that was actually missing two tracebacks up.
    probe = textwrap.dedent(f"""
        import builtins, sys
        sys.path.insert(0, {str(Path(utils.REPOSITORY_ROOT) / 'helper')!r})
        real = builtins.__import__
        def fake(name, *args, **kwargs):
            if name == "cairo":
                raise ModuleNotFoundError("No module named 'cairo'", name="cairo")
            return real(name, *args, **kwargs)
        builtins.__import__ = fake
        try:
            import patch_configurations
        except ModuleNotFoundError as error:
            print(error.name)
    """)
    result = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=False,
    )
    assert result.stdout.strip() == "cairo", result.stderr


# packages/<pkgname>/PKGBUILD: the directory name is the contract bootstrap.sh relies on.
def test_each_repository_package_is_named_for_what_it_builds() -> None:
    directories = list_dependencies.repository_packages()
    assert directories, "packages/ holds nothing; the bootstrap loop would be dead code"
    if shutil.which("bash") is None:
        pytest.skip("bash is needed to evaluate a PKGBUILD")
    for name in directories:
        pkgbuild = Path(utils.REPOSITORY_ROOT) / "packages" / name / "PKGBUILD"
        declared = subprocess.run(
            ["bash", "-c", 'source "$1" && printf %s "$pkgname"', "_", str(pkgbuild)],
            capture_output=True, text=True, check=True,
        ).stdout
        assert declared == name, f"packages/{name}/ builds {declared!r}"


def test_a_repository_package_is_in_no_setup_group(setup: dict) -> None:
    # Listed in both, yay would try the broken AUR build first and fail the bootstrap there.
    listed = {name for group in setup["packages"].values() for name in group}
    assert not (listed & list_dependencies.repository_packages())


def test_the_colour_package_carries_its_hidden_dependency() -> None:
    pkgbuild = (
        Path(utils.REPOSITORY_ROOT) / "packages" / "python-colour-science" / "PKGBUILD"
    ).read_text()
    depends = next(line for line in pkgbuild.splitlines() if line.startswith("depends="))
    assert "openimageio" in depends
    assert "not test_write_spectral_image_Fichet2021" in pkgbuild


# A package name nobody has typed into pacman is only ever found on the fresh machine. This
# ran there as "No AUR package found for python-pycairo", which the eye slides past.
@pytest.mark.network
def test_every_package_name_resolves_in_the_repositories_or_the_aur(setup: dict) -> None:
    if shutil.which("pacman") is None or shutil.which("yay") is None:
        pytest.skip("needs pacman and yay to ask")
    if subprocess.run(["yay", "-Si", "yay"], capture_output=True, check=False).returncode:
        pytest.skip("the AUR is not reachable from here")
    names = {setup["desktop"]["fallback_font_package"]}
    names |= {name for group in setup["packages"].values() for name in group}
    names |= {package for package, _ in list_dependencies.ARCH_PACKAGES.values()}
    names -= list_dependencies.repository_packages()
    in_repositories = subprocess.run(
        ["pacman", "-Si", *sorted(names)], capture_output=True, text=True, check=False,
    ).stderr
    unknown = {
        name for name in names
        if f"package '{name}' was not found" in in_repositories
        and subprocess.run(["yay", "-Si", name], capture_output=True, check=False).returncode
    }
    assert not unknown, f"not in the repositories or the AUR: {sorted(unknown)}"
