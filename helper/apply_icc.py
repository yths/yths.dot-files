"""Apply, inspect and import display colour profiles.

Reads ``configuration/hardware/icc/displays.json`` and hands each connected display its
profile through ``dispwin``. A profile belongs to a monitor, so the file maps the monitor's
own name, read from its EDID, to a profile: whichever machine and whichever output it is
plugged into, it is found. ``hosts`` in the same file is for a display that cannot be named
that way, as hostname to ``{output or dispwin index: profile}``.

Called from ``~/.xinitrc`` at session start, which is why nothing here is fatal: an
uncalibrated display is a worse picture, never a broken session, so every failure path
exits 0.
"""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys

REPOSITORY_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
ICC_SOURCE_DIRECTORY = os.path.join(REPOSITORY_ROOT, "configuration", "hardware", "icc")
DISPLAYS_FILE = os.path.join(ICC_SOURCE_DIRECTORY, "displays.json")
#: What install.py links to the directory above, and what ~/.xinitrc loads the profiles from.
ICC_INSTALLED_DIRECTORY = os.path.expanduser(os.path.join("~", ".config", "icc"))
#: Create this to run uncalibrated without editing anything tracked.
DISABLED_SENTINEL = os.path.join(ICC_INSTALLED_DIRECTORY, "disabled")

