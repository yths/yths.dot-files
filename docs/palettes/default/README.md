# Default Palette

The detailed colour reference for the theme this repository ships. Each PNG in this
directory is a flat colour swatch named after its hex code, used by the table below for
visual reference.

Written from `assets/default/palette.json`, which is the same file qtile and the patchers
read. Nothing regenerates it yet: it is rewritten by hand when the bundle changes, and
[palette-reference.md](../../palette-reference.md) holds the generated table.

The rows follow the file. The first twenty-five are the role tokens, which qtile and the
patchers draw with, all but the last: `highlight_variant` is the fill of a `highlight` block
under the pointer, and nothing here draws one. The twenty-six after them are the
[data colours](../../palette-semantics.md#the-data-colours) — six categorical colours, the
sequential scale and the diverging scale — which only something that draws a chart reads.
A hex code repeats among them as it does between `success` and `green_variant`: the low
end of the sequential scale and the middle of the diverging one are `surface`, the high end
of each is a categorical colour, and `categorical_3` is `magenta_variant`.

For the palette contract that all presets must honour (the tokens and how
consumers read them), see [../../palette-semantics.md](../../palette-semantics.md). For the reasoning behind it, see [../../notes.md](../../notes.md#palette-design).

| Name | light sRGB String | light sRGB Numeric | light Patch | dark Patch | dark sRGB Numeric | dark sRGB String |
| --------------- | -------------------- | --------------------- | -------------- | ------------- | -------------------- | -------------------- |
| background                   | `#fffaf9` | `(1.000, 0.980, 0.976)` | ![#fffaf9](fffaf9.png) | ![#141313](141313.png) | `(0.078, 0.075, 0.075)` | `#141313` |
| foreground                   | `#535151` | `(0.325, 0.318, 0.318)` | ![#535151](535151.png) | ![#d5d1d0](d5d1d0.png) | `(0.835, 0.820, 0.816)` | `#d5d1d0` |
| highlight                    | `#c20082` | `(0.761, 0.000, 0.510)` | ![#c20082](c20082.png) | ![#bb618e](bb618e.png) | `(0.733, 0.380, 0.557)` | `#bb618e` |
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
| highlight_variant            | `#9b0067` | `(0.608, 0.000, 0.404)` | ![#9b0067](9b0067.png) | ![#d784ab](d784ab.png) | `(0.843, 0.518, 0.671)` | `#d784ab` |
| categorical_1                | `#f73800` | `(0.969, 0.220, 0.000)` | ![#f73800](f73800.png) | ![#a7422a](a7422a.png) | `(0.655, 0.259, 0.165)` | `#a7422a` |
| categorical_2                | `#009993` | `(0.000, 0.600, 0.576)` | ![#009993](009993.png) | ![#3e6c69](3e6c69.png) | `(0.243, 0.424, 0.412)` | `#3e6c69` |
| categorical_3                | `#8a00e2` | `(0.541, 0.000, 0.886)` | ![#8a00e2](8a00e2.png) | ![#9166b6](9166b6.png) | `(0.569, 0.400, 0.714)` | `#9166b6` |
| categorical_4                | `#006460` | `(0.000, 0.392, 0.376)` | ![#006460](006460.png) | ![#8aaaa7](8aaaa7.png) | `(0.541, 0.667, 0.655)` | `#8aaaa7` |
| categorical_5                | `#6b4300` | `(0.420, 0.263, 0.000)` | ![#6b4300](6b4300.png) | ![#ebc8a0](ebc8a0.png) | `(0.922, 0.784, 0.627)` | `#ebc8a0` |
| categorical_6                | `#002d7e` | `(0.000, 0.176, 0.494)` | ![#002d7e](002d7e.png) | ![#b9c3ea](b9c3ea.png) | `(0.725, 0.765, 0.918)` | `#b9c3ea` |
| sequential_1                 | `#e3dfde` | `(0.890, 0.875, 0.871)` | ![#e3dfde](e3dfde.png) | ![#292828](292828.png) | `(0.161, 0.157, 0.157)` | `#292828` |
| sequential_2                 | `#c5c3c8` | `(0.773, 0.765, 0.784)` | ![#c5c3c8](c5c3c8.png) | ![#3c3c3e](3c3c3e.png) | `(0.235, 0.235, 0.243)` | `#3c3c3e` |
| sequential_3                 | `#aeafba` | `(0.682, 0.686, 0.729)` | ![#aeafba](aeafba.png) | ![#4c4c51](4c4c51.png) | `(0.298, 0.298, 0.318)` | `#4c4c51` |
| sequential_4                 | `#989bad` | `(0.596, 0.608, 0.678)` | ![#989bad](989bad.png) | ![#5c5d66](5c5d66.png) | `(0.361, 0.365, 0.400)` | `#5c5d66` |
| sequential_5                 | `#7d849f` | `(0.490, 0.518, 0.624)` | ![#7d849f](7d849f.png) | ![#707381](707381.png) | `(0.439, 0.451, 0.506)` | `#707381` |
| sequential_6                 | `#646f94` | `(0.392, 0.435, 0.580)` | ![#646f94](646f94.png) | ![#84889b](84889b.png) | `(0.518, 0.533, 0.608)` | `#84889b` |
| sequential_7                 | `#4b5b8b` | `(0.294, 0.357, 0.545)` | ![#4b5b8b](4b5b8b.png) | ![#969cb6](969cb6.png) | `(0.588, 0.612, 0.714)` | `#969cb6` |
| sequential_8                 | `#304683` | `(0.188, 0.275, 0.514)` | ![#304683](304683.png) | ![#a8b0d0](a8b0d0.png) | `(0.659, 0.690, 0.816)` | `#a8b0d0` |
| sequential_9                 | `#002d7e` | `(0.000, 0.176, 0.494)` | ![#002d7e](002d7e.png) | ![#b9c3ea](b9c3ea.png) | `(0.725, 0.765, 0.918)` | `#b9c3ea` |
| diverging_1                  | `#3672ff` | `(0.212, 0.447, 1.000)` | ![#3672ff](3672ff.png) | ![#485c97](485c97.png) | `(0.282, 0.361, 0.592)` | `#485c97` |
| diverging_2                  | `#698ae8` | `(0.412, 0.541, 0.910)` | ![#698ae8](698ae8.png) | ![#47547d](47547d.png) | `(0.278, 0.329, 0.490)` | `#47547d` |
| diverging_3                  | `#899ddc` | `(0.537, 0.616, 0.863)` | ![#899ddc](899ddc.png) | ![#434b66](434b66.png) | `(0.263, 0.294, 0.400)` | `#434b66` |
| diverging_4                  | `#a9b2d5` | `(0.663, 0.698, 0.835)` | ![#a9b2d5](a9b2d5.png) | ![#3c404f](3c404f.png) | `(0.235, 0.251, 0.310)` | `#3c404f` |
| diverging_5                  | `#c5c6d5` | `(0.773, 0.776, 0.835)` | ![#c5c6d5](c5c6d5.png) | ![#33343a](33343a.png) | `(0.200, 0.204, 0.227)` | `#33343a` |
| diverging_6                  | `#e3dfde` | `(0.890, 0.875, 0.871)` | ![#e3dfde](e3dfde.png) | ![#292828](292828.png) | `(0.161, 0.157, 0.157)` | `#292828` |
| diverging_7                  | `#e4c3bc` | `(0.894, 0.765, 0.737)` | ![#e4c3bc](e4c3bc.png) | ![#3f322f](3f322f.png) | `(0.247, 0.196, 0.184)` | `#3f322f` |
| diverging_8                  | `#eaa797` | `(0.918, 0.655, 0.592)` | ![#eaa797](eaa797.png) | ![#553932](553932.png) | `(0.333, 0.224, 0.196)` | `#553932` |
| diverging_9                  | `#f1866d` | `(0.945, 0.525, 0.427)` | ![#f1866d](f1866d.png) | ![#703f33](703f33.png) | `(0.439, 0.247, 0.200)` | `#703f33` |
| diverging_10                 | `#f6613e` | `(0.965, 0.380, 0.243)` | ![#f6613e](f6613e.png) | ![#8d4230](8d4230.png) | `(0.553, 0.259, 0.188)` | `#8d4230` |
| diverging_11                 | `#f73800` | `(0.969, 0.220, 0.000)` | ![#f73800](f73800.png) | ![#a7422a](a7422a.png) | `(0.655, 0.259, 0.165)` | `#a7422a` |
