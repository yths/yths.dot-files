# Copyright (c) 2010 Aldo Cortesi
# Copyright (c) 2010, 2014 dequis
# Copyright (c) 2012 Randall Ma
# Copyright (c) 2012-2014 Tycho Andersen
# Copyright (c) 2012 Craig Barnes
# Copyright (c) 2013 horsik
# Copyright (c) 2013 Tao Sauvage
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
# The notice above is qtile's, and stays: this file began as their default configuration and
# still contains substantial portions of it, which the MIT licence requires the notice to
# accompany. Everything below the imports is this repository's.

import datetime
import importlib
import json
import os
import subprocess
import sys
from typing import TYPE_CHECKING, Any, cast

from libqtile import bar, hook, layout, widget
from libqtile import qtile as started_qtile
from libqtile.config import (
    Click,
    Drag,
    DropDown,
    Group,
    Key,
    KeyChord,
    Match,
    ScratchPad,
    Screen,
)
from libqtile.lazy import lazy
from libqtile.log_utils import logger

if TYPE_CHECKING:
    from libqtile.core.manager import Qtile

# libqtile types this as a window manager that may not have started. A configuration is only
# ever loaded by one that has.
qtile: Qtile = cast("Qtile", started_qtile)

#: This file's repository, resolved through the ~/.config/qtile symlink qtile loads it
#: through, so the hooks below can reach helper/ without depending on where it was cloned.
REPOSITORY_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
)

# Put helper/ on the path before the widget modules below are imported: several of them read
# the symbol vocabulary, and an import that resolved only under pytest -- whose conftest adds
# the same directory -- would fail at qtile startup and take the bar down with it.
HELPER_DIRECTORY = os.path.join(REPOSITORY_ROOT, "helper")
sys.path.insert(0, HELPER_DIRECTORY)

# A reload re-executes this file and the modules under ~/.config/qtile, and nothing else: a
# helper/ module stays at whatever version qtile *started* with. A function added to one
# would not exist as far as this file is concerned, and every reload would be refused as a
# configuration error until a full restart. Reversed, because a module's own imports enter
# sys.modules after it, so dependencies are refreshed before dependants.
for _module in reversed(list(sys.modules.values())):
    _origin = getattr(_module, "__file__", None)
    if _origin and os.path.dirname(os.path.realpath(_origin)) == HELPER_DIRECTORY:
        importlib.reload(_module)

try:
    import redis

    pool = redis.ConnectionPool(
        host=os.environ.get("BACKEND_REDIS_HOST", "localhost"),
        port=int(os.environ.get("BACKEND_REDIS_PORT", "6379")),
        db=int(os.environ.get("BACKEND_REDIS_DB", "1")),
        socket_connect_timeout=0.5,  # connect phase
        socket_timeout=0.5,          # read/write phase
        health_check_interval=30,
        )
    r = redis.Redis(connection_pool=pool)
except ImportError:
    r = None
except redis.exceptions.ConnectionError:
    r = None

import palette_tokens
import shared.desktop_window
import shared.hover_bar
import shared.idle_guard
import shared.launcher
import shared.monitors
import shared.quiet_outputs
import shared.screens
import shared.screenshot
import shared.session
import shared.size_overlay
import shared.task_list
import shared.unchecked_requests
import symbols as vocabulary
import widgets.audio
import widgets.backlight
import widgets.bluetooth
import widgets.broadcast
import widgets.claude_usage
import widgets.location
import widgets.power_supply
import widgets.service_state
import widgets.updates
import widgets.vpn

# Before anything else here: qtile 0.37.1 hides a window by a request name that xcffib 1.11
# no longer answers, and it hides windows as soon as this file has been read.
shared.unchecked_requests.restore()

# And before qtile lists its screens, which would have X read every monitor again.
shared.quiet_outputs.install()

configuration: dict[str, Any]
try:
    with open(os.path.expanduser("~/.config/config.json"), encoding="utf-8") as handle:
        configuration = json.load(handle)
except FileNotFoundError:
    configuration = {
        "font_size": 10,
    }

theme = configuration["state"]["theme"]

# A configuration installed before the palette gained its surface greys has no `surface`
# for the task list to read. Completed here rather than left to raise, because this file
# runs from the working tree: the code is updated by a pull and the configuration only by
# `install.py --migrate`, and between the two a KeyError would drop qtile to its defaults.
configuration["palette"] = palette_tokens.complete(configuration["palette"])

FOCUS_BORDER_WIDTH = 3 if len(configuration["monitors"]) > 1 else 0
FOCUS_BORDER_ACTIVE = configuration["palette"][theme]["highlight"]
FOCUS_BORDER_INACTIVE = configuration["palette"][theme]["background"]

mod = "mod4"
terminal = "kitty"  # guess_terminal()

