#!/bin/sh
# Lock the screen.
#
# Bound to mod+Home and to XF86ScreenSaver in qtile, and run by xss-lock when the X
# idle timer fires, when systemd asks for a session lock, and before suspend.
#
# The colours and the font come from `environment`, which helper/patch_lock.py generates from
# the active palette on every theme switch. This script holds no appearance of its own, so a
# theme change reaches the lock screen without touching it.

set -eu

environment="${XDG_CONFIG_HOME:-$HOME/.config}/lock/environment"
[ -f "$environment" ] && . "$environment"

# A machine whose monitors must not be powered down says so with this file, for as long as
# that holds: eridu's dock does not survive its monitors waking, see
# configuration/hardware/hosts/eridu.sh. The lock then covers the screen without blanking
# it. A marker and not a second file of settings: nothing in it is read, so nothing a
# machine's own setup writes there can keep the lock from starting. Only under
# XDG_RUNTIME_DIR, which is the user's own; unset, there is no place to trust.
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -e "$XDG_RUNTIME_DIR/lock/displays-stay-lit" ]; then
    export XSECURELOCK_BLANK_TIMEOUT=-1
fi

# Do not override an explicitly selected renderer.
if [ -z "${XSECURELOCK_AUTH:-}" ] && [ -x /usr/lib/xsecurelock/auth_x11_feedback ]; then
    export XSECURELOCK_AUTH=/usr/lib/xsecurelock/auth_x11_feedback
fi

# exec, not a subshell: xss-lock tracks this process to know whether the screen is still
# locked, and a wrapper that outlived the locker would leave it thinking it is.
exec xsecurelock
