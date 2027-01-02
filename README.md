# sys-stat-widgets

Desktop widgets for Windows 11 in slim strips of glass: CPU with the busiest programs, memory, GPU, drives, network, a round
clock, a month calendar with your events, and the limits and use of Claude Code. Put them in groups, each with its own design,
at any side of any display, or floating.

![Three groups: Performance in Wide, Time in Dials, Claude in Panels](docs/images/groups.png)

Four designs: Sliver (64 px wide), Dials (104 px), Panels (136 px) and Wide (300 px, with more figures).

| Sliver | Dials | Panels | Wide |
|---|---|---|---|
| ![Sliver](docs/images/strip-sliver.png) | ![Dials](docs/images/strip-dials.png) | ![Panels](docs/images/strip-panels.png) | ![Wide](docs/images/strip-wide.png) |

Graphs and meters can show the load by color, between two colors you choose:

![The four designs with colors by load](docs/images/colors.png)

What it does is in [docs/spec.md](docs/spec.md), how it works in [docs/architecture.md](docs/architecture.md). What is still to be
confirmed is in [TODO.md](TODO.md).

## Install

In PowerShell:

```powershell
irm https://github.com/bmanc2000/sys-stat-widgets/releases/latest/download/install.ps1 | iex
```

This installs sys-stat-widgets for you, adds it to the Start menu and starts it. **Run it again to update:** a running sys-stat-widgets is closed
first and started again, and settings are kept. It needs no admin rights. It needs the internet, and gets
[uv](https://docs.astral.sh/uv/) if the PC has none, Python 3.14 and Qt. An older uv is kept as it is.

**Or update from the app:** *Check for updates* on the General page of the settings, then *Update to ...*. A window shows the progress
and closes when it is done. sys-stat-widgets asks GitHub for a new version only when you click there, never by itself.

**From winfo.** Up to 1.0 this app was called winfo. The same line replaces it: settings, sign-ins, history, start at login and
Claude Code's status line are taken over, and winfo is removed.

**With options.** `iex` can't take any, so make a script block of the script:

```powershell
& ([scriptblock]::Create((irm https://github.com/bmanc2000/sys-stat-widgets/releases/latest/download/install.ps1))) -StartAtLogin
```

| Option | What it does |
|---|---|
| `-StartAtLogin` | Also start sys-stat-widgets when you sign in |
| `-NoStart` | Don't start it now |
| `-Wheel <file>` | Install this wheel |
| `-Uninstall` | Remove sys-stat-widgets, its shortcuts and its line in Claude Code's settings |

**From a file.** Download `install.ps1` and the wheel (`sys_stat_widgets-*.whl`) from a
[release](https://github.com/bmanc2000/sys-stat-widgets/releases) into one folder, or run `task build` and copy the `dist` folder. There:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

The options are the same. **From this folder:** `task install`, or `task install -- -StartAtLogin`.

**Uninstall:** run it with `-Uninstall`, either way. If Claude Code's status line is sys-stat-widgets', it is taken out of Claude Code's
`settings.json` first, after keeping a copy; if that fails the script says so and goes on. Another program's stays. Settings
stay in `%LOCALAPPDATA%\sys-stat-widgets`; delete that folder too if you don't want them. If Google Calendar is connected, click
*Disconnect* in settings before you uninstall.

Uninstalling leaves uv, the Python it downloaded and its download cache, as other programs may use them. To remove them
too, if nothing else does:

```powershell
uv cache clean                # downloads
uv python uninstall 3.14      # the Python that uv installed
Remove-Item "$env:USERPROFILE\.local\bin\uv.exe", "$env:USERPROFILE\.local\bin\uvx.exe"   # uv, if this script installed it
```

With a uv older than 0.9, write `uv tool run uv@latest` in place of `uv` in the first two, and keep your own uv.

## Use

- **Move:** drag the strip. It slides along its edge and stays where you drop it; pull it away to undock it. Near an edge an
  outline shows where it will dock. Slide along an edge into the corner to keep that direction. Anywhere else it floats.
- **Groups:** gadgets can be in up to eight strips, each with its own name, design and place. A new sys-stat-widgets starts with *Performance*,
  *Time* and, where Claude Code is used, *Claude*. Change them in settings, or click *Arrange in groups* there to get these.
- **Toolbar:** appears beside a strip while the pointer is on it: move, next design (right-click: the one before), upright or
  flat (while it floats), layer, read Claude's numbers now, settings.
- **Right-click** on a strip brings it to the front and opens a menu: layer, design, settings, hide.
- **Layers:** *On top of windows*; *Normal window*, which others can cover and a click brings forward; *Reserve screen space*, for a docked
  strip, where maximized windows stop beside it.
- **Colors:** choose *By load* on the Performance page of the settings, then one of six pairs of colors or two of your own, and
  which gadgets use them. Claude's limits have a pair of their own on the Claude page.
- **Other time zones:** choose up to three on the Calendar page of the settings. Wide shows them beside the clock, and every design in
  the clock's pop-up.
- **Details:** point at a gadget. CPU, GPU and network show graphs of the last 1 or 5 minutes.
- **Processes:** Wide, and the CPU pop-up of the other designs, list the busiest programs. Click one to pin it, so that it is
  always listed.
- **Calendar:** point at it for three months. Arrows or the wheel change the month, clicking its name returns to today, clicking
  a day opens it in Google Calendar or Outlook. With a calendar connected, a click keeps the day's events listed while the pointer
  moves on, until you click it again; a double-click, or *Open* beside the date, opens the day. Events of the day come from
  Google Calendar, once [you connect it](sys_stat_widgets/google-calendar-setup.md), and from Outlook: by [a link](#outlook-calendar-by-a-link), or from classic
  Outlook if it is open on this PC. *Show all* lists the rest of a busy day in the pop-up.
- **Tray icon:** a click hides or shows the strip. Its menu has settings, start at login and quit.
- The strip hides while an app is full screen on its display. A click on the tray icon shows it anyway.

## Claude

The Claude gadgets show your plan's limits, today's tokens and a chart of the last days. They are offered where Claude Code is
installed; after an update from 0.1.0 turn them on in settings, in a group of your choice.

![Claude in the four designs](docs/images/claude.png)

- **Limits** come from Claude Code's status line. Click *Connect* on the Claude page of the settings, or run `sys-stat-widgets-claude-setup --add`
  (`--remove` takes it out). This only adds sys-stat-widgets' line to Claude Code's `settings.json`, after keeping a copy each time
  (`settings.json.bak-sys-stat-widgets...`), and never replaces another program's. When it is not connected, or was quiet for 10 minutes, sys-stat-widgets asks Anthropic, with Claude Code's own sign-in.
  Turn that off with *Ask Anthropic when that is old*. *Check now* below it asks at once, while a Claude gadget is shown.
- **Expired sign-in:** Claude Code's sign-in expires after some hours without use, and sys-stat-widgets can't ask with it any more. Send Claude
  Code a message, or turn on *Renew Claude Code's sign-in when it expires*. sys-stat-widgets then runs Claude Code in the background with a
  tiny message, at most once an hour by itself, and Claude Code renews its sign-in. *Check now*, the toolbar's *read now* and turning
  the setting off and on may do so sooner. That uses a little of your plan and can start a
  5-hour window, so it is off by default. If it keeps failing, or you have signed out, run
  `claude` and type `/login`. API keys and other providers in environment variables, and profiles of `ant auth login`, are kept out of
  this; an API key that `/login` saved, or what your company's managed settings prescribe, is not.
- **Tokens** are counted from Claude Code's logs on this PC. The cost is an estimate at API prices, not what your plan charges.
  Point at a gadget to see both for each model, such as Opus 5.6; for a limit, since its window began. The bars of the chart can
  have a color for each model.
- **claude-usage:** if it is on this PC first, sys-stat-widgets shares its history and its status line, and both can run. If it comes later,
  sys-stat-widgets goes on with its own history.

## Settings

Changes apply at once. They are kept per PC in `%LOCALAPPDATA%\sys-stat-widgets\config.toml`, which can also be edited by hand while
sys-stat-widgets runs. The log `sys-stat-widgets.log` is in the same folder.

| In the window | In the file | What it does |
|---|---|---|
| (each group) | `[[strips]]` | One such part for each group, with the settings from here to *Graphs show* |
| Name | `name` | What the toolbar and the tray menu call it |
| Show this group | `visible` | Also in the tray menu |
| Design | `design` | `sliver`, `dials`, `panels` or `wide` |
| (the map, or by dragging) | `display`, `edge` | Which display, and `left`, `right`, `top`, `bottom` or `float`. If the display is not connected, the strip is on the main one until it is |
| (the map, or by dragging) | `align` | Where along the edge: `start`, `middle` or `end`; `free` for any other place |
| (the map, or by dragging) | `along` | The place along the edge with `free`, from 0 (top or left) to 1 (bottom or right) |
| (the map, or by dragging) | `x`, `y` | Position of a floating strip, from its display's top left corner |
| Upright, Flat (while it floats) | `flat` | `true`: a floating strip lies flat. At an edge the edge decides |
| Layer | `layer` | `top`: above windows. `normal`: like any other window. `reserve`: maximized windows stop beside it (docked only) |
| Dark, Light | `theme` | Colors of glass and text |
| Transparency | `opacity` | How much tint the glass has, 0.05 to 0.9. Text is always solid |
| Blur | `blur` | Blur what is behind. Needs Windows 11 with transparency effects turned on |
| Gadgets in this group | `order`, `hidden` | Which belong to it, in what order, and which of them are off. A gadget in no group is off |
| Second hand | `second_hand` | Off by default. In the window for all groups alike, as are the colors |
| Time zones in the clock | `clock_zones` | At most three, each with its `zone` and the `name` to show, such as `[{ zone = "Europe/London", name = "London" }]`. The app adds the `city` you chose if the zone is not named after it, such as Mumbai |
| Graphs show (or 1 min, 5 min in a pop-up) | `graph_minutes` | How far back its graphs go: 1 or 5 |
| Open dates in | `calendar` | `automatic` (follows the PC's mail app), `google`, `outlook` or `outlook_web` |
| Show events from Outlook | `outlook_events` | On by default. Applies when dates open in Outlook and classic Outlook is installed |
| Google Calendar | (not in this file; the sign-in is in `google.dat`, encrypted) | [Connect it](sys_stat_widgets/google-calendar-setup.md), choose calendars, disconnect |
| Outlook calendar link | (not in this file; the link is in `calendar-link.dat`, encrypted) | [Add or remove it](#outlook-calendar-by-a-link). While it is set, classic Outlook is not read |
| Processes to list | `top_processes` | `0`, `5` or `10` |
| Pinned processes | `pinned_processes` | Programs that are always listed, at most five, such as `["chrome"]` |
| Graphics card | `gpu` | Which graphics card; empty: the busiest |
| Network | `network` | Which adapter; empty: all connected physical ones together |
| Color of graphs and meters: Plain, By load | `color_by_load` | Show how high a value is by a color between two. Off by default |
| Color pair, Your own | `color_low`, `color_high` | The two colors, such as `"#4fb3ff"` and `"#ff5a4f"` |
| Use color for | `color_gadgets` | Any of `cpu`, `memory`, `gpu`, `drives` and `network` |
| Network colors | `network_colors` | `direction`: downloads have the low color, uploads the high one. `speed`: by how fast |
| Drives | `drives` | Which drives, at most six; empty: the first six |
| Chart (or the switches in Wide) | `claude_measure`, `claude_split`, `claude_days` | `cost` or `tokens`; the colors of the bars by `type` of token or by `model`; and `7`, `30` or `90` days |
| Color of the limits: By load, Plain | `claude_color_by_load` | On by default: a limit has a color between two |
| Color pair, Your own (Claude page) | `claude_color_low`, `claude_color_high` | These two colors |
| Amber, Red | `claude_warn`, `claude_critical` | With *Plain*: from how many percent on a limit has this color |
| Ask Anthropic when that is old | `claude_backup_source` | On by default, see [Claude](#claude) |
| Renew Claude Code's sign-in when it expires | `claude_renew_sign_in` | Off by default. Runs Claude Code in the background with a tiny message, see [Claude](#claude). Needs the setting above |
| Start sys-stat-widgets at login | (a shortcut in the Startup folder) | Off by default. If it is turned off in Task Manager's Startup apps, turn it on there |

## Outlook calendar by a link

This works with every Outlook, also the new one and Outlook.com.

1. Open the calendar in [Outlook on the web](https://outlook.office.com/calendar) and click *Settings* (the gear).
2. Choose *Calendar*, then *Shared calendars*.
3. Under *Publish a calendar* choose the calendar and how much to show. Choose to show titles: with only your availability,
   sys-stat-widgets can show no more than "Busy".
4. Click *Publish* and copy one of the two links, HTML or ICS.
5. In sys-stat-widgets' settings, under *Outlook calendar link*, paste it and click *Add*.

**Anyone who has this link can see the calendar.** sys-stat-widgets keeps it encrypted and does not show it again. To make it useless,
click *Unpublish* in the same place in Outlook; *Remove* in sys-stat-widgets only makes sys-stat-widgets forget it. If there is no *Publish a
calendar*, your company has probably turned it off. Outlook publishes only a certain time back and ahead, so months far away
can look empty.

Microsoft's own pages: [Outlook on the web](https://support.microsoft.com/en-us/outlook/share-your-calendar-in-outlook-on-the-web),
[Outlook.com](https://support.microsoft.com/en-us/outlook/share-your-calendar-in-outlook-com).

## Working on it

Needs [Task](https://taskfile.dev) and uv **0.9 or newer**. With an older uv the tasks stop and say so; run
`uv self update`, or use a newer one just for this: `task test UV="uv tool run uv@latest"`.

| Command | What it does |
|---|---|
| `task run` | Start sys-stat-widgets from this folder |
| `task test` | Run the tests, several at once |
| `task tidy` | Format and fix lint |
| `task perf` | Measure processor time and memory for a minute |
| `task build` | Lint, test and build the wheel, with the install script beside it, into `dist` |
| `task install` | Build and install |
| `task pictures` | Draw the pictures of this page and the docs again, from made-up data |
| `task icon` | Draw `sys-stat-widgets.ico` again after a change to the tray icon |

**Releases.** The version is in `.bumpversion.toml`, and `task get-version` prints it. To release: `task bump-version:dev-to-prod`,
write the top section of [RELEASE_NOTES.md](RELEASE_NOTES.md), merge that to main, then `task gh:release`. The workflow builds,
tags, makes the GitHub release with the wheel and `install.ps1`, and moves main to the next dev version.

## License

[MIT](LICENSE).

The gadgets are drawn with [Qt](https://www.qt.io/) through [PySide6](https://doc.qt.io/qtforpython-6/) (Qt for Python), which
is used under the [GNU LGPL v3](https://www.gnu.org/licenses/lgpl-3.0.html). It is not part of this repository or of the wheel:
uv downloads the unmodified `pyside6-essentials` and `shiboken6` packages from PyPI when sys-stat-widgets is installed. They stay
separate packages that you can replace with another build. Their source is at
[code.qt.io](https://code.qt.io/cgit/pyside/pyside-setup.git/).