# The symbols every cell below draws, resolved the way its colours already are: from
# ~/.config/config.json, which the installer wrote by merging the active bundle's overrides
# over the ASCII vocabulary in helper/symbols.py. Reached through REPOSITORY_ROOT rather than
# imported outright, the same way the hooks below reach helper/ -- and *resolved* rather than
# read straight out of the dict, so a configuration file written before the vocabulary
# existed still brings the bar up in ASCII instead of raising KeyError in every cell.
SYMBOLS, STRINGS = vocabulary.resolve(configuration)

# Trailing space because the ink of a nerd-font glyph overruns its advance width; an ASCII
# fallback does not need it but is not harmed by it.
icons = {
    "monitor": f"{SYMBOLS['bar.monitor']} ",
    "group": f"{SYMBOLS['bar.group']} ",
}


#: This machine's calibrated backlight level, which the backlight cell measures against;
#: per host, beside the ICC profiles it was calibrated with. See configuration/hardware/.
BACKLIGHT_TARGET = widgets.backlight.read_target(
    os.path.join(REPOSITORY_ROOT, "configuration", "hardware", "backlight.json")
)


#: The power menu's entries and actions, as a rofi script mode; see the script itself.
POWER_MENU = os.path.join(REPOSITORY_ROOT, "configuration", "rofi", "power-menu.sh")


@lazy.function
def open_launcher(qtile: Any, mode: str, script: str | None = None) -> None:
    """Show rofi on the focused screen, inside its outline; see ``shared.launcher``."""
    screen = qtile.current_screen
    edges = [edge.size if edge is not None else 0 for edge in (screen.left, screen.right)]
    top = screen.top.size + screen.top.border_width[0] if screen.top is not None else 0
    output = screen.output.port if screen.output else None
    # The size the bar on this screen is written in. A screen this configuration has no
    # geometry for keeps the theme's size.
    font = (
        shared.launcher.Font(configuration["font"]["family"], font_units(output))
        if output is not None and output in configuration["monitors"]
        else None
    )
    qtile.spawn(shared.launcher.rofi_command(
        mode,
        output,
        shared.launcher.Clearance(screen.width, top, *edges),
        script,
        font,
    ))


@lazy.function
def take_screenshot(qtile: Any, kind: str) -> None:
    """Capture a region, the focused screen or the focused window; see ``shared.screenshot``."""
    screen = qtile.current_screen
    window = qtile.current_window
    qtile.spawn(shared.screenshot.capture_command(
        kind,
        shared.screenshot.target_path(
            shared.screenshot.pictures_directory(), datetime.datetime.now(datetime.UTC).astimezone()
        ),
        shared.screenshot.Geometry(screen.width, screen.height, screen.x, screen.y),
        window.wid if window is not None else None,
    ))


def run_size_overlay(qtile: Any, again: bool = False) -> None:
    """Run ``shared.size_overlay`` with what is on the screens now."""
    screens = []
    for screen in qtile.screens:
        output = screen.output.port if screen.output else None
        if output is None or output not in configuration["monitors"]:
            continue
        monitor = configuration["monitors"][output]
        left, top = screen.dx - screen.x, screen.dy - screen.y
        screens.append(shared.size_overlay.Screen(
            name=output,
            x=screen.x,
            y=screen.y,
            width=screen.width,
            height=screen.height,
            width_mm=monitor["width_mm"],
            height_mm=monitor["height_mm"],
            bars=(top, screen.width - screen.dwidth - left, screen.height - screen.dheight - top, left),
            gaps=window_gaps(output),
            font=font_units(output),
            scale=monitor.get("scale", 1.0),
        ))
    subprocess.Popen(
        shared.size_overlay.command(screens, again=again),
        cwd=os.path.dirname(os.path.realpath(__file__)),
    )


@lazy.function
def toggle_size_overlay(qtile: Any) -> None:
    """Draw rulers and the sizes in millimetres over every screen, or stop."""
    run_size_overlay(qtile)


@lazy.function
def rescale_screen(qtile: Any, step: float) -> None:
    """Make the bars, their text and the window gaps on the focused screen larger by ``step``."""
    output = qtile.current_screen.output.port if qtile.current_screen.output else None
    if output is None or not shared.monitors.rescale(output, step):
        return
    qtile.reload_config()
    # The reload ran this file again in the same namespace, so these are the new sizes.
    run_size_overlay(qtile, again=True)


@lazy.function
def toggle_desktop_widgets(qtile: Any) -> None:
    """Draw every desktop widget focused, or stop; see ``shared.desktop_window``."""
    shared.desktop_window.toggle_called()


