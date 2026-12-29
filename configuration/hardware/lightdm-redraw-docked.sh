#!/bin/sh
# Switches to a text console and back, once per boot, when the login form is up.
#
# After a boot on eridu's dock the first X shows the wrong part of the desktop on some
# monitors and the login form on none. Ctrl+Alt+F3 and back puts that right, and this does
# the same. Why the first start goes wrong is not known; see docs/issues.md.
#
# It waits for the greeter: switching before there was one left the mouse pointer missing on
# two of the three monitors after login.
#
# LightDM runs it as root once X is up (display-setup-script), waits for it to end before it
# starts the greeter, and stops the display if it fails. So the work is done in the
# background and the script itself always succeeds. Without an external monitor it does
# nothing.
done_file=/run/lightdm-redraw-docked
[ -e "$done_file" ] && exit 0
grep -qx connected /sys/class/drm/card*-DP-*/status 2>/dev/null || exit 0
: > "$done_file"

(
    tries=0
    until pgrep -u lightdm -f nody-greeter >/dev/null; do
        tries=$((tries + 1))
        [ "$tries" -ge 30 ] && exit 0
        sleep 1
    done
    sleep 8
    login=$(fgconsole) || exit 0
    [ "$login" -ge 7 ] || exit 0
    timeout 5 chvt 3
    sleep 3
    timeout 5 chvt "$login"
) </dev/null >/dev/null 2>&1 &
exit 0
