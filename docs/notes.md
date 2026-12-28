# Notes

Long-lived concepts. For the whole-system picture, start with [architecture.md](architecture.md). For semantic token meanings, see [palette-semantics.md](palette-semantics.md). For the `~/.config/config.json` shape, see [config-schema.md](config-schema.md).

## Theme System

A theme is a bundle under `assets/<name>/` written by [yths.themes](https://github.com/yths/yths.themes), shipping a `config.json` manifest, a `palette.json`, and four wallpapers. The palette is not yths.themes' own: [chromalytica](https://github.com/yths/chromalytica) generates it, and the bundle carries the file as chromalytica wrote it. [architecture.md](architecture.md#the-theme-bundle-lifecycle) traces what happens to one from the generator through to a running desktop; the contract below is the layout a bundle has to satisfy for that to work.

One bundle is tracked: `assets/default/`, which ships with this repository. Every other one is somebody's own — written beside it and gitignored, so `git status` stays clean while `install.py --theme <name>` treats it exactly like the tracked one. Discovery is by the presence of a `config.json`, not by the directory being committed.

Presets share the semantic token names (see [palette-semantics.md](palette-semantics.md)); only the concrete colors differ between them.

## Theme-Bundle Contract with yths.themes

`yths.themes` writes into `assets/<name>/` of the checkout it is pointed at, where `<name>` is the
bundle's directory *and* the `name` in its manifest — the two are written from one value, so a
bundle can be identified from a file listing rather than by opening the JSON inside it. The
layout is the contract `install.py` reads:

```text
assets/<name>/
  config.json                       # name, font, wallpapers, state, and optionally
                                    # symbols, strings and bluetooth_devices
  palette.json                      # {mode: {token: hex}} — the colours everything downstream reads
  wallpapers/
    wallpaper-light.png
    wallpaper-light-highlight.png
    wallpaper-dark.png
    wallpaper-dark-highlight.png
  wallpapers.json                   # optional: which renderer drew them, and at what size
  chromalytica.toml                 # optional: the parameters that made the palette
```

`install.py` reads neither of the last two. They are the generator's own record: the style
to draw the wallpapers in again when the colours change, and the parameters the palette came
from.

The boot splash and the login screen are not part of a bundle. `helper/patch_plymouth.py`
renders the splash from the palette at bootstrap, from `configuration/plymouth/theme/`,
and `helper/patch_web_greeter.py` fills each login theme's variables from its own role map on
every theme switch — so neither needs anything from the generator beyond the palette, and the
`plymouth/` directory and `web-greeter-handoff.json` the contract used to list had no reader.

Any change to this schema needs to land in both repositories at once.

`palette.json` is a plain object — `{"light": {token: hex}, "dark": {token: hex}}` — and
nothing else. `install.py` loads it straight into `~/.config/config.json` under `palette`, on a
machine that has no theme generator installed, so anything needing a library to load is
unreadable here. It is JSON rather than the pickle it once was because bundles arrive from
another tool, and unpickling a file runs whatever code it holds; a bundle exported before the
change converts once with `python helper/convert_palette.py assets/<name>`, which refuses any
pickle that is more than plain data.

The file is chromalytica's `out/palette.json`, unchanged: twenty-five role tokens and after
them the data colours the bundle carries, in a fixed order, the same in both modes. The
vocabulary is in
[palette-semantics.md](palette-semantics.md) and in
[`helper/palette_tokens.py`](../helper/palette_tokens.py); chromalytica holds the same tuple
and has a contract test that reads this repository's tracked bundle, and
`tests/test_palette_tokens.py` holds that bundle to the tuple from this side. A bundle
exported before the three surface greys is given stand-ins for them at install time rather
than refused, and one exported before `highlight_variant` is installed without it:
[palette-semantics.md](palette-semantics.md#a-bundle-from-before-the-newest-tokens) says
why.

Of the manifest, `install.py` consumes `name`, `font` and — since the symbol vocabulary —
the optional `symbols` and `strings` blocks. `font` is the family and the size the whole
desktop derives from; it is kept as the bundle has it unless this machine lacks the family,
and then `setup.toml`'s fallback takes over at the bundle's size. The two vocabulary blocks
are merged over the ASCII defaults in [`helper/symbols.py`](../helper/symbols.py) rather
than read as values. A bundle that omits them gets a desktop that renders without a Nerd
Font, which is the point of shipping ASCII as the default rather than as a fallback somebody
has to select. See [symbols.md](symbols.md). The optional `bluetooth_devices` block, which
maps a device's MAC address to the icon the bar draws for it, is copied as it is; see
[config-schema.md](config-schema.md). The tracked `assets/default/` carries none, since MAC
addresses belong to somebody's devices. `yths.themes` sets every symbol and every string in
a bundle it writes. It does not ask for devices: a theme keeps the `bluetooth_devices` of
the theme it was started from. These five are the only load-bearing keys.

Everything else it derives. It detects `monitors` from the hardware,
loads `palette` from `palette.json`, links `wallpapers` from the bundle's own `wallpapers/`
directory, and takes `state` from [setup.toml](../setup.toml), so the manifest's own
`wallpapers` and `state` are descriptive rather than load-bearing —
they show the format and nothing reads them. Keep them consistent with
[config-schema.md](config-schema.md) regardless: a manifest that disagreed with the schema is
what made the "copy a bundle's `config.json` into place" recipe silently unusable. A bundle
carries no `monitors` block at all, for the same reason — it recorded the geometry of the
machine that generated the theme, which no reader ever consulted.

## qtile Widgets

The widgets under `configuration/qtile/widgets/` each render a small status segment. Nine of the ten read one Redis stream populated by [yths.backend-service](https://github.com/yths/yths.backend-service); `service_state.py` reports whether that service is running and so polls `systemctl` directly, since it cannot ask the service it monitors whether it is alive. Most inherit from `libqtile.widget.base.BackgroundPoll` so the poll runs off the qtile event loop; a few (e.g. `audio`) use `InLoopPollText` because they need to integrate with a callback running on its own thread.

A widget's module name is the Redis stream it reads, as the backend's job module that writes it is named too. A stream is read under its one name only; a backend old enough to publish OBS state as `stream` rather than `broadcast` leaves that cell empty until it is updated.

Connection settings come from `BACKEND_REDIS_HOST` / `BACKEND_REDIS_PORT` / `BACKEND_REDIS_DB` environment variables — the same ones the backend service reads. If Redis is unreachable at qtile startup, the widgets silently fall back to empty values.

For the widget-development pattern, see [../configuration/qtile/widgets/README.md](../configuration/qtile/widgets/README.md).

### Available widgets

<!-- BEGIN: WIDGETS -->
*Generated by `helper/gendocs.py` — edits between the markers are overwritten. Change the source it reads from instead.*

- **audio** — Qtile widget: audio level visualisation.
- **backlight** — Qtile widget: screen backlight, as its deviation from this machine's calibrated level.
- **bluetooth** — Qtile widget: connected bluetooth devices and their battery levels.
- **broadcast** — Qtile widget: OBS broadcast and recording state.
- **claude_usage** — Qtile widget: Claude session and weekly usage limits.
- **location** — Qtile widget: IP-derived geolocation with current sunrise/sunset.
- **power_supply** — Qtile widget: AC/battery state.
- **service_state** — Qtile widget: indicator that toggles when a systemd user unit is active.
- **updates** — Qtile widget: outstanding pacman updates count.
- **vpn** — Qtile widget: VPN connection state with country/city.
<!-- END: WIDGETS -->

## Palette Design

A colour draws the eye by how far it stands from what surrounds it, which on this desktop is
the background and the text. That distance is the palette's one hierarchy: `highlight`
stands furthest from both, the outcome tokens next, then `warning`, then `notification`, and
plain text not at all — so what a colour means and how hard it pulls agree, and the order
survives being seen out of the corner of an eye at the edge of a bar.
[palette-semantics.md](palette-semantics.md) says what each of those tokens is for;
chromalytica's report shows the distances it chose them by.

The two modes are mirror images. A token keeps its role and its hue across a theme switch
and stands as far from the dark background as it did from the light one, which is what keeps
it recognisable.

One colour gives way to a second demand. What has focus is a filled `highlight` block with
`background` text on it, and that text has to read, so chromalytica moves the dark
`highlight` off its mirrored place, lighter, until the pair reaches the contrast its
parameters ask for: 4.5:1 and a margin of 0.1. The light `highlight` is past it where it
stands.

`highlight_variant` is chosen after that, among the other colours of the `highlight` hue:
the most salient one that `background` text reads on at the contrast asked of `highlight`
and that every viewer, with or without a colour vision deficiency, can tell from
`highlight`. It keeps its mirrored place in both modes.

The shipped `default` bundle is such a palette, made from chromalytica's proposed
parameters. `assets/default/chromalytica.toml` records them, and `chromalytica generate`
makes the same `palette.json` from that file.

The visual reference, with swatches and sRGB values for every token in both modes, is at
[palettes/default/README.md](palettes/default/README.md).
