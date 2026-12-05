# Default Palette

The detailed colour reference for the theme this repository ships. Each PNG in this
directory is a flat colour swatch named after its hex code, used by the table below for
visual reference.

Written from `assets/default/palette.json`, which is the same file qtile and the patchers
read. Nothing regenerates it yet: it is rewritten by hand when the bundle changes, and
[palette-reference.md](../../palette-reference.md) holds the generated table.

For the palette contract that all presets must honour (the tokens and how
consumers read them), see [../../palette-semantics.md](../../palette-semantics.md). For the reasoning behind it, see [../../notes.md](../../notes.md#palette-design).

| Name | light sRGB String | light sRGB Numeric | light Patch | dark Patch | dark sRGB Numeric | dark sRGB String |
| --------------- | -------------------- | --------------------- | -------------- | ------------- | -------------------- | -------------------- |
| background                   | `#fffaf9` | `(1.000, 0.980, 0.976)` | ![#fffaf9](fffaf9.png) | ![#141313](141313.png) | `(0.078, 0.075, 0.075)` | `#141313` |
| foreground                   | `#535151` | `(0.325, 0.318, 0.318)` | ![#535151](535151.png) | ![#d5d1d0](d5d1d0.png) | `(0.835, 0.820, 0.816)` | `#d5d1d0` |
| highlight                    | `#c20082` | `(0.761, 0.000, 0.510)` | ![#c20082](c20082.png) | ![#b85e8b](b85e8b.png) | `(0.722, 0.369, 0.545)` | `#b85e8b` |
| success                      | `#00893f` | `(0.000, 0.537, 0.247)` | ![#00893f](00893f.png) | ![#619168](619168.png) | `(0.380, 0.569, 0.408)` | `#619168` |
| failure                      | `#a82300` | `(0.659, 0.137, 0.000)` | ![#a82300](a82300.png) | ![#e68770](e68770.png) | `(0.902, 0.529, 0.439)` | `#e68770` |
| notification                 | `#004946` | `(0.000, 0.286, 0.275)` | ![#004946](004946.png) | ![#b5cecb](b5cecb.png) | `(0.710, 0.808, 0.796)` | `#b5cecb` |
| red                          | `#7a230e` | `(0.478, 0.137, 0.055)` | ![#7a230e](7a230e.png) | ![#ffb6a5](ffb6a5.png) | `(1.000, 0.714, 0.647)` | `#ffb6a5` |
| green                        | `#015223` | `(0.004, 0.322, 0.137)` | ![#015223](015223.png) | ![#b4d4b4](b4d4b4.png) | `(0.706, 0.831, 0.706)` | `#b4d4b4` |
| blue                         | `#00455d` | `(0.000, 0.271, 0.365)` | ![#00455d](00455d.png) | ![#b7ccd9](b7ccd9.png) | `(0.718, 0.800, 0.851)` | `#b7ccd9` |
| cyan                         | `#004946` | `(0.000, 0.286, 0.275)` | ![#004946](004946.png) | ![#b5cecb](b5cecb.png) | `(0.710, 0.808, 0.796)` | `#b5cecb` |
| magenta                      | `#4b007f` | `(0.294, 0.000, 0.498)` | ![#4b007f](4b007f.png) | ![#d5b7eb](d5b7eb.png) | `(0.835, 0.718, 0.922)` | `#d5b7eb` |
| yellow                       | `#505100` | `(0.314, 0.318, 0.000)` | ![#505100](505100.png) | ![#d3d2a3](d3d2a3.png) | `(0.827, 0.824, 0.639)` | `#d3d2a3` |
| warning                      | `#8b5901` | `(0.545, 0.349, 0.004)` | ![#8b5901](8b5901.png) | ![#c9a375](c9a375.png) | `(0.788, 0.639, 0.459)` | `#c9a375` |
| red_variant                  | `#cf2e00` | `(0.812, 0.180, 0.000)` | ![#cf2e00](cf2e00.png) | ![#c6624a](c6624a.png) | `(0.776, 0.384, 0.290)` | `#c6624a` |
| green_variant                | `#00893f` | `(0.000, 0.537, 0.247)` | ![#00893f](00893f.png) | ![#619168](619168.png) | `(0.380, 0.569, 0.408)` | `#619168` |
| blue_variant                 | `#0079a0` | `(0.000, 0.475, 0.627)` | ![#0079a0](0079a0.png) | ![#65879a](65879a.png) | `(0.396, 0.529, 0.604)` | `#65879a` |
| cyan_variant                 | `#007e79` | `(0.000, 0.494, 0.475)` | ![#007e79](007e79.png) | ![#628986](628986.png) | `(0.384, 0.537, 0.525)` | `#628986` |
| magenta_variant              | `#8a00e2` | `(0.541, 0.000, 0.886)` | ![#8a00e2](8a00e2.png) | ![#9166b6](9166b6.png) | `(0.569, 0.400, 0.714)` | `#9166b6` |
| yellow_variant               | `#808200` | `(0.502, 0.510, 0.000)` | ![#808200](808200.png) | ![#8e8e52](8e8e52.png) | `(0.557, 0.557, 0.322)` | `#8e8e52` |
| neutral                      | `#83807f` | `(0.514, 0.502, 0.498)` | ![#83807f](83807f.png) | ![#908d8c](908d8c.png) | `(0.565, 0.553, 0.549)` | `#908d8c` |
| foreground_variant           | `#383737` | `(0.220, 0.216, 0.216)` | ![#383737](383737.png) | ![#fffaf9](fffaf9.png) | `(1.000, 0.980, 0.976)` | `#fffaf9` |
| surface                      | `#e3dfde` | `(0.890, 0.875, 0.871)` | ![#e3dfde](e3dfde.png) | ![#292828](292828.png) | `(0.161, 0.157, 0.157)` | `#292828` |
| surface_variant              | `#cac6c5` | `(0.792, 0.776, 0.773)` | ![#cac6c5](cac6c5.png) | ![#3f3e3e](3f3e3e.png) | `(0.247, 0.243, 0.243)` | `#3f3e3e` |
| foreground_muted             | `#6b6969` | `(0.420, 0.412, 0.412)` | ![#6b6969](6b6969.png) | ![#b0adac](b0adac.png) | `(0.690, 0.678, 0.675)` | `#b0adac` |
