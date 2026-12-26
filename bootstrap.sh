#!/usr/bin/env bash
# Install this desktop on a fresh Arch system, in one command.
#
#     ./bootstrap.sh                  from a clone
#     ./bootstrap.sh --dev            also install the development packages (ruff, pytest and
#                                     the test tools), for changing the repository
#     ./bootstrap.sh --dry-run        print what would happen and stop
#     ./bootstrap.sh --skip-system    leave the boot splash and login screen alone
#     ./bootstrap.sh --blacklist-nouveau
#                                     keep nouveau off a laptop's secondary NVIDIA GPU,
#                                     where it hangs the boot (configuration/hardware/)
#
# From a console on a machine that has nothing yet, it is the whole install: packages, the
# ones under packages/ that the AUR cannot build, the services, the configuration, the login
# screen. Reboot when it is done. It asks
# for the sudo password, and install.py asks once whether to collect credentials; that is all
# the typing. The boot splash wants two edits to files that decide whether the machine boots,
# so that one is left for later and said so at the end.
#
# Everything it installs comes from setup.toml. Edit that first if you want a different
# theme, fallback font, or package set; nothing needs editing here.
#
# Safe to re-run: yay skips what is present, and install.py backs up whatever it replaces.

set -euo pipefail

REPOSITORY_URL="https://github.com/yths/yths.dot-files.git"
BACKEND_URL="https://github.com/yths/yths.backend-service.git"
DEFAULT_CLONE_PATH="$HOME/repositories/yths.dot-files"

dry_run=false
development=false
system=true
blacklist_nouveau=false
for argument in "$@"; do
    case "$argument" in
        --dry-run) dry_run=true ;;
        --dev) development=true ;;
        --skip-system) system=false ;;
        --blacklist-nouveau) blacklist_nouveau=true ;;
        -h|--help) sed -n '2,23p' "$0" | sed 's/^# \?//'; exit 0 ;;
        *) printf 'unknown option: %s\n' "$argument" >&2; exit 2 ;;
    esac
done

say() { printf '\n\033[1m==> %s\033[0m\n' "$1"; }
run() { if $dry_run; then printf '    would run: %s\n' "$*"; else "$@"; fi; }

# --- refuse the machines this cannot work on, before changing anything -------------------
if [ "$(id -u)" -eq 0 ]; then
    printf 'Run this as your own user, not root. It installs into your home directory,\n' >&2
    printf 'and calls sudo only where a package or a system path needs it.\n' >&2
    exit 1
fi
if ! command -v pacman >/dev/null 2>&1; then
    printf 'This installs an Arch Linux desktop and needs pacman. See docs/os-build.md for\n' >&2
    printf 'getting to a bootable Arch system first.\n' >&2
    exit 1
fi

# --- locate the repository: the clone we are in, or one we make --------------------------
if [ -f "$(dirname "$(readlink -f "$0")")/setup.toml" ]; then
    REPOSITORY_PATH="$(dirname "$(readlink -f "$0")")"
    say "Using this clone: $REPOSITORY_PATH"
else
    REPOSITORY_PATH="${DOTFILES_REPOSITORY_PATH:-$DEFAULT_CLONE_PATH}"
    if [ -d "$REPOSITORY_PATH/.git" ]; then
        say "Updating $REPOSITORY_PATH"
        run git -C "$REPOSITORY_PATH" pull --ff-only
    else
        say "Cloning into $REPOSITORY_PATH"
        run mkdir -p "$(dirname "$REPOSITORY_PATH")"
        run git clone "$REPOSITORY_URL" "$REPOSITORY_PATH"
    fi
fi

# --- the AUR helper, which some of the packages need -------------------------------------
if ! command -v yay >/dev/null 2>&1; then
    say "Installing yay"
    run sudo pacman -S --needed --noconfirm git base-devel
    build_directory="$(mktemp -d)"
    run git clone https://aur.archlinux.org/yay.git "$build_directory/yay"
    if ! $dry_run; then (cd "$build_directory/yay" && makepkg -si --noconfirm); fi
    run rm -rf "$build_directory"
fi

# --- packages, read from setup.toml so this script holds no list of its own --------------
# The fallback font goes in with them: it has to be on the machine before the theme's own
# font is attempted below, so that attempt failing leaves a desktop that still renders.
groups="core boot python optional"
$development && groups="$groups development"
packages="$(python - "$REPOSITORY_PATH/setup.toml" $groups <<'PYEOF'
import sys, tomllib
with open(sys.argv[1], "rb") as handle:
    setup = tomllib.load(handle)
