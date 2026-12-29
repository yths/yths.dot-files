# `~/.config/config.json` Schema

The single configuration file that every downstream consumer (qtile, the patchers, manual tools) reads. Written by `install.py` from a theme bundle merged with what this machine decides, and rewritten at runtime by qtile alone: by the widgets when `state` changes, and by `shared/monitors.py` when the monitors do. The patchers only read it.

## Sample (abridged)

```json
{
  "name": "default",
  "monitors": {
    "HDMI-1": {
      "width": 3840, "width_mm": 620, "width_dpi": 157,
      "height": 2160, "height_mm": 345, "height_dpi": 159,
      "diagonal": 4405.81, "diagonal_mm": 709.52, "diagonal_dpi": 158,
      "scaling_factor": 1.58,
      "is_primary": true
    }
  },
  "font": {
    "size": 12,
    "family": "Atkinson Mono NF"
  },
  "palette": {
    "light": { "background": "#fffaf9", "foreground": "#535151", "highlight": "...", "notification": "...", "warning": "...", "surface": "..." },
    "dark":  { "background": "#141313", "foreground": "#d5d1d0", "highlight": "...", "notification": "...", "warning": "...", "surface": "..." }
  },
  "wallpapers": {
    "light":           "~/.config/qtile/wallpaper-light.png",
    "light-highlight": "~/.config/qtile/wallpaper-light-highlight.png",
    "dark":            "~/.config/qtile/wallpaper-dark.png",
    "dark-highlight":  "~/.config/qtile/wallpaper-dark-highlight.png"
  },
  "state": {
    "theme": "light",
    "condition": "normal",
    "theme_mode": "automatic",
    "audio_mode": "automatic"
  }
}
```

## Top-Level Fields

| Field | Type | Source | Read by |
|---|---|---|---|
| `name` | string | bundle `config.json#name` | `install.py --migrate`, to stay on the installed bundle; the login screen and the boot splash, which install under it (`installed_theme_name` in `helper/utils.py`) |
| `monitors` | object | `helper/screen_configuration.py` at install; `shared/monitors.py` in qtile whenever the monitors change | qtile (bar geometry, per-monitor scaling) |
| `font` | object | bundle `config.json#font`, or `setup.toml`'s `[desktop] fallback_font_family` at the bundle's size when fontconfig lacks the family (`helper/fonts.py`) | qtile, web-greeter (via `font_overrides`) |
| `palette` | object | bundle `palette.json`, with stand-ins for the greys the bundle predates (`helper/palette_tokens.py`) | qtile widgets, patchers reading by semantic role (e.g. `success`, `failure`) |
| `wallpapers` | object | rewritten by `install.py` to installed paths | qtile, web-greeter (via `wallpaper_key`) |
| `state` | object | initialised by `install.py`; mutated at runtime | qtile, patchers — drives the active light/dark variant |
| `symbols` | object | `helper/symbols.py` ASCII defaults, with the bundle's `config.json#symbols` merged over them | qtile widgets, plymouth, dunst, rofi, starship, web-greeter — see [symbols.md](symbols.md) |
| `strings` | object | `helper/symbols.py` ASCII defaults, with the bundle's `config.json#strings` merged over them | plymouth's boot messages, tmux, the bar's one widget with words |
| `bluetooth_devices` | object | bundle `config.json#bluetooth_devices`, copied as-is | the qtile bluetooth widget |

## Symbols and Strings

