#!/bin/sh
# Turns eridu's two docked monitors off and on again, once per boot, before the login form.
#
# The dock drops its monitors during many boots. The kernel then goes on with a list of who
# has which part of the link that the dock no longer shares, and X, changing one monitor at a
# time, never clears it: a monitor shows the wrong part of the desktop, and the login form is
# on none. With both off at once the list is empty, and it is built anew as they come back.
#
# They are dark for under a second. The dock drops both when the U28D590 has been dark for
# longer, so this looks for that for four seconds and does it again, three times at most.
#
# LightDM runs it as root once X is up (display-setup-script), waits for it to end before it
# starts the greeter, and stops the display if it fails. So it always succeeds, and nothing in
# it can wait forever. Without both monitors it does nothing. What it did:
#     journalctl -b -t lightdm-redraw-docked
done_file=/run/lightdm-redraw-docked
sysfs=/sys/class/drm

# How many external monitors are connected, or with "enabled" lit.
count() {
    for connector in "$sysfs"/card*-DP-*; do
        read -r state < "$connector/status" || continue
        [ "$state" = connected ] || continue
        if [ "${1:-}" = enabled ]; then
            read -r state < "$connector/enabled" || continue
            [ "$state" = enabled ] || continue
        fi
        echo "$connector"
    done 2>/dev/null | wc -l
}

note() {
    logger -t lightdm-redraw-docked -- "$*"
}

[ -e "$done_file" ] && exit 0
[ "$(count)" -ge 2 ] || exit 0
: > "$done_file"

for round in 1 2 3; do
    ticks=0
    while [ "$(count)" -lt 2 ]; do
        [ "$ticks" -lt 20 ] || { note "round $round: the monitors are gone"; exit 0; }
        sleep 0.25
        ticks=$((ticks + 1))
    done
    # The layout of 20-eridu-monitors.conf.
    answer=$(timeout 10 xrandr --output DP-2-5 --off --output DP-2-6 --off 2>&1
        timeout 10 xrandr --output DP-2-6 --primary --mode 1920x1080 --rate 60 --pos 1920x0 \
            --output DP-2-5 --mode 1920x1080 --rate 60 --pos 0x0 \
            --output eDP-1 --mode 1920x1080 --pos 3840x0 2>&1)
    [ -z "$answer" ] || note "xrandr: $answer"
    ticks=0
    while [ "$(count enabled)" -ge 2 ]; do
        [ "$ticks" -lt 16 ] || { note "round $round: both lit"; exit 0; }
        sleep 0.25
        ticks=$((ticks + 1))
    done
    note "round $round: dropped after about $((ticks / 4)) s"
done
exit 0
