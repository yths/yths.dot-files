# Hardware-Specific Files

Everything here describes the author's particular monitors. Nothing in this directory
applies to another machine, and none of it is required — the desktop installs and runs
without it. It lives in one place so it is distinguishable from the per-application
configuration beside it, which *is* meant to be portable.

## `hosts/`

One shell fragment per machine, named for its hostname: the monitor layout (`xrandr`) and,
where `localectl` has not been given one, the keyboard (`setxkbmap`). `~/.xinitrc` sources
`hosts/$HOSTNAME.sh` before anything else starts, and a machine without one keeps X's own
defaults. Add a file for your machine, or none.

A fragment is usually three lines. eridu's gives the larger of its two docked monitors
2560x1440, which X does not start it in, and leaves a watcher running that lights both again
when the dock drops them, which it does whenever they wake. Its header has the details.

## `xorg.conf.d/`

Fragments for `/etc/X11/xorg.conf.d/`, which X reads when it starts. Each says in its own
header what it is for and how to install it; none is installed by `install.py`, since the
directory is root's.

`20-eridu-monitors.conf` starts eridu's two docked monitors at 60 Hz and side by side, with
the panel to their right. Its header says why that cannot wait for the login. It names the
outputs of one USB-C port, the one without the lightning symbol.

`30-keychron-q1-he.conf` gives one bluetooth keyboard the US international layout while
every other keyboard keeps the machine's. A layout that belongs to a keyboard goes here; one
that belongs to a machine goes in `hosts/`, or better, in `localectl set-x11-keymap`.

## `lightdm-redraw-docked`

A script and the LightDM setting that runs it, for eridu on its dock. After a boot the
monitors can show the wrong part of the desktop, with the login form on none; the script
turns both off and on again before the form appears, once per boot, in about five seconds.
The `.conf` says how to install both.

## `icc/`

Display calibration profiles, one per panel, generated with `displaycal`. `install.py`
symlinks this directory to `~/.config/icc/`, and `~/.xinitrc` runs
[`helper/apply_icc.py`](../../helper/apply_icc.py) at session start to load them.

Files are named `<panel>.icc` — lowercase, hyphen-separated, no version suffix. The name is
stable so that recalibrating a panel overwrites the same path and git carries the history;
a directory of `_v2`/`_v3` files cannot say which is current, which is what it used to be.

`displays.json` says which profile a display gets. `monitors` maps a monitor's own name to
its profile: the model name in its EDID (`U28D590`), or for a panel that carries none, its
maker and product code (`LGD0521`). A profile found that way follows the monitor to any
machine and any output. `hosts` is for a display that cannot be named so, as hostname to
`{display: profile}`, where the display is an xrandr output name or a dispwin index.
`--list` prints each connected display's name. Nothing here is required: a display with no
entry runs uncalibrated.

```bash
python helper/apply_icc.py --list          # what is connected, and what would apply
python helper/apply_icc.py                 # apply now (also run from ~/.xinitrc)
python helper/apply_icc.py --import-profile <file>.icc --display HDMI-1
touch ~/.config/icc/disabled               # run uncalibrated
```

Replace these with your own profiles, or ignore them: an uncalibrated display changes
nothing except how faithfully the palettes render.

## `sizes.json`

The real width and height in millimetres of monitors that report a wrong size, by the
monitor's own name, as in `icc/displays.json`. Every size on the desktop is scaled from
these. To check a monitor, press Super+m and hold a bank card against the rectangle: if it
is off, enter the size of the picture, measured or from the data sheet. The U28D590 is here because
it reports 607 mm in its 2560x1440 mode and is 620. qtile picks an edit up the next time the
monitors change, or after `./install.py`.

## `backlight.json`

The raw backlight level each machine's panel was calibrated at -- the value that measured
120 cd/m² in [Calibrating the Display](../../docs/install.md#calibrating-the-display) --
as hostname to `{device: level}`, where the device is the directory name under
`/sys/class/backlight/` or `"*"` for whichever one there is.

The bar's backlight cell shows the icon alone at that level (±1 point) and the offset in
percentage points of the range otherwise. A machine with no entry shows the plain level; one
with no backlight, nothing. Middle-click the cell to set the backlight back to that level
(`brightnessctl set <level>`); without an entry the click does nothing. qtile reads the file
at start, so restart it after an edit.

## `modprobe/`

`blacklist-nouveau.conf` keeps the `nouveau` driver off a laptop's secondary NVIDIA GPU. On
eridu (ThinkPad T480, GeForce MX150 / GP108) nouveau's probe in the initramfs reads
`fb: 0 MiB`, faults on the card's registers, hangs for a minute and then oopses in
`gp102_acr_wpr_patch`, about 62 s after power-on on every boot. A LUKS password typed
inside that minute waits behind it, so the boot appears stuck right after the password;
after a shutdown on a drained battery it can stay stuck past the oops until a power cycle.
The MX150 has no display outputs, so nothing is lost by leaving it without a driver.

Install it, only on a machine with this problem:

```bash
./bootstrap.sh --blacklist-nouveau        # as part of the install
# or, on a machine that already runs the desktop:
sudo install -m 0644 configuration/hardware/modprobe/blacklist-nouveau.conf /etc/modprobe.d/
sudo mkinitcpio -P
```

The rebuild matters: the `modconf` hook copies `/etc/modprobe.d/` into the initramfs, and
that is where the hang happens. Check with
`journalctl -b -k | grep -E 'nouveau|Oops'` after a reboot -- it should print nothing.
Undo by deleting `/etc/modprobe.d/blacklist-nouveau.conf` and rebuilding again.

## `edid/`

A corrected EDID dump for a monitor that reports its physical dimensions wrongly, which
throws off the DPI every scaling factor in this repository is derived from. One panel here
reported the wrong horizontal size.

Producing one, for a monitor that needs it:

```bash
# 1. Copy the monitor's own EDID; adjust the card and connector to match.
sudo cp /sys/class/drm/card1-HDMI-A-2/edid ~/edid_HDMI-A-2.bin

# 2. Correct the wrong field and save.
yay -S wxedid
wxedid ~/edid_HDMI-A-2.bin
```

Loading it means telling X to prefer the file over what the monitor reports. Find the
identifier of the connected output:

```bash
grep DFP- /var/log/Xorg.0.log        # look for the one marked connected
```

then copy the blob to `/etc/X11/` and add its identifier to the `Device` section of
`/etc/X11/xorg.conf`:

```
Section "Device"
    Option "CustomEDID" "DFP-3:/etc/X11/edid_HDMI-A-2.bin"
    Option "IgnoreEDID" "false"
    Option "UseEDID"    "true"
EndSection
```
