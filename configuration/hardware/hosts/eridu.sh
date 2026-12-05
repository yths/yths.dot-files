# eridu: monitor layout, sourced by ~/.xinitrc on this host only.
#
# Nothing here sets a keyboard layout. The panel's keys are German by localectl, and the
# Keychron Q1 HE is US international by ../xorg.conf.d/30-keychron-q1-he.conf, which has to
# be installed once on a new system.
#
# Docked, eridu drives a Samsung U28D590 and a Samsung S27B550 through a DockCase MST hub.
# Two things about that link need working around.
#
# It is too narrow. This machine's graphics top out at two lanes of HBR2 through the dock,
# which the driver cuts into 62 usable slots. The monitors' own modes want 44 (2560x1440 at
# 60 Hz) and 27 (1920x1080 at 60 Hz), so the driver quietly drops the U28D590 to 6 bits per
# channel to make room, and the monitor answers that with "Not Optimum Mode". So the
# S27B550 is the one that gives: 6 bits per channel, which the driver dithers, in the
# reduced-blanking mode defined below, takes 18 slots and keeps 60 Hz. The U28D590 keeps
# its own mode at 8 bits. A reduced-blanking mode for it too would buy the S27B550 its 8
# bits back at 50 Hz, but the U28D590 went black for a second every few minutes on one, with
# nothing in the kernel's view of the link changing. Its native 3840x2160 does not fit at
# all. Check the allocation, as root, in /sys/kernel/debug/dri/*/i915_dp_mst_info.
#
# And the hub resets. Some seconds after a monitor's picture appears -- two to ten,
# measured -- the hub often drops its whole display link and comes back with new kernel
# connectors. That happens when the dock is plugged in and every time the monitors wake
# from DPMS, so after every screen lock. X does not notice: it goes on reporting the outputs
# as on while the kernel has them off, and both monitors stay dark. Applying the layout
# again right after the reset usually holds.
#
# So this leaves a watcher running for the session. When it starts, and whenever a monitor
# on the dock is connected and awake but not lit -- freshly plugged, or dropped by the hub
# -- it brings the monitors up one at a time, watching each for the drop and applying the
# layout again when it comes; started together they take more rounds of that. Then it
# loads their colour profiles, which a session start is too early for. Three rounds that
# fail in a row end that, and the watcher with it: the hub then wants replugging, not more
# attempts. Undocked it costs a glance at sysfs every two seconds.
#
# The layout, left to right: S27B550, U28D590, the panel. The U28D590 is the primary
# monitor while it is docked. Ten seconds after the dock has gone the panel is again, and
# the dock's outputs are turned off: X goes on showing a picture on an output whose monitor
# has left, which keeps a third of the desktop where nobody can see it, and one of the
# machine's three pipes on a connector that no longer exists.
#
# What the watcher does, and what xrandr answers when it refuses, goes to the journal --
# the kernel and X say what happened to the link, and nothing else says what was tried:
#     journalctl -t eridu-monitors
#
# Run it by hand to have the dock tried again after that, or after editing this file; it
# takes over from a watcher that is still running:
#     sh configuration/hardware/hosts/eridu.sh

# Undocked, the panel is the primary monitor. Docked, that is for the watcher to say:
# naming the panel here first would have everything that follows the primary change twice.
if ! xrandr --query | grep -q '^DP-[0-9]*-[0-9]* connected'; then
    xrandr --output eDP-1 --primary --auto
fi

# ~/.xinitrc has set this by the time it sources the file; run by hand, $0 is the file.
eridu_root=${DOTFILES_ROOT:-$(cd "$(dirname "$0")/../../.." && pwd)}