#: `dispwin -d ?` prints e.g. "    1 = 'Monitor 1, Output HDMI-1 at 3840, 0, ...'".
DISPLAY_LINE = re.compile(r"^\s*(?P<index>\d+) = '[^,]*, Output (?P<output>[^ ]+) ")
#: An output's first line in `xrandr --prop`, and a line of the EDID that follows it.
OUTPUT_LINE = re.compile(r"^(?P<output>\S+) (?:connected|disconnected)")
EDID_LINE = re.compile(r"^\s+(?P<hex>[0-9a-f]{32,})$")
#: Where an EDID's four descriptors start, how long each is, and the tag of the one holding
#: the monitor's name.
EDID_DESCRIPTORS, EDID_DESCRIPTOR_SIZE, EDID_NAME_TAG = (54, 72, 90, 108), 18, 0xFC
#: A profile name is a bare filesystem-safe token; it becomes "<name>.icc".
CANONICAL_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def canonicalise(name: str) -> str:
    """Lowercase, hyphen-separated, no extension — the one filename shape used here."""
    stem = os.path.basename(name)
    for suffix in (".icc", ".icm"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
    stem = re.sub(r"[^A-Za-z0-9]+", "-", stem).strip("-").lower()
    return re.sub(r"-{2,}", "-", stem)


def read_displays() -> dict[str, dict]:
    """``{"monitors": {identity: profile}, "hosts": {hostname: {key: profile}}}``."""
    try:
        with open(DISPLAYS_FILE, encoding="utf-8") as handle:
            mapping = json.load(handle)
    except (OSError, ValueError):
        mapping = {}
    if not isinstance(mapping, dict):
        mapping = {}
    return {
        section: mapping[section] if isinstance(mapping.get(section), dict) else {}
        for section in ("monitors", "hosts")
    }


def detect_displays() -> list[tuple[str, str]]:
    """Return ``(index, output)`` for every display dispwin can see, in its own order."""
    try:
        result = subprocess.run(
            ["dispwin", "-d", "?"], capture_output=True, text=True, check=False
        )
    except OSError:
        return []
    found = []
    for line in (result.stdout + result.stderr).splitlines():
        match = DISPLAY_LINE.match(line)
        if match:
            found.append((match.group("index"), match.group("output")))
    return found


def edid_identity(edid: bytes) -> str:
    """What a monitor calls itself: its model name, or its maker and product code.

    The name is the one the monitor shows in its own menu (``U28D590``). A laptop panel
    usually carries none, and is known by the three letters of its maker and its product
    code instead (``LGD0521``). ``""`` for something that is not an EDID.
    """
    if len(edid) < 128:
        return ""
    for start in EDID_DESCRIPTORS:
        descriptor = edid[start : start + EDID_DESCRIPTOR_SIZE]
        if descriptor[:3] == b"\0\0\0" and descriptor[3] == EDID_NAME_TAG:
            name = descriptor[5:].split(b"\n")[0].decode("ascii", "replace").strip()
            if name:
                return name
    packed = int.from_bytes(edid[8:10], "big")
    maker = "".join(chr(((packed >> shift) & 0x1F) + 64) for shift in (10, 5, 0))
    return f"{maker}{int.from_bytes(edid[10:12], 'little'):04X}"


def parse_identities(listing: str) -> dict[str, str]:
    """``{output: identity}`` from the text of ``xrandr --prop``."""
    edids: dict[str, str] = {}
    output = ""
    for line in listing.splitlines():
        heading = OUTPUT_LINE.match(line)
        if heading:
            output = heading.group("output")
            continue
        row = EDID_LINE.match(line)
        if row and output:
            edids[output] = edids.get(output, "") + row.group("hex")
    identities = {output: edid_identity(bytes.fromhex(edid)) for output, edid in edids.items()}
    return {output: identity for output, identity in identities.items() if identity}


def detect_identities() -> dict[str, str]:
    try:
        result = subprocess.run(["xrandr", "--current", "--prop"], capture_output=True, text=True, check=False)
    except OSError:
        return {}
    return parse_identities(result.stdout)


def profile_path(name: str) -> str:
    """Prefer the installed copy, fall back to the repository, so this works pre-install."""
    for directory in (ICC_INSTALLED_DIRECTORY, ICC_SOURCE_DIRECTORY):
        candidate = os.path.join(directory, f"{name}.icc")
        if os.path.isfile(candidate):
            return candidate
    return ""


def resolve(
    mapping: dict[str, dict], host: str, displays: list[tuple[str, str]], identities: dict[str, str]
) -> list[tuple[str, str]]:
    """Pair each display index with its profile: the monitor's own, or else the one this
    host names for the output or the index."""
    host_map = mapping["hosts"].get(host, {})
    pairs = []
    for index, output in displays:
        name = (
            mapping["monitors"].get(identities.get(output, ""))
            or host_map.get(output)
            or host_map.get(index)
        )
        if name:
            pairs.append((index, name))
    return pairs


def skip_reason(pairs: list[tuple[str, str]], displays: list[tuple[str, str]]) -> str:
    """Why calibration should be skipped entirely, or "" to go ahead.

    Each of these is a normal state, not an error: no calibration tooling installed, no
    displays, no profile recorded for any of them, or the user having switched it off.
    """
    if os.path.exists(DISABLED_SENTINEL):
        return f"colour management disabled by {DISABLED_SENTINEL}"
    if shutil.which("dispwin") is None:
        return "dispwin not installed (yay -S displaycal); leaving displays uncalibrated"
    if not displays:
        return "dispwin reported no displays"
    if not pairs:
        return f"no display profiles configured for the displays of host {platform.node()!r}"
    return ""


def apply_profiles(verbose: bool) -> int:
    displays = detect_displays() if shutil.which("dispwin") else []
    pairs = resolve(read_displays(), platform.node(), displays, detect_identities())

    reason = skip_reason(pairs, displays)
    if reason:
        if verbose:
            print(reason)
        return 0

    for index, name in pairs:
        path = profile_path(name)
        if not path:
            print(f"profile {name!r} not found; display {index} left uncalibrated")
            continue
        # `-I` installs the profile as well as loading its calibration, and both halves are
        # needed. The calibration goes into the video LUT and corrects the greyscale response;
        # the install is what publishes the profile as the display's `_ICC_PROFILE` X atom,
        # which is the only way an application learns what the panel actually does. Without it
        # every colour-managed program assumes sRGB and skips the transform, so two panels with
        # different gamuts keep looking different -- calibrated, and still mismatched.
        #
        # Without `-I` the atoms are simply absent. Argyll handles more than one
        # display properly: `_ICC_PROFILE` for the first, `_ICC_PROFILE_<n>` for the rest, so a
        # single X screen spanning two monitors gets a profile each.
        #
        # Not `-i`, which the hand-written .xinitrc lines used: that is "run forever with
        # random values".
        outcome = subprocess.run(
            ["dispwin", "-d", index, "-I", path],
            capture_output=True, text=True, check=False,
        )
        if outcome.returncode == 0:
            if verbose:
                print(f"display {index}: applied {name}")
        else:
            print(f"display {index}: dispwin failed for {name} ({outcome.returncode})")
    return 0


def list_displays() -> int:
    host = platform.node()
    mapping = read_displays()
    displays = detect_displays()
    identities = detect_identities()
    print(f"host: {host}")
    print(f"disabled: {os.path.exists(DISABLED_SENTINEL)} ({DISABLED_SENTINEL})")
    if not displays:
        print("no displays reported by dispwin")
    for index, output in displays:
        pair = resolve(mapping, host, [(index, output)], identities)
        name = pair[0][1] if pair else ""
        path = profile_path(name) if name else ""
        state = f"{name} -> {path}" if path else (f"{name} (file missing)" if name else "no profile configured")
        identity = identities.get(output, "unnamed")
        print(f"  display {index}  output {output:10} monitor {identity:14} {state}")
    return 0


def import_profile(source: str, display: str, name: str | None) -> int:
    """Copy a freshly calibrated profile into the repository and register it."""
    if not os.path.isfile(source):
        print(f"no such file: {source}", file=sys.stderr)
        return 1
    stem = canonicalise(name or source)
    if not CANONICAL_NAME.match(stem):
        print(f"{stem!r} is not a usable profile name", file=sys.stderr)
        return 1

    destination = os.path.join(ICC_SOURCE_DIRECTORY, f"{stem}.icc")
    existed = os.path.exists(destination)
    shutil.copyfile(source, destination)

    # Under the monitor's own name where it has one, so the profile follows the monitor.
    outputs = dict(detect_displays())
    identity = detect_identities().get(outputs.get(display, display), "")
    mapping = read_displays()
    if identity:
        mapping["monitors"][identity] = stem
        registered = f"monitor {identity}"
    else:
        mapping["hosts"].setdefault(platform.node(), {})[display] = stem
        registered = f"{platform.node()} / {display}"
    with open(DISPLAYS_FILE, "w", encoding="utf-8") as handle:
        json.dump(mapping, handle, indent=4)
        handle.write("\n")

    verb = "replaced" if existed else "added"
    print(f"{verb} {destination}")
    print(f"registered {registered} -> {stem}")
    print("commit both to keep the calibration history in git; run this again without arguments to apply it now")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--list", action="store_true", help="show displays and their profiles")
    parser.add_argument("--verbose", action="store_true", help="report what was applied")
    parser.add_argument("--import-profile", metavar="PATH", help="copy a calibrated profile in")
    parser.add_argument("--display", metavar="KEY", help="output name or index it belongs to")
    parser.add_argument("--name", metavar="NAME", help="profile name (default: from the filename)")
    arguments = parser.parse_args()

    if arguments.import_profile:
        if not arguments.display:
            parser.error("--import-profile requires --display")
        return import_profile(arguments.import_profile, arguments.display, arguments.name)
    if arguments.list:
        return list_displays()
    return apply_profiles(arguments.verbose)


if __name__ == "__main__":
    sys.exit(main())
