# Qtile Configuration

Everything qtile loads: the configuration it starts from, the bar cells it renders, and the
code those cells share — and, beside them, what is drawn on the desktop itself. `install.py` symlinks this whole directory to `~/.config/qtile/`, so
the installed configuration is these files, live — editing one here changes the running
desktop at the next restart.

## What Is Here

| Path | Holds |
|---|---|
| `config.py` | keybindings, groups, layouts, screens, and the bar's widget list |
| [`widgets/`](widgets/README.md) | one module per bar cell |
| [`shared/`](shared/README.md) | code the configuration needs that is not a bar cell, and what the desktop widgets share |
| [`desktop/`](desktop/README.md) | what is drawn on the desktop, under the windows; programs of their own, which qtile does not load |

`config.py` reads `~/.config/config.json` at startup for the palette, font and monitor
geometry, and opens one Redis connection pool that it passes to every cell. Cells never open
their own.

## Imports

`widgets` and `shared` resolve as plain imports — `import widgets.audio`,
`import shared.stream` — because qtile puts this directory on `sys.path` before loading
`config.py`. Neither needs an `__init__.py`, and neither is importable from outside a qtile
session without adding this directory to the path first. A program under `desktop/` is not
loaded by qtile, so it is started from this directory as a module, `python -m desktop.cpu`,
which puts the directory on the path the same way.

## When a Display Is Plugged In

`config.py` subscribes to qtile's `screen_change` hook. Every size here is derived from
monitor geometry, which was read once by `install.py`, so without that hook a new display got
the old one's scaling factor until somebody restarted qtile.

The hook coalesces the burst of events one hotplug raises, records the new layout, and
reloads only if it actually changed — a screen-change event fires for things that are not a
plug, and reloading on each would drop the bar for no reason. It also re-runs the patchers
that scale to the display, with `--no-reload`, because it reloads qtile itself a line later —
through `shared/screens.py`, which tries again if the reload fails while the outputs are still
moving, and then puts each monitor's own groups back on it.

## Restarting

```bash
qtile cmd-obj -o cmd -f restart
```

Configuration errors do not appear on screen: qtile falls back to its default configuration
and writes the traceback to `~/.local/share/qtile/qtile.log`. To check a change before
restarting, load it the same way qtile does:

```bash
cd ~/.config/qtile && python -c "import sys; sys.path.insert(0, '.'); import config"
```
