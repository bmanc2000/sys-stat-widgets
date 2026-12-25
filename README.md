# winfo

A slim strip of desktop gadgets for Windows 11: CPU, memory, GPU, drives, network, a round clock and a month calendar.
It docks to any side of any display, or floats. Three designs: Sliver (64 px wide), Dials (104 px) and Panels (136 px).

| Sliver | Dials | Panels |
|---|---|---|
| ![Sliver](docs/images/strip-sliver.png) | ![Dials](docs/images/strip-dials.png) | ![Panels](docs/images/strip-panels.png) |

What it does is in [docs/spec.md](docs/spec.md), how it works in [docs/architecture.md](docs/architecture.md). What is still to be
confirmed is in [TODO.md](TODO.md): above all, connecting Google Calendar is not finished in 0.1.0, as its setup steps are incomplete.

## Install

**On this PC**, from this folder: `task install`. Add `-- -StartAtLogin` to also start it when you sign in.

**On another PC:** download the wheel (`winfo-*.whl`) and `install.ps1` from the latest
[release](https://github.com/bmanc2000/winfo/releases) into one folder, or run `task build` here and copy the `dist` folder. In that
folder run

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

This needs no admin rights. It needs the internet once, for [uv](https://docs.astral.sh/uv/) if the PC has none, Python 3.14
and Qt. It adds winfo to the Start menu and starts it.

| Option | What it does |
|---|---|
| `-StartAtLogin` | Also start winfo when you sign in |
| `-NoStart` | Don't start it now |
| `-Wheel <file>` | Install this wheel rather than the newest one beside the script |
| `-Uninstall` | Remove winfo and its shortcuts |

**Update:** do the same again. A running winfo is closed first and started again. Settings are kept.

**Uninstall:** `powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall`. Settings stay in `%LOCALAPPDATA%\winfo`; delete
that folder too if you don't want them. If Google Calendar is connected, click Disconnect in settings first.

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
- **Groups:** gadgets can be spread over up to eight strips, each with its own name, design and place. Make and fill them in settings.
- **Toolbar:** appears beside a strip while the pointer is on it: move, next design (right-click: the one before), layer, settings.
- **Details:** point at a gadget. CPU, GPU and network show graphs of the last 1 or 5 minutes.
- **Calendar:** point at it for three months. Arrows or the wheel change the month, clicking its name returns to today, clicking
  a day opens it in Google Calendar or Outlook. Events of the day come from Google Calendar, once
  [you connect it](winfo/google-calendar-setup.md), and from classic Outlook, if it is open on this PC.
- **Tray icon:** a click hides or shows the strip. Its menu has settings, start at login and quit.
- The strip hides while an app is full screen on its display. A click on the tray icon shows it anyway.

## Settings

Changes apply at once. They are kept per PC in `%LOCALAPPDATA%\winfo\config.toml`, which can also be edited by hand while
winfo runs. The log `winfo.log` is in the same folder.

| In the window | In the file | What it does |
|---|---|---|
| (each group) | `[[strips]]` | One such part for each group, with the settings from here to *5 min in a pop-up* |
| Name | `name` | What the toolbar and the tray menu call it |
| Show this group | `visible` | Also in the tray menu |
| Design | `design` | `sliver`, `dials` or `panels` |
| Dock to | `display`, `edge` | Which display, and `left`, `right`, `top`, `bottom` or `float`. If the display is not connected, the strip is on the main one until it is |
| Top, Middle, Bottom (or Left, Middle, Right) | `align` | Where along the edge: `start`, `middle` or `end`; `free` for any other place |
| Position | `along` | The place along the edge with `free`, from 0 (top or left) to 1 (bottom or right) |
| (by dragging) | `x`, `y` | Position of a floating strip, from its display's top left corner |
| Layer | `layer` | `top`: above windows. `behind`: beneath them; the tray menu brings it back. `reserve`: maximized windows stop beside it |
| Dark, Light | `theme` | Colours of glass and text |
| Transparency | `opacity` | How much tint the glass has, 0.05 to 0.9. Text is always solid |
| Blur | `blur` | Blur what is behind. Needs Windows 11 with transparency effects turned on |
| Gadgets in this group | `order`, `hidden` | Which belong to it, in what order, and which of them are off. A gadget in no group is off |
| Second hand on clock | `second_hand` | Off by default |
| (1 min, 5 min in a pop-up) | `graph_minutes` | How far back its graphs go: 1 or 5 |
| Open dates in | `calendar` | `automatic` (follows the PC's mail app), `google`, `outlook` or `outlook_web` |
| Show events from Outlook | `outlook_events` | On by default. Applies when dates open in Outlook and classic Outlook is installed |
| Google Calendar | (not in this file; the sign-in is in `google.dat`, encrypted) | [Connect it](winfo/google-calendar-setup.md), choose calendars, disconnect |
| GPU | `gpu` | Which graphics card; empty: the busiest |
| Network | `network` | Which adapter; empty: all connected physical ones together |
| Drives | `drives` | Which drives, at most six; empty: the first six |
| Start winfo at login | (a shortcut in the Startup folder) | Off by default. If it is turned off in Task Manager's Startup apps, turn it on there |

## Working on it

Needs [Task](https://taskfile.dev) and uv **0.9 or newer**. With an older uv the tasks stop and say so; run
`uv self update`, or use a newer one just for this: `task test UV="uv tool run uv@latest"`.

| Command | What it does |
|---|---|
| `task run` | Start winfo from this folder |
| `task test` | Run the tests |
| `task tidy` | Format and fix lint |
| `task perf` | Measure processor time and memory for a minute |
| `task build` | Lint, test and build the wheel, with the install script beside it, into `dist` |
| `task install` | Build and install |
| `task icon` | Draw `winfo.ico` again after a change to the tray icon |