keys = [
    # A list of available commands that can be bound to keys can be found
    # at https://docs.qtile.org/en/latest/manual/config/lazy.html
    # Switch between windows
    Key([mod], "h", lazy.layout.left(), desc="Move focus to left"),
    Key([mod], "l", lazy.layout.right(), desc="Move focus to right"),
    Key([mod], "j", lazy.layout.down(), desc="Move focus down"),
    Key([mod], "k", lazy.layout.up(), desc="Move focus up"),
    Key([mod], "space", lazy.layout.next(), desc="Move window focus to other window"),
    # Move windows between left/right columns or move up/down in current stack.
    # Moving out of range in Columns layout will create new column.
    Key(
        [mod, "shift"], "h", lazy.layout.shuffle_left(), desc="Move window to the left"
    ),
    Key(
        [mod, "shift"],
        "l",
        lazy.layout.shuffle_right(),
        desc="Move window to the right",
    ),
    Key([mod, "shift"], "j", lazy.layout.shuffle_down(), desc="Move window down"),
    Key([mod, "shift"], "k", lazy.layout.shuffle_up(), desc="Move window up"),
    # Grow windows. If current window is on the edge of screen and direction
    # will be to screen edge - window would shrink.
    Key([mod, "control"], "h", lazy.layout.grow_left(), desc="Grow window to the left"),
    Key(
        [mod, "control"], "l", lazy.layout.grow_right(), desc="Grow window to the right"
    ),
    Key([mod, "control"], "j", lazy.layout.grow_down(), desc="Grow window down"),
    Key([mod, "control"], "k", lazy.layout.grow_up(), desc="Grow window up"),
    Key([mod], "n", lazy.layout.normalize(), desc="Reset all window sizes"),
    # Toggle between split and unsplit sides of stack.
    # Split = all windows displayed
    # Unsplit = 1 window displayed, like Max layout, but still with
    # multiple stack panes
    Key(
        [mod, "shift"],
        "Return",
        lazy.layout.toggle_split(),
        desc="Toggle between split and unsplit sides of stack",
    ),
    Key([mod], "Return", lazy.spawn(terminal), desc="Launch terminal"),
    # Toggle between different layouts as defined below
    Key([mod], "Tab", lazy.next_layout(), desc="Toggle between layouts"),
    Key([mod], "w", lazy.window.kill(), desc="Kill focused window"),
    Key(
        [mod, "control"],
        "f",
        lazy.window.toggle_fullscreen(),
        desc="Toggle fullscreen on the focused window",
    ),
    Key(
        [mod],
        "t",
        lazy.window.toggle_floating(),
        desc="Toggle floating on the focused window",
    ),
    Key([mod, "control"], "r", lazy.restart(), desc="Restart qtile, reloading its configuration"),
    Key([mod, "control"], "q", lazy.shutdown(), desc="Shutdown Qtile"),
    Key([mod], "r", open_launcher("run"), desc="Spawn a command using rofi"),
    Key(
        [mod, "shift"],
        "r",
        open_launcher("window"),
        desc="Switch to any window via rofi (entries prefixed with their group number).",
    ),
    # Through the launcher rather than xsecurelock directly: the launcher sources the
    # colours helper/patch_lock.py generates, so the lock screen follows the theme. Spawning
    # xsecurelock bare gave a black screen with a white prompt whatever the palette said.
    Key(
        [mod], "Home",
        lazy.spawn(os.path.expanduser("~/.config/lock/lock.sh")),
        desc="Lock the screen",
    ),
    # The dedicated key, where a keyboard has one. It cannot collide with anything.
    Key(
        [], "XF86ScreenSaver",
        lazy.spawn(os.path.expanduser("~/.config/lock/lock.sh")),
        desc="Lock the screen",
    ),
    Key(
        [],
        "XF86AudioMute",
        lazy.spawn("pactl set-sink-mute @DEFAULT_SINK@ toggle"),
        desc="Toggle mute",
    ),
    Key(
        [],
        "XF86AudioLowerVolume",
        lazy.spawn("pactl set-sink-volume @DEFAULT_SINK@ -5%"),
        desc="Lower volume",
    ),
    Key(
        [],
        "XF86AudioRaiseVolume",
        lazy.spawn("pactl set-sink-volume @DEFAULT_SINK@ +5%"),
        desc="Raise volume",
    ),
    # Media keys act on whichever player MPRIS reports as active -- a browser tab, mpv, a
    # music player -- without needing to know which.
    Key([], "XF86AudioPlay", lazy.spawn("playerctl play-pause"), desc="Play or pause media"),
    Key([], "XF86AudioPause", lazy.spawn("playerctl pause"), desc="Pause media"),
    Key([], "XF86AudioStop", lazy.spawn("playerctl stop"), desc="Stop media"),
    Key([], "XF86AudioNext", lazy.spawn("playerctl next"), desc="Next track"),
    Key([], "XF86AudioPrev", lazy.spawn("playerctl previous"), desc="Previous track"),
    # Nothing happens on a machine without a backlight; brightnessctl finds none and exits.
    Key(
        [], "XF86MonBrightnessUp", lazy.spawn("brightnessctl set +5%"),
        desc="Raise screen brightness",
    ),
    Key(
        [], "XF86MonBrightnessDown", lazy.spawn("brightnessctl set 5%-"),
        desc="Lower screen brightness",
    ),
    # Each screenshot is on Print and on Super+p, for keyboards without a Print key; Shift
    # and Ctrl choose the same thing on both.
    Key(
        [], "Print", take_screenshot("region"),
        desc="Screenshot a region: saved, copied to the clipboard",
    ),
    Key(
        ["shift"], "Print", take_screenshot("screen"),
        desc="Screenshot the focused screen: saved, copied to the clipboard",
    ),
    Key(
        ["control"], "Print", take_screenshot("window"),
        desc="Screenshot the focused window: saved, copied to the clipboard",
    ),
    Key(
        [mod], "p", take_screenshot("region"),
        desc="Screenshot a region: saved, copied to the clipboard",
    ),
    Key(
        [mod, "shift"], "p", take_screenshot("screen"),
        desc="Screenshot the focused screen: saved, copied to the clipboard",
    ),
    Key(
        [mod, "control"], "p", take_screenshot("window"),
        desc="Screenshot the focused window: saved, copied to the clipboard",
    ),
    Key(
        [mod], "Escape", open_launcher("power", POWER_MENU),
        desc="Power menu: lock, suspend, log out, reboot, shut down",
    ),
    # Beside mod+d, which moves a window to a group, and not in its way: that one is a
    # chord, and shift makes this another key.
    Key(
        [mod, "shift"], "d", toggle_desktop_widgets(),
        desc="Show every desktop widget focused, with its card and its text; again to stop",
    ),
    Key(
        [mod], "m", toggle_size_overlay(),
        desc="Measure the screens: rulers and the sizes of bars, gaps and text in mm; again to stop",
    ),
    Key(
        [mod], "Up", rescale_screen(0.05),
        desc="Make the bars, their text and the window gaps on the focused screen 5% larger",
    ),
    Key(
        [mod], "Down", rescale_screen(-0.05),
        desc="Make the bars, their text and the window gaps on the focused screen 5% smaller",
    ),
    # With mod: a bare F1 is help and a bare F2 is rename in most applications, and a key
    # the window manager takes never reaches them.
    Key(
        [mod],
        "F1",
        lazy.group["kitty"].dropdown_toggle("vim"),
        desc="Toggle vim scratchpad",
    ),
    Key(
        [mod],
        "F2",
        lazy.group["kitty"].dropdown_toggle("pulsemixer"),
        desc="Toggle pulsemixer scratchpad",
    ),
]

