# Issues

Open work only. An item is deleted when it is done; the commit that closes it says how, and
`git log -- docs/issues.md` keeps every entry that was ever here.

## Configurations

- [ ] Delete the legacy `state` translation in `configuration/qtile/shared/state.py`
    - (2026-08-29) `state.mode` became `state.theme_mode`, and `audio_mode`'s `"auto"` became
      `"automatic"`. `LEGACY_STATE_KEYS` and `LEGACY_MODE_VALUES` translate an older
      `~/.config/config.json` on read and the next write persists the new form. Remove both,
      and the note in `docs/config-schema.md`, once no machine runs a file written before.

- [ ] The lock screen's password field reads as a graphics artefact
    - (2026-11-13) this concerns the field's appearance while entering a password, not stale
      text after a message transition. The renderer patch fixes the latter while preserving
      the existing 32-character cursor feedback.
    - (2026-09-26) `XSECURELOCK_PASSWORD_PROMPT=cursor` draws a 32-character row of
      underscores with a cursor jumping around inside it. Underscores are contiguous glyphs, so
      the row is an unbroken line at any size, and on 4K — doubly so on HDMI-0, downscaled 2:1
      by `.xinitrc` — it reads as a solid grey bar rather than as a text field.
    - (2026-09-26) not fixable by configuration: the 32 is hardcoded in xsecurelock's
      `auth_x11`, which exposes no width option. The levers are a different prompt mode,
      a patched build, or accepting it. `time` is the interesting alternative — upstream calls
      it the most secure mode, it keeps the keystroke feedback `cursor` was chosen for, and it
      is short enough not to form a bar — but it is a bare epoch timestamp, which is its own
      kind of odd. Left to a decision rather than changed unilaterally.

- [ ] The `inhibit-bridge` tray icon does not render (needs a `dbus-fast` fix)
    - (2026-09-08) the bridge itself works: it holds `org.freedesktop.ScreenSaver` and opens a matching logind idle inhibitor for each inhibit taken, verified end to end with `systemd-inhibit --list`. Only the indicator is missing.
    - (2026-09-08) qtile reads `IconPixmap`, `AttentionIconPixmap` and `OverlayIconPixmap` from every StatusNotifier item. `inhibit-bridge` implements the first and answers the other two with a D-Bus error carrying no message body; `dbus_fast.errors.DBusError._from_message` reads `msg.body[0]` unconditionally and raises `IndexError`, which qtile reports as "Error starting StatusNotifierItem" and drops the item.
    - (2026-09-08) an error reply with no body is legal D-Bus, so the fix belongs in `dbus-fast`. qtile catching a non-`DBusError` around the optional icons would also do it. Nothing in this repository can close it.

- [ ] `yths.themes` still holds the twenty-one-token vocabulary
    - (2026-11-23) the palette gained `surface`, `surface_variant` and `foreground_muted`,
      which chromalytica writes and `helper/palette_tokens.py` names. `ColorToken` in
      yths.themes lists the previous twenty-one, and its contract test reads this
      repository's `assets/default/palette.json`, so it fails until the enum carries the
      three. A bundle it exports without them still installs, on stand-ins.
    - (2026-11-23) `assets/default/` is such a bundle: its three newest greys are the
      stand-ins, written into the file. Regenerating it from chromalytica replaces them, and
      needs its four wallpapers redrawn for the new background.

- [ ] The VSCode light template is an export of classic Light+, not Light Modern
    - (2026-10-04) both templates come from the classic themes, while the patcher pins the
      Modern ones underneath. Light+ drew the activity bar dark in light mode, now worked
      around by letting the base theme decide `activityBar.*`. Re-exporting both templates
      from the Modern themes — with this repository's colour customisations switched off,
      or they end up in the export — would remove the workaround and the vintage mismatch.

- [ ] picom is installed and linked but never started
    - (2026-12-05) `setup.toml` lists the package and `install.py` links
      `configuration/picom/`, while the only line that starts it, in `.xinitrc`, is commented
      out. Start it or remove the package, the link and the directory.

- [ ] The keyboard layout on eridu follows one bluetooth address, polled
    - (2026-12-05) `configuration/hardware/hosts/eridu.sh` looks for the Keychron's address
      in `/proc/bus/input/devices` every two seconds and calls `setxkbmap`. An `InputClass`
      section in `/etc/X11/xorg.conf.d/` that matches the keyboard by product name and sets
      `XkbLayout` and `XkbVariant` gives the device its own layout with nothing running.
      Untested here.

