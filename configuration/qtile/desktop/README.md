# Desktop Widgets

What is drawn on the desktop itself: under every window, on every group, with the wallpaper
showing through. Where a bar cell in [../widgets/](../widgets/README.md) has room for an icon
and a few characters, a widget here has room for a graph.

One module per widget:

| Module | Shows | Read from |
|---|---|---|
| `sun.py` | when the sun rises and sets today, and the length of the day over the last year | the backend's `location` stream, once a minute |
| `portfolio.py` | what the portfolio is worth, day by day, against what was paid in | the backend's `portfolio` stream, once a minute |
| `body.py` | weight, fat and muscle over the last year, a chart each; other measurements when asked for | the backend's `withings` stream, every five minutes |
| `cpu.py` | CPU load over the last five minutes; not started with the session | `/proc/stat`, every two seconds |

What every widget has in common is not here but in [../shared/](../shared/README.md):
`desktop_window.py` holds the window, `desktop_mode.py` the modes and the colours, and
`level_chart.py` the chart a measure is drawn as.

## Running One

Each is a program of its own. Qtile does not load it; it starts it, once the bar is drawn:
`DESKTOP_WIDGETS` in [`shared/session.py`](../shared/session.py) lists the modules to
start and the arguments each is given, and a module taken out of the list is not started.
`cpu.py` is not in it: it is drawn where `sun.py` is, so it is run by hand, and in place
of that one.

A widget outlives a restart of qtile, so one that is running is left alone and not started
again. It is found by its process's name: a widget calls its own process `desk-sun`,
`desk-portfolio` or `desk-body`, where every one of them would otherwise be `python`. A
change to the list or to a widget's code therefore reaches a running widget only once it
has been stopped — `pkill -x desk-sun` — and qtile restarted, or at the next login.

By hand it is run as a module from the qtile directory, because that is what makes
`shared` resolve:

```bash
cd ~/.config/qtile
python -m desktop.sun                      # focused under the pointer only
python -m desktop.sun --focus-near 30      # ...and for the half hour before a sunrise or a sunset
python -m desktop.sun --pinned             # always drawn focused

python -m desktop.portfolio                    # under the sun's chart
python -m desktop.portfolio --focus-move 2     # ...and while the value moved 2 % since yesterday
python -m desktop.portfolio --focus-unusual    # ...and while that move is far from a usual day's
python -m desktop.portfolio --show-amounts     # with the value in euros; without, no amount is shown

python -m desktop.body                              # weight, fat and muscle, right of the other two
python -m desktop.body --show weight pulse systolic # these three instead, from the top down
python -m desktop.body --focus-unusual              # ...and while a measure's last week is far from a usual one

python -m desktop.cpu                      # where the sun's chart is: stop that one first
python -m desktop.cpu --focus-above 90     # ...and while the load is at 90 % or more
python -m desktop.cpu --focus-unusual      # ...and while the load is far from its recent norm
```

It runs until it is killed. Started by hand beside one that is running, a second copy
draws a second window under the first.

## The Three Modes

| Mode | When | Ground | Colours |
|---|---|---|---|
| unfocused | nothing below holds | the wallpaper alone: fully transparent | greys, and no text: `foreground_muted` for the lines the marks stand on, everything else `neutral` |
| focused | the pointer is over it, its condition is met, or every widget is called for | a card of `background` over the wallpaper | `foreground` text; `highlight`, `notification` and `warning` for what they mean; `blue` and `red_variant` for up and down |
| pinned | it was started pinned | as focused | as focused |

A widget never names a colour. It draws each mark with the role that says what the mark
means, as [palette-semantics.md](../../../docs/palette-semantics.md) has them, and the mode
decides what that role looks like: unfocused, every role but `text` is the same grey. The CPU
chart draws its level line as `up`, and as `highlight` while its condition is met — a level
that was passed is what to look at now, not something broken, so it is never `warning`.

An unfocused widget has no text. Its headline, the labels of its scales and of its time
axis and the note beside the headline are written once it is focused or pinned; until
then it is its line, its bars and its axes. `level_chart` holds the rule, for the chart
and for `level_chart.note`, which is what a widget writes its own few words with. A
widget that writes anything else asks `ink.lit` first.