# Add key bindings to switch VTs in Wayland.
# We can't check qtile.core.name in default config as it is loaded before qtile is started
# We therefore defer the check until the key binding is run by using .when(func=...)
for vt in range(1, 8):
    keys.append(
        Key(
            ["control", "mod1"],
            f"f{vt}",
            lazy.core.change_vt(vt).when(func=lambda: qtile.core.name == "wayland"),
            desc=f"Switch to VT{vt}",
        )
    )

subscript_characters = ["<sub>j</sub>", "<sub>k</sub>", "<sub>l</sub>", "<sub>;</sub>"]
characters = ["j", "k", "l", "semicolon"]

#: The monitors in the order qtile numbers their screens, the primary first.
screen_monitors = sorted(
    configuration["monitors"],
    key=lambda name: configuration["monitors"][name]["is_primary"],
    reverse=True,
)

#: What a window keeps from the bars, the outline and its neighbours -- top, right, bottom and
#: left -- in pixels at 100 dpi.
WINDOW_GAPS = (10, 9.2, 20, 9.2)


def window_gaps(monitor: str | None) -> list[int]:
    """``WINDOW_GAPS`` on ``monitor``: as many millimetres on each. Unscaled without one."""
    scale = configuration["monitors"][monitor]["scaling_factor"] if monitor else 1.0
    return [round(scale * gap) for gap in WINDOW_GAPS]


def window_layouts(monitor: str | None) -> list[Any]:
    """The layouts of the groups that belong to ``monitor``, with that monitor's gaps."""
    return [
        layout.Columns(
            border_normal=configuration["palette"][theme]["neutral"],
            border_normal_stack=configuration["palette"][theme]["foreground"],
            border_focus=configuration["palette"][theme]["neutral"],
            border_focus_stack=configuration["palette"][theme]["foreground"],
            border_width=0,
            margin=window_gaps(monitor),
            margin_on_single=window_gaps(monitor),
            border_on_single=True,
            initial_ratio=16 / 9,
        ),
        layout.Max(
            border_normal=configuration["palette"][theme]["neutral"],
            border_focus=configuration["palette"][theme]["foreground"],
            border_width=0,
            margin=window_gaps(monitor),
        ),
    ]