- [ ] Colour profiles are keyed by hostname and output name
    - (2026-12-05) `configuration/hardware/icc/displays.json` needs four entries for eridu's
      two monitors because the dock renumbers its outputs. `eridu.sh` finds a monitor by the
      model name in its EDID; `helper/apply_icc.py` doing the same makes the map model to
      profile, with no hostnames in it.

- [ ] `configuration/xorg/.Xresources` is generated and tracked
    - (2026-12-05) `helper/patch_xorg.py` writes the average DPI of the connected monitors
      into it, so it differs per machine and per dock state and dirties the tree. Every other
      generated file is in `.gitignore`.
    - (2026-12-05) X reads it at login only, so docking or undocking leaves the session on
      the old DPI until `xrdb -merge ~/.Xresources`. The hotplug path in qtile's `config.py`
      could run that.

## Code

- [ ] Comments that narrate history
    - (2026-12-05) `CONTRIBUTING.md` keeps chronology out of comments. `git grep -i -E
      "used to|no longer|until now|once was|previously"` over the code, `.gitignore` and
      `pyproject.toml` finds 57 lines that tell it anyway. Comments and docstrings are 21 %
      of the Python lines, and about half of several modules under `shared/`.

- [ ] Migration code for installs written by older versions
    - (2026-12-05) besides the `state` translation above: `helper/convert_palette.py`, the
      `palette.pkl` unlink in `install.py`, and the stand-in palette tokens completed in
      `config.py` and at install time. All can go once every machine has migrated.

- [ ] Type hints are required and never checked
    - (2026-12-05) ruff's `ANN` rules demand annotations, and no type checker runs, so the
      `# type: ignore` comments in the tree answer to nothing. Add one to the gate or drop the
      comments.

- [ ] The bar's widgets repeat three arguments each
    - (2026-12-05) every widget in `config.py` is passed `symbols=SYMBOLS`, `r=r` and
      `fontsize=font_units(monitor)`. A wrapper would remove them, but
      `helper/list_palette.py` and `tests/test_widget_roles.py` read each colour keyword by
      the name of the call it is passed to, so they would need to follow.

## Documentation

- [ ] `configuration/xorg/README.md` describes an older `.xinitrc`
    - (2026-12-05) it speaks of per-host blocks inside the file and of blanking timeouts set
      there. The first are `configuration/hardware/hosts/<hostname>.sh` and the second are
      in `shared/session.py`.

- [ ] `configuration/qtile/shared/README.md` restates sixteen module docstrings by hand
    - (2026-12-05) the widget and helper lists are generated from docstrings by
      `helper/gendocs.py`; this one is written twice and maintained twice.

- [ ] `docs/palette-reference.md` records line numbers in `config.py`
    - (2026-12-05) any edit above a palette reference in `config.py` regenerates the block,
      so unrelated commits carry a diff of this file.

- [ ] Examples that restate a file's content
    - (2026-12-05) `configuration/hardware/README.md` shows `intel_backlight: 549` as
      eridu's entry and `backlight.json` holds 950.

## Tests and the Gate

- [ ] The commit gate takes two minutes
    - (2026-12-05) it runs the whole suite on every commit. The slowest tests are the fresh
      clone in `test_gendocs.py` (12 s), three bundle checks in `test_vsc.py` (9-10 s each)
      and `test_every_package_name_resolves_in_the_repositories_or_the_aur` (12 s), which
      needs the network. Mark the slow and the networked ones and run them before a push, or
      in CI, which this repository has none of.

- [ ] Tests that read untracked bundles
    - (2026-12-05) `test_vsc.py` runs over every `assets/*/palette.json`, the gitignored
      ones included, so the gate's result depends on what a machine has exported.

## Platform

- [ ] The session is X11 only
    - (2026-12-05) one DPI for monitors of different density is an X limit: the bars and
      text on eridu's external monitors are sized for an average. Wayland scales per output
      and qtile has a Wayland backend. Not assessed: the lock, the greeter, colour profiles
      and the dock workaround, all of which are X tools here.

- [ ] Two packages are carried as patched PKGBUILDs
    - (2026-12-05) `packages/nody-greeter` and `packages/python-colour-science`. Check
      whether the AUR builds have caught up, and whether the greeter is still maintained
      upstream.
