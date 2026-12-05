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
      ninety-five reloads of qtile in one morning. The watcher now recovers and writes what
      it tried to the journal (`journalctl -t eridu-monitors`), and a reload that fails
      halfway is tried again, so the desktop survives it. The cause is still unknown: outputs
      X kept lit after their monitor had gone fit what was seen, and that is not proof.

- [ ] `F2` opens a mixer nothing installs
    - (2026-12-05) `config.py` binds `F2` to a scratchpad running `pulsemixer`. No group of
      `setup.toml` has it, and eridu does not either, so the key opens a terminal that
      closes. Add it to `optional`, or drop the key and the scratchpad.

- [ ] The bar draws three cells that cannot show anything
    - (2026-12-05) `widget.Prompt` waits for `lazy.spawncmd()`, which no key calls since the
      launcher became rofi. `chords_colors` has an entry for a chord named `launch`, and no
      chord is. A second `widget.Chord` further along the same bar draws an active chord's
      name twice. `docs/palette-reference.md` lists the colours of the first two as in use.

- [ ] A chord names the wrong monitor
    - (2026-12-05) the descriptions and chord names in `config.py` number the monitors in
      the order `config.json` records them; the screens they act on are in qtile's order,
      primary first. With an external primary the Chord cell says `eDP-1` while the key
      moves the external monitor. The keys act on the right screens; only the text is wrong.
      Reported by review, not reproduced here.

- [ ] `audio_mode = "manual"` remembers that it is manual, not which output
    - (2026-12-05) the audio cell passes its own `device_id` in manual mode, and `config.py`
      gives it none, so after a restart manual follows the default sink exactly as automatic
      does. `docs/config-schema.md` says it stays on the output the user picked.
      `last_active_sink` is assigned in three places and read in none.

- [ ] The Claude cell waits for failures the backend no longer reports
    - (2026-12-05) `AUTH_FAILURES` in `widgets/claude_usage.py` names `no_credentials`,
      `token_expired`, `http_401` and `http_403`; yths.backend-service now publishes
      `no_config`, `no_cache`, `bad_response` and `other_account`. The broken-sign-in
      drawing, its `claude.dead` symbol and the `warning_color` it is given are unreachable
      until the two agree on the reasons.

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

## Code

- [ ] Migration code for installs written by older versions
    - (2026-12-05) besides the `state` translation above: `helper/convert_palette.py`, the
      `palette.pkl` unlink in `install.py`, and the stand-in palette tokens completed in
      `config.py` and at install time. All can go once every machine has migrated.

- [ ] `~/.config/config.json` is replaced in two steps
    - (2026-12-05) `write_configuration` in `install.py` renames the live file away and then
      writes the new one, and `--migrate` runs on a desktop whose widgets read and write that
      file: one that looks in between finds nothing and drops its change. A migration also
      reads the file, works for a while, and writes back, so a state change in that window is
      lost. `shared/state.py` and `helper/bluetooth_icon.py` already write to a temporary
      file and replace. `patch_vsc.py` writes VSCode's `settings.json` in place the same way.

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
      which `setup.toml` documents, is allowed. And nothing tests the idle guard or the
      screen-change handler in `config.py`, which is where two of this month's defects were.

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

- [ ] `docs/palettes/default/` is written by hand
    - (2026-12-05) the swatch page and its images follow `assets/default/palette.json` only
      when somebody rewrites them. A generated block for the table and a writer for the
      swatches, run by `gendocs.py`, would make the bundle the only thing to change.

- [ ] `./bootstrap.sh --dry-run` outside a clone
    - (2026-12-05) the clone is only printed in a dry run, and the next step reads
      `setup.toml` from it, so the script stops there under `set -e`. Reported by review,
      not run.