Up and down are a direction and not a verdict, which is why they are two of the palette's
hues, which promise no meaning: blue, and the nearest the palette has to orange.

The pointer counts only on the part of the widget that is visible. Under another window it
is that window the pointer is on.

## All at Once

`mod+shift+d` calls for every widget: each is drawn focused, with its card and its text,
until the key is pressed again. A pinned widget is as it was, and a widget's own condition
goes on being judged, so a line that is `highlight` is still one whose condition holds.

The switch is a property on the root window, `_YTHS_DESKTOP_WIDGETS_CALLED`. The widgets
are programs of their own, and each already listens to the root window for a new
wallpaper, so a change of the property reaches all of them at once, as an event. A widget
started later reads it and is in step with the others. It is gone with the X server: no
session opens with the widgets lit.

Without the key it is `shared.desktop_window.toggle_called()`, or by hand:

```bash
xprop -root -f _YTHS_DESKTOP_WIDGETS_CALLED 32c -set _YTHS_DESKTOP_WIDGETS_CALLED 1
xprop -root -remove _YTHS_DESKTOP_WIDGETS_CALLED
```

## The Condition

What focuses a widget whatever the pointer is doing, for as long as it holds. It is judged
on the newest value at every sample, so the widget falls back at the first sample that no
longer meets it. Two kinds, both in `shared/desktop_mode.py`:

- **A level somebody chose:** `above(90)`, `below(10)`, and `beyond(0.02)` for a change of
  that size either way.
- **A level worked out from the widget's own history:** `unusual(least=25)` holds while
  the newest value is three standard deviations from the mean of the values before it, and
  at least `least` from it. It clears when the value goes back, or when it has stayed long
  enough to be what the history looks like.

A widget is given one as `focus_when`; `cpu.py` builds it from its command line.

The sun's is neither kind, and is its own: `--focus-near 30` holds for the half hour
before a sunrise or a sunset. It is judged by the clock and not by a value, so `sun.py`
works it out at every sample and has no `focus_when`.

## The Chart

`shared/level_chart.py` draws a measure as its level over time with its change under it, so
that one view says both where it stands and what happened lately:

| Mark | Shows |
|---|---|
| headline | the level now |
| line, on a scale that starts at zero | the level over the whole period; thicker over the recent one |
| thin grey line | what the level is compared with, if anything |
| bars from a zero line | the change over each stretch of time; stronger inside the recent period |
| two bars at the right | left, the change over the recent period; right, the change over a stretch of that length on average, across the whole period. Both on the bars' own scale, so the one can be held against the other: is lately better or worse than normal |
| five cells under each | which of the two it is, as a picture of the time axis: the last cell dark for the recent period, all five for the whole |
| a bracket beside each panel | the scale: its height is one round step, and its label says which |
| time axis | a tick per unit of time, heavy over the recent period, with that period's length under it |

It is laid out on a card of 880 by 600 pixels and scaled as a whole, so a widget's width
decides its height. What a measure decides is in `level_chart.Settings`: how long a step, a
bar and the recent period are, whether change is an amount or a ratio, what the level
is compared with, and how an amount beside a scale is written where a figure and a unit
is not how it is said.

For CPU load a step is two seconds, a bar ten, the recent period one minute and the whole
five. The level's scale ends at 100 % and does not stretch to the busiest moment, change is
in points and not a ratio, and the bars' scale does not go below five points a step, so an
idle machine's flicker stays small. With `--focus-above`, that level is the grey line.

The newest value is always at the right edge: a chart that is still filling grows in from
there.

## The Sun

`sun.py` is the same chart over the length of the day, with today's sunrise and sunset as
its headline.

- **The two times are the stream's.** The newest entry of the backend's `location`
  stream that was not looked up through a VPN, as the bar's cell reads it: behind a tunnel
  the position is the exit server's. They are the times the theme switches at, shown as a
  clock shows them, without the seconds. Beside them is what they come to: `8 h 15 min of
  daylight`.