The two non-colour things a theme sets. Every default is ASCII so the desktop renders without
a Nerd Font; a bundle overrides what it cares about, and an override is partial — naming one
key keeps the rest. A value is either a string (one icon, one message) or a list (a ramp
indexed by a level, such as the battery's eleven rungs). See [symbols.md](symbols.md) for the
full vocabulary, what each key falls back to, and which file reads it.

`bluetooth_devices` maps a device's MAC address to the icon the bar draws for it, in either
case. A value naming a symbol key (`"bluetooth.headphones"`) resolves through the vocabulary,
so it keeps its ASCII fallback; any other value is drawn as written. A connected device the
block does not name is drawn as `bluetooth.device`.

```json
"bluetooth_devices": {
    "00:11:22:33:44:55": "bluetooth.headphones",
    "66:77:88:99:AA:BB": "\udb80\udf7d"
}
```

## Palette

`palette` is the only colour vocabulary downstream consumers read. Both `light` and `dark` keys are required; each maps to a dict of token name → hex string. The token set is closed — twenty-five role tokens and after them the data colours the bundle carries, the same in both modes — see [palette-semantics.md](palette-semantics.md) for the contract and what each token means.

## `state` Subfields

| Subfield | Values | Meaning |
|---|---|---|
| `theme` | `"light"` \| `"dark"` | which palette variant is currently active |
| `condition` | `"normal"` \| `"urgent"` | secondary state used to pick highlight wallpapers and emphasis colours |
| `theme_mode` | `"automatic"` \| `"manual"` | whether `theme` is allowed to flip on its own (driven by the `location` stream's sunrise/sunset) |
| `audio_mode` | `"automatic"` \| `"manual"` | whether the audio widget tracks the default output or stays on the output the user picked; defaults to `"automatic"` if absent |
| `audio_output` | a sink name | the output the audio widget stays on while `audio_mode` is `"manual"`; absent until one is picked, and not read in automatic mode |

The two `*_mode` keys answer the same question for different things — does this follow the system, or did the user pin it — so they share one name shape and one pair of values.

When `theme_mode` is `"automatic"`, qtile flips `theme` between `"light"` and `"dark"` on sunrise/sunset transitions. When `"manual"`, the user owns `theme` directly.

When `audio_mode` is `"automatic"`, the audio widget follows the default PipeWire/Pulse output's monitor source. Middle-click flips between the two modes: going manual keeps the output the meter is showing. Scrolling steps to the next output and makes the mode `"manual"` as well. Either way the output is written to `audio_output` by its sink name — the index changes whenever the sink is made again — so a restart of qtile comes back to it. While that output is away, a headset that is switched off, the default stands in and `audio_output` is left as it is; the meter goes back when the output returns. Microphone inputs are never captured.

> A configuration written before this rename used `mode` for `theme_mode`, and spelled `audio_mode`'s automatic value `"auto"`. `configuration/qtile/shared/state.py` translates both on read and persists the current form on the next write, so an existing file keeps working and migrates itself. Delete that translation once no machine is running an older file — it is tracked in [issues.md](issues.md).

## `monitors` Subfields

One key per output (e.g. `HDMI-0`, `eDP-1`). Values mirror what `screeninfo` exposes plus a derived `scaling_factor` (`diagonal_dpi / 100`, times `scale`). `scale` is how much larger than life things are to be on that monitor: `Super + Up` and `Super + Down` change it for the focused screen, and it is kept by the monitor's own name in `~/.config/monitor-scales.json`, which no install touches. A monitor that reports a wrong size is corrected from [`configuration/hardware/sizes.json`](../configuration/hardware/README.md#sizesjson). Used by qtile to size the bars, their text and the window gaps per monitor.

## Backup Behaviour

`install.py` backs up the existing `~/.config/config.json` to `~/.config/config.json.<unix-timestamp>.bak` before overwriting. Nothing else does: qtile rewrites the file in place when `state` or the monitors change.

## Adding a New Field

A new field should:

1. Be added to the bundle's `config.json` (so `yths.themes` produces it). A new colour is not a field here: it is a palette token, and [palette-semantics.md](palette-semantics.md#adding-a-new-token) has its own steps.
2. Be passed through `install.py`, on both paths. A plain install loads the bundle's config and writes it to `~/.config/config.json`; `migrate_configuration` rebuilds the file from the fields it names and drops every other, so a field it does not name is lost at the next `--migrate`. For runtime-detected values, add a step that fills the field after loading the bundle.
3. Be documented here, with a `Read by` row in the top-level table.