groups = []
for m, monitor in enumerate(screen_monitors):
    groups += [
        Group(
            str(i),
            label=f"{icons['group']}{subscript_characters[(i - 1) % len(subscript_characters)]}",
            layouts=window_layouts(monitor),
        )
        for i in range(
            1 + m * len(subscript_characters),
            len(subscript_characters) + 1 + m * len(subscript_characters),
        )
    ]


groups += [
    ScratchPad(
        "kitty",
        [
            DropDown(
                "vim",
                f"{terminal} -e vim",
                width=0.8,
                height=0.8,
                x=0.1,
                y=0.1,
                on_focus_lost_hide=True,
                warp_pointer=False,
            ),
            DropDown(
                "pulsemixer",
                f"{terminal} -e pulsemixer",
                width=0.8,
                height=0.8,
                x=0.1,
                y=0.1,
                on_focus_lost_hide=True,
                warp_pointer=False,
            ),
        ],
    ),
]


#: How long the outputs are given to settle after a monitor is plugged in or unplugged,
#: and how long a reload that failed is left before it is tried again.
SCREEN_SETTLE_SECONDS = 1.0

#: How many times a reload for new monitors is tried before it is left to a restart.
SCREEN_RELOAD_ATTEMPTS = 5


def rescale_configurations() -> None:
    """Rewrite the configurations that scale to the display, for the monitors there are now.

    The X server's DPI, which the patcher also hands to the server, rofi's width and dunst's
    offset. The running programs are not reloaded: qtile is, by what calls this, and letting
    the patcher do it too would reload it twice.
    """
    subprocess.Popen(
        args=[
            "python",
            os.path.join(REPOSITORY_ROOT, "helper", "patch_configurations.py"),
            "--no-reload",
        ]
    )


screen_changes = shared.screens.Changes(
    changed=shared.monitors.refresh,
    rescale=rescale_configurations,
    # Read once the reload has run this file again, in the same namespace: by then the
    # names are the new configuration's.
    layout=lambda: (len(configuration["monitors"]), len(subscript_characters)),
    settle=SCREEN_SETTLE_SECONDS,
    attempts=SCREEN_RELOAD_ATTEMPTS,
)


@hook.subscribe.screen_change
def handle_screen_change(event: object) -> None:
    """Re-read the monitors when one is plugged in or unplugged; see ``shared.screens``.

    Every size here is derived from monitor geometry, which install.py reads once -- so
    without this a new display gets the old display's scaling factor until somebody restarts
    qtile.
    """
    screen_changes.notice(qtile)


@hook.subscribe.startup
def relabel_groups() -> None:
    """Put back the labels this file gave the groups, over the ones a restart restored.

    ``lazy.restart()`` pickles every group's label and the new process applies them on top of
    the freshly loaded configuration, so a theme switch -- which restarts qtile to pick up the
    new ``bar.group`` glyph -- kept drawing the previous theme's glyph in the group boxes
    until the next login. A config reload restores them the same way. ``startup`` rather
    than ``startup_complete`` because only it fires on a reload, and it fires after the
    restore on all three paths.
    """
    for group in groups:
        if group.name in qtile.groups_map and qtile.groups_map[group.name].label != group.label:
            qtile.groups_map[group.name].set_label(group.label)


@hook.subscribe.startup_complete
def start_session_programs() -> None:
    """Start guarded session programs; see ``shared.session``."""
    for name in shared.session.start_programs():
        logger.info(f"Started {name}.")


@hook.subscribe.startup_complete
def start_desktop_widgets() -> None:
    """Start what is drawn on the desktop; see ``shared.session`` and ``desktop/``."""
    for name in shared.session.start_desktop_widgets():
        logger.info(f"Started the desktop widget {name}.")


@hook.subscribe.startup_complete
def start_idle_guard() -> None:
    """Begin watching the X idle counter; see ``shared.idle_guard`` for why it needs one."""
    shared.idle_guard.start(qtile)


@hook.subscribe.startup_complete
def send_to_screens() -> None:
    """Start every monitor on the first of its own groups.

    Only the monitors that are lit: the dock's are recorded from the session before and come
    up seconds after qtile does, and the reload that follows places their groups.
    """
    shared.screens.reset_groups(qtile, len(configuration["monitors"]), len(subscript_characters))


group_chords: list[Key | KeyChord] = []
group_chords_move: list[Key | KeyChord] = []
for m, monitor in enumerate(configuration["monitors"]):
    tmp: list[Key | KeyChord] = []
    tmp_move: list[Key | KeyChord] = []
    for i in range(
        1 + m * len(subscript_characters),
        len(subscript_characters) + 1 + m * len(subscript_characters),
    ):
        tmp.append(
            Key(
                [],
                characters[(i - 1) % len(subscript_characters)],
                lazy.group[str(i)].toscreen(m),
                desc=f"Switch to group {monitor} {i}",
            )
        )
        tmp_move.append(
            Key(
                [],
                characters[(i - 1) % len(subscript_characters)],
                lazy.window.togroup(str(i), switch_group=False),
                desc=f"Switch to and move focused window to group {monitor} {i}",
            )
        )
    group_chords.append(
        KeyChord([], characters[m], tmp, name=f"Switch group on screen {monitor}")
    )
    group_chords_move.append(
        KeyChord(
            [],
            characters[m],
            tmp_move,
            name=f"Switch group on screen {monitor} and move focused window",
        )
    )

