# btop Configuration

Every file in this directory is generated, except this one. Nothing else here is source, and
an edit made here survives until the next theme switch.

`install.py` symlinks this directory to `~/.config/btop/`, so what btop reads *is* this
directory. The generated files are gitignored for the same reason kitty's are: a day/night
switch rewrites them twice a day.

| File | Written by |
|---|---|
| `themes/palette.theme` | `helper/patch_btop.py` — every colour btop draws, from the active palette |
| `btop.conf` | `helper/patch_btop.py` — the settings that select that theme |

## Changing Something

Edit `helper/patch_btop.py`, then apply it:

```bash
python helper/patch_btop.py
```

A setting that is not palette-derived goes in that script's `BASE_SETTINGS` dict, in
btop.conf's own syntax. Changing it from btop's options menu lasts until btop exits: the
patcher sets `save_config_on_exit = False`, because otherwise btop rewrites `btop.conf`
with every setting it has, through the symlink and into this repository.

## One Thing to Know

btop watches neither file. A theme switch sends every running btop `SIGUSR2`, btop's own
"reload the configuration from disk", and the theme is read again with it. The theme keeps
one name, `palette`, whatever the palette is, so `btop.conf` never changes between switches.
Only the colours in the file it names do.
