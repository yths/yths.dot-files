# Issues

Open work only. An item is deleted when it is done; the commit that closes it says how, and
`git log -- docs/issues.md` keeps every entry that was ever here.

## Configurations

- [ ] Delete the legacy `state` translation in `configuration/qtile/shared/state.py`
    - (2026-08-29) `state.mode` became `state.theme_mode`, and `audio_mode`'s `"auto"` became
      `"automatic"`. `LEGACY_STATE_KEYS` and `LEGACY_MODE_VALUES` translate an older
      `~/.config/config.json` on read and the next write persists the new form. Remove both,
      and the note in `docs/config-schema.md`, once no machine runs a file written before.

- [ ] The `inhibit-bridge` tray icon does not render (needs a `dbus-fast` fix)
    - (2026-09-08) the bridge itself works: it holds `org.freedesktop.ScreenSaver` and opens a matching logind idle inhibitor for each inhibit taken, verified end to end with `systemd-inhibit --list`. Only the indicator is missing.
    - (2026-09-08) qtile reads `IconPixmap`, `AttentionIconPixmap` and `OverlayIconPixmap` from every StatusNotifier item. `inhibit-bridge` implements the first and answers the other two with a D-Bus error carrying no message body; `dbus_fast.errors.DBusError._from_message` reads `msg.body[0]` unconditionally and raises `IndexError`, which qtile reports as "Error starting StatusNotifierItem" and drops the item.
    - (2026-09-08) an error reply with no body is legal D-Bus, so the fix belongs in `dbus-fast`. qtile catching a non-`DBusError` around the optional icons would also do it. Nothing in this repository can close it.

- [ ] `assets/default/` carries stand-ins for the three newest greys
    - (2026-11-23) the palette gained `surface`, `surface_variant` and `foreground_muted`.
      The tracked bundle predates them: its three are the mixes `helper/palette_tokens.py`
      derives for an older bundle, written into the file.
    - (2026-12-05) the rewrite of yths.themes has no vocabulary of its own to fall behind:
      it takes the tokens from chromalytica, all twenty-four, and its contract test against
      this repository passes. What is left is a choice of colours, not a repair. The
      parameters that made this palette were never recorded, so a new one is new throughout,
      and the four wallpapers are redrawn with it, as one colour or a half-tone map:
      `uv run yths-themes` in yths.themes, on `default`, with a new palette. Until the
      rewrite is what `github.com/yths/yths.themes` holds, that repository still lists
      twenty-one.

- [ ] Three machines still name their colour profiles by output
    - (2026-12-05) `configuration/hardware/icc/displays.json` finds a profile by the
      monitor's own name, and eridu's three displays are recorded that way. assur, nippur and
      shuruppak remain under `hosts`, by output or index, because their monitors' names can
      only be read on them: run `python helper/apply_icc.py --list` there, move each entry to
      `monitors`, and delete `hosts` and the code that reads it once it is empty.

## Code

- [ ] Migration code for installs written by older versions
    - (2026-12-05) besides the `state` translation above: `helper/convert_palette.py`, the
      `palette.pkl` unlink in `install.py`, and the stand-in palette tokens completed in
      `config.py` and at install time. All can go once every machine has migrated.