tmp_focus: list[Key | KeyChord] = []
for m, monitor in enumerate(configuration["monitors"]):
    tmp_focus.append(
        Key(
            [],
            characters[m],
            lazy.to_screen(m),
            desc=f"Switch to screen {monitor} using subscript characters",
        )
    )
keys.extend(
    [
        KeyChord(
            [mod],
            "s",
            tmp_focus,
            name="Switch focus to screen",
            desc="Switch focus to screen using subscript characters",
        )
    ]
)


keys.extend(
    [
        KeyChord(
            [mod],
            "f",
            group_chords,
            name="Switch to group",
            desc="Switch to group using subscript characters",
        )
    ]
)

keys.extend(
    [
        KeyChord(
            [mod],
            "d",
            group_chords_move,
            name="Move to group",
            desc="Move to group using subscript characters",
        )
    ]
)

# What a group without layouts of its own gets, which is the scratchpad. `layouts` and
# `widget_defaults` are module-level, so they cannot vary per screen: they go by the primary
# monitor, which is the one `screens` puts first.
primary_monitor = next(iter(screen_monitors), None)
primary_scaling_factor = (
    configuration["monitors"][primary_monitor]["scaling_factor"] if primary_monitor else 1.0
)
layouts = window_layouts(primary_monitor)

widget_defaults = {
    "foreground": configuration["palette"][theme]["foreground"],
    "font": configuration["font"]["family"],
    "padding": round(primary_scaling_factor * configuration["font"]["size"] / 4),
}
extension_defaults = widget_defaults.copy()

# Fall back to the plain theme wallpaper rather than leaving `wallpaper` unbound: an
# unexpected `condition` value would otherwise raise NameError below and take the whole
# configuration down, which qtile answers by loading its own default.
wallpaper_key = configuration["state"]["theme"]
if configuration["state"].get("condition") == "urgent":
    wallpaper_key = f"{wallpaper_key}-highlight"
wallpaper = configuration["wallpapers"].get(
    wallpaper_key, configuration["wallpapers"][configuration["state"]["theme"]]
)


def font_units(monitor: str, units: float = 1) -> int:
    """``units`` font sizes on ``monitor``, in pixels: what every size in a bar derives from."""
    return round(
        configuration["monitors"][monitor]["scaling_factor"] * configuration["font"]["size"] * units
    )


def cell(monitor: str) -> dict[str, Any]:
    """What every cell fed by the backend is built with: the vocabulary it draws from, the
    client it reads its stream through, and the font size on ``monitor``.

    Passed as ``**cell(monitor)`` and not through a function that builds the widget, so
    each widget stays the call its colours are passed to: ``helper/list_palette.py`` and
    ``tests/test_widget_roles.py`` both read them there.
    """
    return {"symbols": SYMBOLS, "r": r, "fontsize": font_units(monitor)}


def gap(monitor: str) -> widget.Spacer:
    """The space between two cells of a bar: one font size."""
    return widget.Spacer(length=font_units(monitor))


def focus_border_size(monitor: str) -> int:
    """Outline thickness for one monitor, scaled like every other measurement here."""
    scaled = round(configuration["monitors"][monitor]["scaling_factor"] * FOCUS_BORDER_WIDTH)
    return max(scaled, 1)


def focus_border_bar(monitor: str) -> bar.Bar:
    """One edge of the focused-screen outline.

    The Spacer is load-bearing, not decoration. ``Bar.draw()`` returns early when a bar has
    no widgets, so a widget-less bar could never repaint when focus moves between monitors.
    The Spacer also fills the bar using ``self.background or self.bar.background``, which is
    what actually applies the colour set by ``highlight_focused_screen`` below.
    """
    return bar.Bar(
        [widget.Spacer()],
        size=focus_border_size(monitor),
        background=FOCUS_BORDER_INACTIVE,
    )


def highlight_focused_screen() -> None:
    """Recolour every screen's outline so only the focused one is accented."""
    for screen in qtile.screens:
        colour = (
            FOCUS_BORDER_ACTIVE if screen is qtile.current_screen else FOCUS_BORDER_INACTIVE
        )
        # The top edge is the main bar's own border; the other three are dedicated bars.
        if isinstance(screen.top, bar.Bar):
            screen.top.border_color = [colour] * 4
            screen.top.draw()
        if isinstance(screen.bottom, shared.task_list.SecondaryTaskBar):
            screen.bottom.set_outline_color(colour)
            screen.bottom.draw()
        edges: list[Any] = [screen.left, screen.right]
        for edge in edges:
            if edge is not None:
                edge.background = colour
                edge.draw()