- **The line is worked out, not read.** The stream has a position for every hour the
  machine was on, wherever it was, found from its IP address: one day's is two degrees
  north of the next day's, and a journey is in it as a jump of hours. So the chart is the
  length of each of the last 364 days at the latitude the machine is at now, from the
  sun's declination on that day. It is within a few minutes of the stream's own figure
  for today, which is less than a pixel of the line.
- **A bar per week**, the last four weeks as the recent period, and change counted per
  four weeks. Change is an amount, in hours and minutes, and so are the scales: a step is
  `5 h` beside the line and `30 min` beside the bars. Over a whole year the days end as
  long as they began, so the bar for the usual four weeks is flat, and the one beside it
  says how fast the days are changing now.
- **The bars' scale has a floor** of a quarter of an hour a step. Near the equator a week
  changes the day by a minute, and that stays small.
- **Past a polar circle** a day the sun does not rise on is none long and one it does not
  set on is 24 hours.
- **Now is the clock of the place**, in the timezone the stream names, which is the clock
  the two times are given on. `--focus-near` counts forwards only: the minutes after a
  sunset are not near it.

Times that are not today's say which day they are of, in place of the daylight, as
`notification`: `as of 16 Dec`, once the newest position that is the machine's own is more
than a day old. That is what a day behind a VPN looks like, and a backend that has
stopped looking, and the widget cannot tell the two apart.

It shows the times and the length. The longitude, the address the position was found
from and whether a VPN is up are in the stream and not drawn, and the system's timezone
is left to the bar's cell to move.

## The Portfolio

