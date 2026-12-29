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

- [ ] Three machines still name their colour profiles by output
    - (2026-12-05) `configuration/hardware/icc/displays.json` finds a profile by the
      monitor's own name, and eridu's three displays are recorded that way. assur, nippur and
      shuruppak remain under `hosts`, by output or index, because their monitors' names can
      only be read on them: run `python helper/apply_icc.py --list` there, move each entry to
      `monitors`, and delete `hosts` and the code that reads it once it is empty.

- [ ] The dock drops its link, and nothing says why
    - (2026-12-05) eridu's DockCase dock lost and regained its DisplayPort link repeatedly:
      ninety-five reloads of qtile in one morning.
    - (2026-12-29) both monitors hold when X starts them at 60 Hz and side by side
      (`configuration/hardware/xorg.conf.d/20-eridu-monitors.conf`) and the session does not
      have X read them again: 21 minutes, then a second login. Before, a login with 35 such
      readings in 12 seconds lost the dock. One login each way, so not proof. Lit again in
      a running session they dropped within seconds, every time it was tried.
    - (2026-12-29) three of the day's boots lost it before X or the login screen ran, and had
      it back seconds later.
    - (2026-12-29) the U28D590 waking is what does it. Dark for 25 seconds and lit again, with
      the S27B550 lit throughout, it lost the dock 1.5 seconds later, twice out of twice;
      the S27B550, tried once, did not. After a second or so of dark nothing drops. The
      dock reports nothing first. The monitor's DisplayPort 1.1 instead of 1.2 makes no
      difference; its power saving and automatic source were off already. Not tried: another
      DisplayPort cable, and the monitor over HDMI.
    - (2026-12-29) `hosts/eridu.sh` lights them again after a drop: two blanks and a replug
      came back by themselves, in one round or two. The cause remains, and the U28D590
      runs at 1920x1080.

- [ ] eridu's first X after a boot shows monitors the wrong part of the desktop
    - (2026-12-29) the login form is then on none of them, though it runs, and the desktop is
      wrong after login too. Ctrl+Alt+F3 and back puts it right.
      `configuration/hardware/lightdm-redraw-docked.sh` does that once per boot: two boots,
      both right. Switching before the greeter runs lost the pointer on two monitors.
    - (2026-12-29) the cause is not known. `Option "Primary"` in `20-eridu-monitors.conf` has
      X drive the monitors from other pipes than the boot splash did. Without it the form
      shows, on the panel, but both docked monitors show the left one's picture, and the
      dock's payload table (DPCD 0x2C0) has no slots for the S27B550 where the driver has
      1-28. The splash and X use the same mode, so a change of mode is not what loses them.
    - (2026-12-29) tried, and the dock dropped within seconds of X starting, once each:
      TearFree off, and having the console take over before X starts.

- [ ] Delete `shared/unchecked_requests.py` once qtile stops calling `UnmapWindowUnchecked`
    - (2026-12-27) `python-xcffib` 1.11.0 dropped the `__getattr__` that answered every
      `<Request>Unchecked` name, and qtile 0.37.1 unmaps a window by one, in
      `backend/x11/window.py`. `configuration/qtile/shared/unchecked_requests.py` puts it
      back as the configuration loads. 1.10.0 was the last version that answered by itself.
    - (2026-12-27) not checked: whether a qtile newer than 0.37.1 still calls the name. Once
      the installed one does not -- `grep -rn Unchecked /usr/lib/python3*/site-packages/libqtile`
      finds nothing -- delete the module, its test and the call in `config.py`.

- [ ] A chord names the wrong monitor
    - (2026-12-05) the descriptions and chord names in `config.py` number the monitors in
      the order `config.json` records them; the screens they act on are in qtile's order,
      primary first. With an external primary the Chord cell says `eDP-1` while the key
      moves the external monitor. The keys act on the right screens; only the text is wrong.
      Reported by review, not reproduced here.

- [ ] `config.py` has start-up fallbacks that cannot work
    - (2026-12-05) with no `~/.config/config.json` it falls back to `{"font_size": 10}` and
      raises `KeyError` on the next line, and nothing reads `font_size`. `except
      ImportError: r = None` lets a missing `redis` through to the widgets, which import it
      unconditionally. Either make them work or let the first error speak.

- [ ] `lock.sh` does not start the locker when `environment` is malformed
    - (2026-12-05) it runs under `set -eu` and sources the generated file before `exec
      xsecurelock`, and `patch_lock.py` writes the values unescaped inside double quotes. A
      value holding `$word`, or a line cut short, ends the script before the locker starts,
      which is the opposite of what `configuration/lock/README.md` promises. Reported by
      review from a copy of the script; the palette and font names written today hold neither.

- [ ] A reading of the wrong type stops the location cell, and with it the theme switch
    - (2026-12-05) `poll()` validates the timezone for `follow` and then hands the raw value
      to `_now`, which catches a bad name but not a `TypeError`; a sunrise carrying an offset
      fails the comparison the same way. `widgets/audio.py` has the gap for a `volume` of
      `null`. The backend publishes strings and numbers today, so both are latent.

- [ ] VSCode's syntax colours after the legibility floor
    - (2026-12-05) holding code to 4.5:1 on the editor moved the dark theme's keywords from
      `#9166b6` to the paler `#d5b7eb`, and in the light theme class names and numbers both
      land on `warning`. Readable, and less distinct than the stock themes. A lower floor
      for syntax colours, or a re-pick that keeps two rules apart, would change it.