(
    # One watcher at a time, held by a lock on the file that names it.
    pidfile="${XDG_RUNTIME_DIR:-/tmp}/eridu-monitors.pid"
    exec 9>> "$pidfile"
    if ! flock -n 9; then
        read -r previous < "$pidfile" && kill "$previous"
        flock -w 10 9 || exit 1
    fi
    : > "$pidfile"
    # $$ is the shell that sourced this file; the subshell's own PID takes a detour.
    watcher=$(exec sh -c 'echo "$PPID"')
    echo "$watcher" >&9

    note() {
        logger -t eridu-monitors -- "$*"
    }

    # xrandr, for the calls that change something, with whatever it has to say noted.
    randr() {
        answer=$(xrandr "$@" 2>&1)
        status=$?
        [ -z "$answer" ] || note "xrandr $*: $answer"
        return "$status"
    }

    # The dock outputs X shows a picture on: all of them, or with "disconnected" those
    # whose monitor has gone. X never turns one of those off by itself.
    shown_in_x() {
        xrandr --current | awk -v state="${1:-}" '
            /^DP-[0-9]+-[0-9]+ / && $2 ~ state && / [0-9]+x[0-9]+\+[0-9]+\+[0-9]+ / { print $1 }'
    }

    # Turn the given outputs off in X, in one request. One at a time, turning the first off
    # moves the rest, and X refuses to move an output whose connector no longer exists:
    # BadMatch, with the layout half applied.
    turn_off() {
        request=""
        for output in "$@"; do
            request="$request --output $output --off"
        done
        [ -n "$request" ] || return 0
        note "turning off in X: $*"
        # shellcheck disable=SC2086  # $request is a list of arguments
        randr $request
    }

    # Whether the dock's own USB hub is on the fast bus. It shares the cable's four lanes
    # with the display, so this says how many the display was left: 5000 here is two.
    dock_usb() {
        for device in /sys/bus/usb/devices/*; do
            read -r vendor < "$device/idVendor" || continue
            [ "$vendor" = 1d5c ] || continue
            read -r speed < "$device/speed" && printf '%s ' "$speed"
        done 2> /dev/null
    }

    # The dock output a monitor is on, found by the name in its EDID (as hex) so that
    # swapping the cables at the dock changes nothing here.
    dock_output() {
        xrandr --prop | awk -v name="$1" '
            /^[^ \t]/ { output = $1; edid = ""; reading = 0 }
            /^\tEDID:/ { reading = 1; next }
            reading && /^\t\t[0-9a-f]+$/ {
                edid = edid $1
                if (index(edid, name) && output ~ /^DP-[0-9]+-[0-9]+$/) { print output; exit }
                next
            }
            { reading = 0 }'
    }

    # How many of the dock's outputs X believes are showing a picture.
    lit_in_x() {
        xrandr --query | grep -c '^DP-[0-9]*-[0-9]* connected.* [0-9]*x[0-9]*+'
    }

    # How many DisplayPort connectors the kernel has in the given state. Read from sysfs
    # because X's own answer is the one that goes stale.
    connectors() {
        count=0
        for connector in /sys/class/drm/card*-DP-*; do
            read -r state < "$connector/status" || continue
            [ "$state" = connected ] || continue
            if [ "$1" != connected ]; then
                read -r state < "$connector/enabled" || continue
                [ "$state" = "$1" ] || continue
            fi
            count=$((count + 1))
        done 2> /dev/null
        echo "$count"
    }

    asleep() {
        xset q | grep -Eq 'Monitor is (Off|in Standby|in Suspend)'
    }

    # Apply $layout until the $expected outputs in it have stayed on for $1 seconds, or four
    # attempts have not managed it.
    settle() {
        hold=$(($1 * 4))
        attempt=1
        while :; do
            # A connector the hub has brought back has forgotten this, so every time.
            [ -z "$narrow" ] || randr --output "$narrow" --set "max bpc" 6
            # shellcheck disable=SC2086  # $layout and $off are lists of arguments
            randr $layout
            held=1
            ticks=0
            while [ "$ticks" -lt "$hold" ]; do
                sleep 0.25
                if [ "$(connectors enabled)" -lt "$expected" ]; then
                    held=0
                    break
                fi
                ticks=$((ticks + 1))
            done
            if [ "$held" = 1 ]; then
                note "attempt $attempt: $expected lit for $1 s"
                return 0
            fi
            note "attempt $attempt: the kernel has $(connectors enabled) of $expected lit" \
                "after $((ticks / 4)) s; $(connectors connected) connected"
            [ "$attempt" -lt 4 ] || return 1
            attempt=$((attempt + 1))

            # Wait for the hub to bring its connectors back, then turn the outputs off in X
            # first: it still believes they are on, and would take the layout as no change.
            ticks=0
            while [ "$ticks" -lt 24 ] && [ "$(connectors connected)" -lt "$expected" ]; do
                sleep 0.25
                ticks=$((ticks + 1))
            done
            # shellcheck disable=SC2086
            randr $off
        done
    }

    # Add the output $1 to the layout on side $2 of the output $3 in mode $4, and settle it.
    add() {
        [ -n "$1" ] || return 0
        layout="$layout --output $1 $4 --$2-of $3"
        off="$off --output $1 --off"
        expected=$((expected + 1))
        settle 6
    }

    bring_up() {
        u28d590=$(dock_output 55323844353930)
        s27b550=$(dock_output 53323742353530)
        u28d590_mode=--auto
        s27b550_mode=--auto
        narrow=""
        if [ -n "$u28d590" ] && [ -n "$s27b550" ]; then
            # Only sharing the link calls for this; alone, either monitor's own mode fits.
            xrandr --newmode 1920x1080R2 133.32 1920 1928 1960 2000 1080 1097 1105 1111 +hsync -vsync
            xrandr --addmode "$s27b550" 1920x1080R2
            # By name, not --auto: that is free to pick a mode left on the output by hand.
            u28d590_mode="--mode 2560x1440"
            s27b550_mode="--mode 1920x1080R2"
        elif [ -n "$s27b550" ]; then
            # Alone on the link it has room for all its bits again.
            randr --output "$s27b550" --set "max bpc" 12
        fi
        if [ -n "$u28d590" ]; then
            u28d590_mode="$u28d590_mode --primary"
            layout="--output eDP-1 --auto"
        else
            layout="--output eDP-1 --auto --primary"
        fi
        note "bringing up U28D590 on ${u28d590:-nothing}, S27B550 on ${s27b550:-nothing};" \
            "the kernel has $(connectors connected) connected and $(connectors enabled) lit," \
            "X shows $(lit_in_x) lit; dock USB at $(dock_usb)"

        # Where X shows a picture the kernel is not sending, start from off in X as well, so
        # that the two agree before anything is asked of either: every output it shows, not
        # only the two found above, because one left lit by a monitor that has not come back
        # fails the layout for the one that has. Otherwise leave what is lit alone: applying
        # the layout over it changes only what differs.
        # shellcheck disable=SC2046  # a list of outputs
        if [ "$(shown_in_x | wc -l)" -gt "$(connectors enabled)" ]; then
            turn_off $(shown_in_x)
        else
            turn_off $(shown_in_x disconnected)
        fi

        off=""
        expected=0
        # The U28D590 first: its waking is the one the hub takes worst.
        add "$u28d590" left eDP-1 "$u28d590_mode" || return 1
        # From here on the layout holds the S27B550, which shares the link at 6 bits.
        [ "$s27b550_mode" = --auto ] || narrow=$s27b550
        add "$s27b550" left "${u28d590:-eDP-1}" "$s27b550_mode" || return 1
        [ "$expected" -gt 0 ] || return 0
        # The hub has also been seen to drop the link ten seconds after the last monitor
        # came up, so keep watching for a while once everything is on.
        settle 30 || return 1

        # Profiles are loaded per lit display, and ~/.xinitrc did that before these were.
        python "$eridu_root/helper/apply_icc.py"
        return 0
    }

    failures=0
    suspect=0
    absent=0
    note "watching; the kernel has $(connectors connected) dock connectors"
    # Whatever is lit at the start is lit in the layout and the modes X chose by itself.
    if [ "$(connectors connected)" -gt 0 ]; then
        bring_up || failures=1
        note "brought up, $failures failed"
    fi
    known=$(connectors connected)
    while :; do
        sleep 2
        xset q > /dev/null || exit 0  # the session has ended
        [ "$failures" -lt 3 ] || exit 0  # the dock is given up on
        ! asleep || continue

        connected=$(connectors connected)
        # The dock has gone, not merely reset: its connectors are back within seconds of that.
        if [ "$connected" -gt 0 ]; then absent=0; else absent=$((absent + 1)); fi
        if [ "$absent" = 5 ]; then
            # Asked of X, not remembered: the layout that named a primary may have failed.
            # shellcheck disable=SC2046  # a list of outputs
            turn_off $(shown_in_x disconnected)
            if ! xrandr --current | grep -q '^eDP-1 connected primary'; then
                note "the dock has gone; the panel is the primary monitor again"
                randr --output eDP-1 --primary
            fi
        fi

        wanted=0
        if [ "$connected" -gt "$(connectors enabled)" ]; then
            # A monitor that has just appeared, or one X shows as on and the kernel as off.
            # Not one that was turned off with xrandr: that is somebody's decision.
            if [ "$connected" -gt "$known" ] || [ "$(lit_in_x)" -gt "$(connectors enabled)" ]; then
                wanted=1
            fi
        fi

        if [ "$wanted" = 0 ]; then
            suspect=0
            known=$connected
        elif [ "$suspect" = 0 ]; then
            # Twice in a row before acting: waking from DPMS passes through this state too.
            suspect=1
        else
            if bring_up; then failures=0; else failures=$((failures + 1)); fi
            note "brought up, $failures failed in a row"
            suspect=0
            known=$(connectors connected)
            if [ "$failures" -ge 3 ] && command -v notify-send; then
                notify-send --urgency=critical "Dock monitors" \
                    "The dock dropped its display link three times in a row. Replug it, then run configuration/hardware/hosts/eridu.sh."
            fi
        fi
    done
) > /dev/null 2>&1 &