`portfolio.py` is the same chart over the backend's `portfolio` stream, which
[its notes](https://github.com/yths/yths.backend-service/blob/main/docs/notes.md) call the
record of the portfolio: an entry every five minutes, kept for about 300 days.

- **A value per day**, the last one written that day, and today's the newest there is. A
  day without an entry is worth what the day before was.
- **A bar per week**, the last four weeks as the recent period, and change counted per
  four weeks, as a ratio. At most 39 weeks are shown.
- **The grey line is what was paid in:** the value less the return the broker reports since
  the start. Its rise on a day is that day's deposit, which is left out of the day's
  change, so that money paid in is not counted as money earned.
- **The chart spans its width over the record there is**, however short. On its first day
  that is one dot; a bar appears with each full week. The backend's `backfill_portfolio.py`
  puts the days before the record started into the stream, from the broker's own history;
  a widget that is running has to be started again to read them.
- **The condition judges the day's change**, not the value: `--focus-move` a size somebody
  chose, `--focus-unusual` one worked out from the days before.

- **No amount is on the screen unless asked for.** The widget is in view of whoever stands
  near, so by default the headline is how far the value stands above what was paid in, in
  percent, and the level has no scale: its shape, and no figure. `--show-amounts` puts the
  value in euros in the headline and the scale's bracket beside the line.

A figure that is not current says so beside the headline, as `warning`: the reason the
backend gives when the broker has to be signed in to again, or since when there has been no
entry when the backend has stopped writing them.

It shows the value and one return. The split into securities and crypto, the broker's
valuation time and its returns over the other timeframes are in the stream and not drawn.

## The Body

`body.py` is the same chart once per measure, one under the other, over the backend's
`withings` stream:
[its notes](https://github.com/yths/yths.backend-service/blob/main/docs/notes.md) call it
the record of every measurement the account has, an entry per weigh-in and per blood
pressure reading. `--show` names the measures, from the top down:

| Name | Shows | From the stream's |
|---|---|---|
| `weight` | weight, in kilograms | `weight` |
| `fat` | fat, as a share of the weight | `fat_ratio` |
| `muscle` | muscle, as a share of the weight | `muscle_mass` over `weight` |
| `water` | water, as a share of the weight | `hydration` over `weight` |
| `bone` | bone, in kilograms | `bone_mass` |
| `pulse` | heart rate, in beats a minute | `heart_rate` |
| `systolic`, `diastolic` | blood pressure, in mmHg | `systolic`, `diastolic` |

Without `--show` it is `weight`, `fat` and `muscle`.

- **A value per day, on the line between two measurements.** A scale is stood on about
  once a week. A day between two weigh-ins is worth what the straight line between them
  gives it, so a week's change is spread over the week and not put on the morning it was
  noticed. The days since the newest measurement are worth the newest.
- **A bar per week**, the last four weeks as the recent period, and change counted per
  four weeks, over a year at most. Change is an amount in the measure's own unit:
  kilograms, points of a share, beats.
- **A share is of the weight of the same weigh-in.** The stream has muscle, water and bone
  in kilograms, and each entry holds the newest value of everything. After a weigh-in the
  scale got no composition from, that is the new weight beside last week's muscle, and no
  share is made of the two.
- **A day is the one the measurement was taken on**, here, not the one the backend learned
  of it on.
- **The bars' scale has a floor** — half a kilogram a step, half a point, five beats — so
  that the spread of the device and of the time of day stays small. `--focus-unusual` judges the
  change of the last week against the weeks before, counts nothing under twice that floor,
  and draws the line of the chart it holds for as `highlight`.
- **The headline is as exact as the device**: one decimal for a weight or a share, none
  for a pulse or a pressure.

A measure that has not been taken for more than two weeks says when it last was, beside
its headline, as `notification`: the line runs on level to today's edge whatever its age.
The reason the backend gives for having no measurements, when it has to be signed in to
again, is said once, on the first chart, as `warning`.

The charts are drawn 480 wide and not 660, so that three are about as tall as the two
other widgets together. `level_chart.Settings.label_size` keeps their small text nearly the
size it is there.

The stream has more than is charted: fat mass and fat-free mass in kilograms, height, and
the result of a check for atrial fibrillation. A device that measures more — visceral fat,
vascular age, pulse wave velocity, temperatures — has it published under the names the
backend's notes list, and a measure for it is a line in `MEASURES`.

## How a Widget Stays on the Desktop

- **Qtile does not manage the window.** It is created with override-redirect. Qtile gives a
  window of type `_NET_WM_WINDOW_TYPE_DESKTOP` no special place: it tiles it, focuses it and
  ties it to one group, like any other client. An unmanaged window stays where it was put, on
  every group.
- **It is at the bottom of the stack.** It is lowered once, before it is mapped. Qtile only
  restacks its own windows relative to each other, so nothing is ever put under it.
- **It paints the wallpaper itself.** Qtile leaves the pixmap it painted the wallpaper on in
  `_XROOTPMAP_ID` on the root window. The widget copies the piece under itself and reads it
  again whenever that property is rewritten. Being at the bottom, the wallpaper is all that
  is ever behind it, so this looks the same as a transparent window would, and needs no
  compositor.

It repaints at every sample, and at once when the pointer crosses it or the server reports
a part of it uncovered: the server keeps no copy of what a window drew.

## Following the Theme

The palette and the font family come from `~/.config/config.json`, the variant `state.theme`
names. The file is looked at again at every sample, so a theme switch reaches a running
widget within one interval, without a restart. A file that is missing, or a token that is
not a colour, is drawn in plain greys: the widget keeps running through an install.

## Writing One

Subclass `DesktopWidget` from `shared/desktop_window.py` and give it two methods; `cpu.py`
is the template.

```python
class Something(DesktopWidget):
    def sample(self) -> float | None:
        """The value to show next, or None for no reading this time."""

    def draw(self, ctx: cairo.Context, ink: desktop_mode.Ink) -> None:
        """Draw self.values with ink; the ground is already painted."""
        ctx.scale(self.rect.width / level_chart.CARD_WIDTH)
        level_chart.draw(ctx, self.values, SETTINGS, ink, attention=self.alert)


Something(Rect(40, 520, 660, 450), interval=5.0, history=SETTINGS.steps + 1, focus_when=desktop_mode.above(90)).run()
```

`self.values` holds what `sample` returned, oldest first, and `self.alert` whether the
condition holds for the newest. `draw` may draw anything; the chart is what there is so far.

## What Is Not Here Yet

Position and size are arguments in each module's `main`, not read from
`~/.config/config.json`, so a widget does not follow the monitor layout or its scaling,
and the three that are started sit where their modules put them: two one under the other
at the left edge, and the body's charts right of them. `cpu.py` puts itself where `sun.py`
is. Which are started, and with what, is a list
in the code and not a setting. The two summary figures of the chart appear nowhere as text.