if FOCUS_BORDER_WIDTH:
    hook.subscribe.current_screen_change(highlight_focused_screen)
    # Also on every load -- startup, restart and a config reload alike -- so the focused
    # screen is outlined before the pointer first moves. startup_complete fires only on the
    # first two: a reload rebuilt the bars with every edge inactive and left them so, which
    # outlined no screen at all until focus next changed.
    hook.subscribe.startup(highlight_focused_screen)


def task_list_for_monitor(monitor: str) -> shared.task_list.CentredTaskList:
    return shared.task_list.CentredTaskList(
        icon_size=0,
        highlight_method="block",
        borderwidth=0,
        border=configuration["palette"][theme]["highlight"],
        markup_focused="<span foreground='" + configuration["palette"][theme]["background"] + "'>{}</span>",
        # Inactive windows get a block of their own, a step off the bar's colour, so each
        # one's extent is visible; their text is `foreground` because `neutral` -- legible
        # on the bar itself -- drops under 3:1 on that block.
        unfocused_border=configuration["palette"][theme]["surface"],
        # A window asking for attention stays an inactive cell and its title takes the
        # accent. Filling the block as well would draw it exactly like the focused window,
        # and with no window borders that block is the only thing saying where focus is.
        urgent_border=configuration["palette"][theme]["surface"],
        markup_urgent=(
            "<span foreground='" + configuration["palette"][theme]["highlight"]
            + "' weight='bold'>{}</span>"
        ),
        foreground=configuration["palette"][theme]["foreground"],
        fontsize=font_units(monitor),
        padding_x=font_units(monitor),
    )


screens = [
    Screen(
        top=shared.task_list.AdaptiveTaskBar(
            [
                widget.TextBox(
                    f"{icons['monitor']}{subscript_characters[m]}",
                    fontsize=font_units(monitor),
                ),
                gap(monitor),
                widgets.broadcast.WidgetBroadcast(
                    highlight_color=configuration["palette"][theme]["highlight"],
                    update_interval=1,
                    **cell(monitor),
                ),
                gap(monitor),
                widget.GroupBox(
                    highlight_method="text",
                    # Outlined, not recoloured: the group on screen is already the one
                    # label drawn in `highlight`, and a second would not say which is which.
                    urgent_alert_method="border",
                    hide_unused=False,
                    markup=True,
                    fontsize=font_units(monitor),
                    visible_groups=list(
                        map(
                            str,
                            range(
                                1 + m * len(subscript_characters),
                                len(subscript_characters)
                                + 1
                                + m * len(subscript_characters),
                            ),
                        )
                    ),
                    active=configuration["palette"][theme]["foreground"],
                    inactive=configuration["palette"][theme]["neutral"],
                    this_current_screen_border=configuration["palette"][theme][
                        "highlight"
                    ],
                    urgent_border=configuration["palette"][theme]["highlight"],
                ),
                gap(monitor),
                task_list_for_monitor(monitor),
                widget.Chord(
                    name_transform=lambda name: name.upper(),
                    fontsize=font_units(monitor),
                ),
                # StatusNotifier, not Systray. The two are different protocols: Systray is
                # XEmbed, where the application docks its own X window in the bar, and
                # StatusNotifier is the freedesktop D-Bus specification. inhibit-bridge
                # publishes org.kde.StatusNotifierItem and needs a host to register with --
                # with only a Systray in the bar it logs "systray error: failed to
                # register: The name is not activatable" and shows nothing.
                #
                # On every bar, unlike Systray, which qtile allows only once: the host behind
                # this widget is a module-level singleton that every instance shares, so the
                # tray is reachable from whichever monitor is in front of you.
                widget.StatusNotifier(
                    icon_size=font_units(monitor),
                    padding=font_units(monitor, 0.5),
                ),
                gap(monitor),
                widgets.claude_usage.WidgetClaudeUsage(
                    strings=STRINGS,
                    notification_color=configuration["palette"][theme]["notification"],
                    highlight_color=configuration["palette"][theme]["highlight"],
                    warning_color=configuration["palette"][theme]["warning"],
                    update_interval=5,
                    **cell(monitor),
                ),
                gap(monitor),
                widgets.audio.WidgetAudio(
                    notification_color=configuration["palette"][theme]["notification"],
                    update_interval=0.1,
                    **cell(monitor),
                ),
                gap(monitor),
                widgets.bluetooth.WidgetBluetooth(
                    devices=vocabulary.bluetooth_devices(configuration, SYMBOLS),
                    highlight_color=configuration["palette"][theme]["highlight"],
                    surface_color=configuration["palette"][theme]["surface"],
                    update_interval=1,
                    **cell(monitor),
                ),
                gap(monitor),
                widgets.updates.WidgetUpdates(
                    notification_color=configuration["palette"][theme]["notification"],
                    highlight_color=configuration["palette"][theme]["highlight"],
                    update_interval=1,
                    **cell(monitor),
                ),
                gap(monitor),
                widgets.backlight.WidgetBacklight(
                    target=BACKLIGHT_TARGET,
                    notification_color=configuration["palette"][theme]["notification"],
                    update_interval=1,
                    **cell(monitor),
                ),
                gap(monitor),
                widgets.power_supply.WidgetPowerSupply(
                    strings=STRINGS,
                    highlight_color=configuration["palette"][theme]["highlight"],
                    surface_color=configuration["palette"][theme]["surface"],
                    update_interval=1,
                    **cell(monitor),
                ),
                gap(monitor),
                widgets.location.WidgetLocation(
                    notification_color=configuration["palette"][theme]["notification"],
                    update_interval=1,
                    **cell(monitor),
                ),
                gap(monitor),
                widgets.vpn.WidgetVPN(
                    notification_color=configuration["palette"][theme]["notification"],
                    update_interval=1,
                    **cell(monitor),
                ),
                gap(monitor),
                widget.Clock(
                    format="%Y-%m-%d %a %H:%M:%S",
                    fontsize=font_units(monitor),
                ),
                widgets.service_state.WidgetServiceState(
                    symbols=SYMBOLS,
                    service="backend.service",
                    warning_color=configuration["palette"][theme]["warning"],
                    fontsize=font_units(monitor),
                    update_interval=1,
                ),
            ],
            size=font_units(monitor, 2.75),
            margin=[0, 0, 0, 0],
            background=configuration["palette"][theme]["background"],
            # North, east and west only: the south edge of the bar is interior to the
            # screen, so it never forms part of the outline.
            border_width=(
                [focus_border_size(monitor), focus_border_size(monitor), 0, focus_border_size(monitor)]
                if FOCUS_BORDER_WIDTH
                else 0
            ),
            border_color=FOCUS_BORDER_INACTIVE,
            minimum_task_width=font_units(monitor, 18),
        ),
        bottom=shared.task_list.SecondaryTaskBar(
            [task_list_for_monitor(monitor)],
            size=font_units(monitor, 2.75),
            background=configuration["palette"][theme]["background"],
            border_width=(
                [focus_border_size(monitor)] * 4
                if FOCUS_BORDER_WIDTH else 0
            ),
            border_color=FOCUS_BORDER_INACTIVE,
            outline_size=focus_border_size(monitor) if FOCUS_BORDER_WIDTH else 0,
        ),
        left=focus_border_bar(monitor) if FOCUS_BORDER_WIDTH else None,
        right=focus_border_bar(monitor) if FOCUS_BORDER_WIDTH else None,
        background=configuration["palette"][theme]["background"],
        wallpaper=wallpaper,
        wallpaper_mode="fill",
        # If dragging or resizing floating windows feels laggy on X11, capping the event
        # rate helps: set x11_drag_polling_rate to e.g. 60. Uncapped by default.
    )
    for m, monitor in enumerate(screen_monitors)
]

