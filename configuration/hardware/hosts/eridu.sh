# eridu: lights the dock's monitors again after the dock drops them. Sourced by ~/.xinitrc on
# this host only, it leaves a watcher running for the session.
#
# X lays the monitors out by itself, from ../xorg.conf.d/20-eridu-monitors.conf. But the
# DockCase dock restarts its display side about 1.5 seconds after the U28D590 wakes from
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

(
    exec 9>> "${XDG_RUNTIME_DIR:-/tmp}/eridu-monitors.lock"
    # The watcher of a session that has just ended needs a moment to notice.
    flock -w 5 9 || exit 0

    note() {
        logger -t eridu-monitors -- "$*"
    }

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

    # Light both monitors, as 20-eridu-monitors.conf has them, and see that they stay lit.
    relight() {
        for round in 1 2 3; do
            ticks=0
            while [ "$(count)" -lt 2 ]; do
                [ "$ticks" -lt 40 ] || { note "round $round: the monitors are gone"; return 1; }
                sleep 0.25
                ticks=$((ticks + 1))
            done
            # X still believes they are on, and would take the layout as no change.
            answer=$(xrandr --output DP-2-5 --off --output DP-2-6 --off 2>&1 &&
                xrandr --output DP-2-6 --primary --mode 1920x1080 --rate 60 --pos 1920x0 \
                    --output DP-2-5 --mode 1920x1080 --rate 60 --pos 0x0 \
                    --output eDP-1 --mode 1920x1080 --pos 3840x0 2>&1)
            [ -z "$answer" ] || note "xrandr: $answer"
            ticks=0
            while [ "$(count enabled)" -ge 2 ]; do
                if [ "$ticks" -ge 40 ]; then
                    note "round $round: both lit"
                    return 0
                fi
                sleep 0.25
                ticks=$((ticks + 1))
            done
            note "round $round: dropped after about $((ticks / 4)) s"
        done
        return 1
    }

    note "watching: $(count) connected, $(count enabled) lit"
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

        note "the dock's monitors are connected but not lit"
        if relight; then
            lit_as=$(connectors)
            # Their colour profiles went with the old connectors.
            python "$eridu_root/helper/apply_icc.py"
        else
            given_up=1
            note "giving up until the dock is replugged"
            notify-send --urgency=critical "Dock monitors" \
                "They could not be lit again. Unplug the dock for ten seconds and replug it."
        fi
    done
) > /dev/null 2>&1 &