- [ ] The README's screenshots show the dark `highlight` of the palette before this one
    - (2026-12-27) the palette moved its dark `highlight` from `#b85e8b` to `#bb618e` and
      gained the data colours, and the screenshots were not retaken: `gendocs.py` says so on
      every run until they are. What they show wrongly is that colour, three steps of 255 a
      channel, and the selected tab's title in the dark browser, which is no longer set bold
      now that it reads at 4.5:1 without. The data colours are on no screen.
    - (2026-12-27) `python helper/capture_tour.py` took none where it was tried, a machine
      with the NVIDIA driver: `Xvfb` from `xorg-server-xvfb` 26.1.0 aborts as it starts
      inside the sandbox, in `libnvidia-egl-gbm.so.1` of `nvidia-utils` 620.85.02, so every
      capture fails at its first frame with `Failed to open X display`. Started in the same
      sandbox with
      `__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json` the server
      comes up. Not checked: whether the programs it then hosts draw as they did, and
      whether the staged environment is the place for that variable.
    - (2026-12-28) the palette gained `highlight_variant`, which nothing here draws: the
      screenshots are as far from the palette as they were, and no further.

## Code

- [ ] Migration code for installs written by older versions
    - (2026-12-05) besides the `state` translation above: `helper/convert_palette.py`, the
      `palette.pkl` unlink in `install.py`, and the stand-in palette tokens completed in
      `config.py` and at install time. All can go once every machine has migrated.

- [ ] The reload reports success whatever happened
    - (2026-12-05) `reload_applications` drops every return code, so "All configurations
      reloaded" is printed when `qtile ... restart` failed. `patch_vsc.main` returns 0 when
      its template is missing, so `patch_all` counts VSCode as patched. `mark_installed`'s
      result is ignored by both system patchers, and an unmarked directory is never removed.

- [ ] Tests that would pass with the code they name deleted
    - (2026-12-05) four assert that `patch_plymouth.theme_source(<name>)` is the source
      directory, and it ignores its argument (`test_bundles.py`, three in
      `test_plymouth.py`). `test_migrate.py` has one that compares two literals.
      `test_helpers.py` and `test_setup.py` hold the same test of the dependency table.
      `test_setup.py` looks for the words "boot" and "python" anywhere in `bootstrap.sh`.
      `test_patchers.py` and `test_migrate.py` each read source text where they mean
      behaviour. `test_bundles.py` and `test_setup.py` disagree on whether `theme = ""`,
      which `setup.toml` documents, is allowed.

- [ ] Small dead code
    - (2026-12-05) `GREYS` in `palette_tokens.py` and `HEX_RE` in `list_palette.py` are read
      only by tests. `EXCLUDED_FILES` in `list_dependencies.py` excludes a file that imports
      nothing third-party, for a reason `pyproject.toml` contradicts. `theme_source` in
      `patch_plymouth.py` takes a parameter it does not use. `patch_vsc.py` keeps `--name`,
      `--output-path`, `--palette-path` and `--method`, which no caller or document passes,
      and two `None if lookup_colors is None` branches that cannot be taken. The `RUF003`
      ignore in `pyproject.toml` suppresses nothing today.

- [ ] Docstrings the code has moved on from
    - (2026-12-05) `patch_kitty.py` says kitty's watcher is the whole reload, and
      `patch_configurations.py` signals it because that was unreliable. `patch_tmux.py`,
      `patch_starship.py` and `patch_dunst.py` say they rewrite the installed file in place;
      each reads its template. `list_symbols.py`, and three lines `list_palette.py` prints,
      say the palette is the active install's; it is the configured bundle's.
      `patch_rofi.py` counts two mode prompts of three. In qtile: comments above
      `widgets/location.py`'s and `widgets/service_state.py`'s classes describe glyph tables
      that are no longer there, `config.py` says the vocabulary is reached through
      `REPOSITORY_ROOT` above a plain import, and `config.py` and `shared/session.py` call
      the reload after a monitor change a restart.

- [ ] `helper/README.md` states a module shape ten modules do not have
    - (2026-12-05) "nothing but `sys.exit(main())`" under the guard, with an exemption for
      leaf patchers that the next section then instructs; eight patchers open the file and
      call their function there, and `list_keybindings.py` and `list_symbols.py` print.
      The same file says every `list_<subject>.py` feeds a generated block (`list_themes.py`
      does not), that two patchers install (`patch_timezone` is a third), and that no
      installer helper copies, in a list that includes `install_credentials`.
      `shared/README.md` says a module with one user belongs in that widget, and
      `timezone`, `glyph_centre` and `glyph_gap` each have one; `widgets/README.md` gives
      `InLoopPollText` to the audio cell alone, and two more use it. Decide the rule, then
      bring either the modules or the text to it.

- [ ] A bundle from before `highlight_variant` is given nothing for it
    - (2026-12-28) the role is in the vocabulary for what draws a primary action under the
      pointer, and nothing here does: `READ_ELSEWHERE` in `tests/test_list_palette.py`
      names it. A bundle exported before it installs and is patched as before, without the
      key and without a word, and `DERIVED` has no mix for it, because no mix of two tokens
      promises what chromalytica chooses it by. The first patcher or widget to read it by
      name fails on such a bundle at every theme switch. Decide before that one lands: a
      stand-in after all, a refusal that says to export the theme again, or `highlight`
      where the token is absent.

- [ ] `docs/palettes/default/` is written by hand
    - (2026-12-05) the swatch page and its images follow `assets/default/palette.json` only
      when somebody rewrites them. A generated block for the table and a writer for the
      swatches, run by `gendocs.py`, would make the bundle the only thing to change.

- [ ] `./bootstrap.sh --dry-run` outside a clone
    - (2026-12-05) the clone is only printed in a dry run, and the next step reads
      `setup.toml` from it, so the script stops there under `set -e`. Reported by review,
      not run.