# Drag floating layouts.
mouse = [
    Drag(
        [mod],
        "Button1",
        lazy.window.set_position_floating(),
        start=lazy.window.get_position(),
    ),
    Drag(
        [mod], "Button3", lazy.window.set_size_floating(), start=lazy.window.get_size()
    ),
    Click([mod], "Button2", lazy.window.bring_to_front()),
]

dgroups_key_binder = None
dgroups_app_rules = []  # type: list
follow_mouse_focus = True
bring_front_click = False
floats_kept_above = True
cursor_warp = True
floating_layout = layout.Floating(
    float_rules=[
        # Run the utility of `xprop` to see the wm class and name of an X client.
        *layout.Floating.default_float_rules,
        Match(wm_class="confirmreset"),  # gitk
        Match(wm_class="makebranch"),  # gitk
        Match(wm_class="maketag"),  # gitk
        Match(wm_class="ssh-askpass"),  # ssh-askpass
        Match(title="branchdialog"),  # gitk
        Match(title="pinentry"),  # GPG key password entry
    ],
    border_focus=configuration["palette"][theme]["highlight"],
    border_normal=configuration["palette"][theme]["background"],
    border_width=2,
)
auto_fullscreen = True
focus_on_window_activation = "smart"
reconfigure_screens = True

# If things like steam games want to auto-minimize themselves when losing
# focus, should we respect this or not?
auto_minimize = True

# When using the Wayland backend, this can be used to configure input devices.
wl_input_rules = None

# xcursor theme (string or None) and size (integer) for Wayland backend
wl_xcursor_theme = None
wl_xcursor_size = 24

# A deliberate lie, inherited from qtile's default configuration. Only java UI toolkits read
# this string, and they misbehave under a window manager they do not recognise; LG3D is on
# their whitelist. Change it only if a java application is misrendering.
wmname = "LG3D"
