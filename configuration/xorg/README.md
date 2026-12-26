# X Session Startup

The two files that start and configure the X session: `.xinitrc`, which runs when X starts,
and `.Xresources`, which holds the display DPI. `install.py` symlinks both into the home
directory; only `.xinitrc` is tracked.

## `.xinitrc`

Runs at session start, in this order: merge X resources and keymaps, run whatever
`/etc/X11/xinit/xinitrc.d/` provides, source this machine's monitor and keyboard layout,
load display colour profiles, start the polkit agent, and finally `qtile start`. The
blanking timeouts and the screen locker are qtile's to start, so that a session begun from
the login screen gets them too.

Monitor arrangement and keyboard layout are the two things that differ between the machines
this repository is installed on. They live in
[`../hardware/hosts/<hostname>.sh`](../hardware/README.md), which this file sources when
there is one for the machine; the rest is shared.

Colour profiles are loaded by `helper/apply_icc.py`, which exits 0 in every failure case, so
an uncalibrated or misconfigured display can never stop a session from starting.

## `.Xresources`

One line, `Xft.dpi`, and it is generated rather than edited: `helper/patch_xorg.py` writes
the average DPI across the detected monitors on every theme switch and whenever a monitor is
plugged in or removed, and hands it to the running X server, so programs started after a
dock or undock get the new DPI. Editing it by hand lasts until the next one.

## Correcting a Monitor That Lies About Its Size

Some monitors report wrong physical dimensions in their EDID, which throws off the DPI above
and every scaling factor derived from it. The fix is a corrected EDID blob, and it lives with
the other machine-specific files: see
[../hardware/README.md](../hardware/README.md).