names = [setup["desktop"]["fallback_font_package"]]
names += [name for group in sys.argv[2:] for name in setup["packages"].get(group, [])]
print(" ".join(dict.fromkeys(names)))
PYEOF
)"
say "Installing $(printf '%s' "$packages" | wc -w) packages"
if ! $development; then
    printf '    %s\n' "Leaving out the development packages (ruff, pytest, test tools)." \
        "Re-run with --dev to include them, or see CONTRIBUTING.md once installed."
fi
# shellcheck disable=SC2086 -- the list is deliberately word-split into arguments.
run yay -S --needed --noconfirm $packages

console_keymap_to_convert="$(python - <<'PYEOF'
import json, subprocess

def locale_property(name):
    result = subprocess.run(
        ["busctl", "--json=short", "get-property", "org.freedesktop.locale1",
         "/org/freedesktop/locale1", "org.freedesktop.locale1", name],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)["data"]

if not locale_property("X11Layout"):
    print(locale_property("VConsoleKeymap"))
PYEOF
)"
if [[ -n "$console_keymap_to_convert" ]]; then
    say "Configuring X11 from the OS console keymap: $console_keymap_to_convert"
    run sudo localectl set-keymap "$console_keymap_to_convert"
fi

# --- the packages this repository builds itself ---------------------------------------------
# packages/<pkgname>/PKGBUILD, one directory per package whose AUR build is broken: nody-greeter
# (the electron rebuild step and npm's script allow-list) and python-colour-science (a test that
# fails against current openimageio, and openimageio itself left out of depends). Each is the
# AUR PKGBUILD with the fix applied; the header of each says what. Built in a scratch directory
# so makepkg's src/ and pkg/ never land in the clone, with -s for the make dependencies, and
# skipped once installed -- nody-greeter is minutes of npm. Before the import check below,
# because python-colour-science is one of the imports it checks.
for package_directory in "$REPOSITORY_PATH"/packages/*/; do
    package_name="$(basename "$package_directory")"
    if pacman -Q "$package_name" >/dev/null 2>&1; then
        continue
    fi
    say "Building $package_name from packages/$package_name"
    build_directory="$(mktemp -d)"
    run cp -R "$package_directory." "$build_directory"
    if ! $dry_run; then (cd "$build_directory" && makepkg -si --needed --noconfirm); fi
    run rm -rf "$build_directory"
done

# --- is this python the one those packages landed in? -------------------------------------
# install.py imports cairo, PIL, numpy and the rest through the helpers, and a missing one
# surfaced as an ImportError from inside the orchestrator with the real cause two tracebacks
# up. A virtualenv or pyenv shim on PATH, or a yay run that was interrupted, are the ways the
# packages above end up somewhere other than where `python` looks.
say "Checking that $(command -v python) can import what was just installed"
if ! run python "$REPOSITORY_PATH/helper/list_dependencies.py" --missing; then
    printf '\n%s\n' "The packages are installed, but not for this python. Make sure \`python\` is" >&2
    printf '%s\n' "/usr/bin/python (deactivate any virtualenv), or install the ones named above." >&2
    exit 1
fi

# --- the theme's font, which the theme decides and this machine may not be able to get -----
# helper/fonts.py reads the configured theme's bundle and says which package provides its
# family; nothing when setup.toml leaves the theme to the prompt, or the family is one it has
# no package for. A failure here is reported and not fatal: install.py sees the family is
# missing and writes the fallback into the configuration instead.
theme_font="$(python "$REPOSITORY_PATH/helper/fonts.py" --package 2>/dev/null || true)"
if [ -n "$theme_font" ]; then
    say "Installing the theme's font: $theme_font"
    run yay -S --needed --noconfirm "$theme_font" \
        || printf 'Could not install %s; the desktop falls back to the font in setup.toml.\n' "$theme_font" >&2
fi

# --- nouveau, only when asked: whether it breaks the boot depends on the GPU ---------------
# On a laptop whose NVIDIA chip only renders (an MX150 in a ThinkPad T480), nouveau's probe in
# the initramfs hangs for a minute and then oopses, and typing the LUKS password inside that
# minute stalls the boot behind it -- after a full battery drain, for good. The modconf hook
# copies /etc/modprobe.d into the initramfs, so the rebuild is what keeps it out of early boot.
if $blacklist_nouveau; then
    say "Blacklisting nouveau and rebuilding the initramfs"
    run sudo install -m 0644 "$REPOSITORY_PATH/configuration/hardware/modprobe/blacklist-nouveau.conf" \
        /etc/modprobe.d/blacklist-nouveau.conf
    run sudo mkinitcpio -P
fi

say "Enabling PipeWire audio"
run systemctl --user enable --now pipewire.socket pipewire-pulse.socket wireplumber.service \
    || printf 'Could not enable PipeWire audio; retry from a logged-in user session.\n' >&2
run pactl info \
    || printf 'Could not contact the audio server; check PipeWire after logging in.\n' >&2

# --- the services the bar reads from -------------------------------------------------------
# valkey is the store and yths.backend-service, its own repository, is what writes into it.
# Its ./install.sh installs both, the service's packages, its credentials and its pacman hook,
# from that repository's setup.toml, so none of it is repeated here. It runs now so the bar
# has numbers at the first login; a failure costs the bar its metrics and nothing else, hence
# not fatal. It asks for the credentials the backend needs first, and install.py below only
# for what is still missing.
backend_path="$(dirname "$REPOSITORY_PATH")/yths.backend-service"
if [ -d "$backend_path/.git" ]; then
    say "Updating the backend service in $backend_path"
    run git -C "$backend_path" pull --ff-only || true
else
    say "Cloning the backend service into $backend_path"
    run git clone "$BACKEND_URL" "$backend_path" || true
fi
backend_flags=()
$dry_run && backend_flags+=(--dry-run)
$development && backend_flags+=(--dev)
if [ -x "$backend_path/install.sh" ]; then
    say "Installing the backend service with its own installer"
    "$backend_path/install.sh" "${backend_flags[@]}" \
        || printf 'The backend service did not install; the bar runs without its metrics.\n' >&2
elif $dry_run; then
    printf '    would run: %s/install.sh %s\n' "$backend_path" "${backend_flags[*]}"
else
    printf 'No install.sh in %s; update that clone. The bar runs without its metrics.\n' "$backend_path" >&2
fi

# --- the dot files, and with --system the two that write outside $HOME ---------------------
# install.py --system asks for root once, before it changes anything, and installs the login
# screen and boot splash last: everything before them is reversible by re-running, while they
# change how the machine boots and logs in. The login screen installer also points LightDM at
# nody-greeter and enables the service -- enabled, not started, so this console stays yours
# until the reboot. --skip-system leaves all of it.
if $system; then
    say "Installing the configuration, the login screen and the boot splash"
    run python "$REPOSITORY_PATH/install.py" --system
    if ! $dry_run; then
        expected_plymouth_theme="$(python - "$REPOSITORY_PATH" "$HOME/.config/config.json" <<'PYEOF'
import json, sys
sys.path.insert(0, sys.argv[1] + "/helper")
from patch_plymouth import plymouth_theme_name
with open(sys.argv[2], encoding="utf-8") as handle:
    print(plymouth_theme_name(json.load(handle)))
PYEOF
)"
        active_plymouth_theme="$(plymouth-set-default-theme)"
        if [[ "$active_plymouth_theme" != "$expected_plymouth_theme" ]]; then
            say "Correcting the default Plymouth theme to $expected_plymouth_theme"
            run python "$REPOSITORY_PATH/helper/patch_plymouth.py" --install --rebuild
            active_plymouth_theme="$(plymouth-set-default-theme)"
        fi
        if [[ "$active_plymouth_theme" != "$expected_plymouth_theme" ]]; then
            printf 'Plymouth still selects %s, expected %s.\n' \
                "$active_plymouth_theme" "$expected_plymouth_theme" >&2
            exit 1
        fi
    fi
else
    say "Installing the configuration (--skip-system: no login screen or boot splash)"
    run python "$REPOSITORY_PATH/install.py"
fi

say "Done"
cat <<'EOF'
    Reboot into the login screen, or `startx` from here to look first.

    Left for later, from the desktop -- none of it is needed to log in:
      - the boot splash: add `plymouth` to HOOKS in /etc/mkinitcpio.conf and `splash` to the
        kernel command line, then `python install.py --migrate --system`
      - lock-screen failure messages and clean redrawing:
        `python helper/patch_lock.py --install-pam` (optional package; asks for sudo)
      - display calibration, credentials, a different theme: docs/install.md
EOF
if ! $development; then
    cat <<'EOF'

    To change this repository, install the development packages (ruff, pytest, the test
    tools). From the clone, without re-running the bootstrap:
      yay -S --needed $(python -c 'import tomllib; print(" ".join(tomllib.load(open("setup.toml", "rb"))["packages"]["development"]))')
    See CONTRIBUTING.md.
EOF
fi
