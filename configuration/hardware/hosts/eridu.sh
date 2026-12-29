# eridu: lays out the dock's monitors, and lights them again after the dock drops them.
# Sourced by ~/.xinitrc on this host only, it leaves a watcher running for the session.
#
# X starts both in 1920x1080, from ../xorg.conf.d/20-eridu-monitors.conf, and the login screen
# keeps that. The session has the U28D590 in 2560x1440. The two share a link of 63 slots, and
# that mode takes 44 of them, so the S27B550 gives: 6 bits per channel instead of 8 and a mode
# with less blanking bring it from 28 slots to 18, still at 60 Hz. It has to be narrow before
# the U28D590 is set, or the driver takes the bits from the U28D590 instead.
#
# The DockCase dock restarts its display side about 1.5 seconds after the U28D590 wakes from
# standby, so after every blank. It returns with new kernel connectors, X goes on reporting
# the old ones as on, and both monitors stay black. Left like that the whole dock restarted
# 14 to 28 seconds later, USB included. Turning the outputs off and on again brings them
# back: the U28D590 has not slept long by then, so waking it does no harm. It can take two
# rounds, about 17 seconds in all.
#
# Only monitors that the dock has dropped or that were just plugged in are lit. One turned
# off with xrandr stays off. After three failed rounds the watcher waits for a replug.
#
#     journalctl -t eridu-monitors                    what it saw and did
#     sh configuration/hardware/hosts/eridu.sh        start it by hand

# ~/.xinitrc has set this by the time it sources the file; run by hand, $0 is the file.
eridu_root=${DOTFILES_ROOT:-$(cd "$(dirname "$0")/../../.." && pwd)}

eridu_note() {
    logger -t eridu-monitors -- "$*"
}

eridu_xrandr() {
    eridu_answer=$(xrandr --current "$@" 2>&1) || eridu_note "xrandr $*: $eridu_answer"
}

# Light both monitors in the session's layout. Off first, for two reasons: X enlarges the
# desktop only while they are off, and after a drop it still believes they are on and would
# take the layout as no change. They are dark for about a second, too short for the U28D590
# to fall asleep. The panel is placed twice because the first time does not always stay.
eridu_layout() {
    xrandr --query > /dev/null 2>&1  # has X read the modes of a connector that is new
    xrandr --newmode 1920x1080R2 133.32 1920 1928 1960 2000 1080 1097 1105 1111 \
        +hsync -vsync 2> /dev/null  # there already, after the first time
    eridu_xrandr --output DP-2-5 --off --output DP-2-6 --off
    # A connector the dock has brought back has forgotten both of these.
    eridu_xrandr --addmode DP-2-5 1920x1080R2
    eridu_xrandr --fb 6400x1440 --output DP-2-5 --set "max bpc" 6
    eridu_xrandr --fb 6400x1440 --output eDP-1 --mode 1920x1080 --pos 4480x0
    eridu_xrandr --fb 6400x1440 --output DP-2-5 --mode 1920x1080R2 --pos 0x0
    eridu_xrandr --fb 6400x1440 --output DP-2-6 --primary --mode 2560x1440 --pos 1920x0
    eridu_xrandr --fb 6400x1440 --output eDP-1 --mode 1920x1080 --pos 4480x0
}

# At login, before qtile starts. Not when they are in it already, for a start by hand, and
# not without the dock. Should the dock drop them here, the watcher lights them again.
if [ "$(xrandr --query | grep -c '^DP-2-[56] connected')" = 2 ] &&
    ! xrandr --current | grep -q '^DP-2-6 connected primary 2560x1440+1920+0'; then
    eridu_layout
fi

(
    exec 9>> "${XDG_RUNTIME_DIR:-/tmp}/eridu-monitors.lock"
    # The watcher of a session that has just ended needs a moment to notice.
    flock -w 5 9 || exit 0

    # The kernel's names of the connected DisplayPort monitors, or with "enabled" of those that
    # are lit. From sysfs, because X's own answer is the one that goes stale.
    connectors() {
        for connector in /sys/class/drm/card*-DP-*; do
            read -r state < "$connector/status" || continue
            [ "$state" = connected ] || continue
            if [ "${1:-}" = enabled ]; then
                read -r state < "$connector/enabled" || continue
                [ "$state" = enabled ] || continue
            fi
            echo "${connector##*/}"
        done 2> /dev/null
    }

    count() {
        connectors "${1:-}" | wc -l
    }

    # Light both monitors and see that they stay lit.
    relight() {
        for round in 1 2 3; do
            ticks=0
            while [ "$(count)" -lt 2 ]; do
                [ "$ticks" -lt 40 ] || { eridu_note "round $round: the monitors are gone"; return 1; }
                sleep 0.25
                ticks=$((ticks + 1))
            done
            eridu_layout
            ticks=0
            while [ "$(count enabled)" -ge 2 ]; do
                if [ "$ticks" -ge 40 ]; then
                    eridu_note "round $round: both lit"
                    return 0
                fi
                sleep 0.25
                ticks=$((ticks + 1))
            done
            eridu_note "round $round: dropped after about $((ticks / 4)) s"
        done
        return 1
    }

    eridu_note "watching: $(count) connected, $(count enabled) lit"
    lit_as=""  # the connectors both monitors were last lit on
    gone=0     # seconds without them
    given_up=0
    while sleep 1; do
        settings=$(xset q) || exit 0  # the session has ended
        now=$(connectors)
        if [ "$(count)" -lt 2 ]; then
            lit_as=""
            gone=$((gone + 1))
            # A drop is over within seconds; this is the cable.
            [ "$gone" -lt 5 ] || given_up=0
            continue
        fi
        gone=0
        if [ "$(count enabled)" -ge 2 ]; then
            lit_as=$now
            continue
        fi
        [ "$now" != "$lit_as" ] && [ "$given_up" = 0 ] || continue
        case $settings in *"Monitor is On"*) ;; *) continue ;; esac

        eridu_note "the dock's monitors are connected but not lit"
        if relight; then
            lit_as=$(connectors)
            # Their colour profiles went with the old connectors.
            python "$eridu_root/helper/apply_icc.py"
        else
            given_up=1
            eridu_note "giving up until the dock is replugged"
            notify-send --urgency=critical "Dock monitors" \
                "They could not be lit again. Unplug the dock for ten seconds and replug it."
        fi
    done
) > /dev/null 2>&1 &
