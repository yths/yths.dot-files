# picom

A compositor configuration that nothing installs or starts: the desktop runs without a
compositor. It is kept so that turning one on is three lines and not a configuration to
write again.

To use it:

1. Add `"picom"` to the `core` group under `[packages]` in [setup.toml](../../setup.toml).
2. Add `("picom", "~/.config/picom", "picom")` to `STATIC_INSTALLS` in
   [install.py](../../install.py), and `"picom": "compositor"` to `PURPOSE` in
   [helper/list_configured.py](../../helper/list_configured.py).
3. Start it before the window manager: `picom -b` on the line above `qtile start` in
   [configuration/xorg/.xinitrc](../xorg/.xinitrc).

Then `./bootstrap.sh` installs the package and links the directory.
