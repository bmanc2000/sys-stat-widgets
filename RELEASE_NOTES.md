# 1.0.8-dev0

# 1.0.7

## Added
- Wide: the clock shows up to three other time zones. Choose them in settings, *Calendar*. In the other designs they are in the
  clock's pop-up
- Right-click on a group brings it to the front and opens a menu: layer, design, settings, hide
- Settings, *Claude*: the limits have colors by load, with a pair of colors of their own. *Plain* brings amber and red back
- Settings, *Groups*: the arrow keys move the chosen group in the map, and Ctrl with an arrow undocks it

## Changed
- Wide: the clock is larger and fills its tile
- *Normal window* works for docked groups too
- The week, and how long the PC is on, are in the clock's pop-up in every design

## Removed
- The layer *Behind windows*. Groups that had it are normal windows now
- Settings, *Groups*: the buttons and the slider for the position. The map does the same

# 1.0.6

## Changed
- Settings, *Claude*: below *Check now* is the date and time of the last check
- Settings, *Claude*: the *History* section is gone. A problem with the history is still shown

# 1.0.5

## Added
- Settings, *Claude*: *Renew Claude Code's sign-in when it expires*. sys-stat-widgets then runs Claude Code in the background with a
  tiny message, so that the limits go on without a terminal. That uses a little of your plan and can start a 5-hour window, so it
  is off by default
- Settings, *Claude*: *Check now* asks Anthropic for the limits and says what came of it

## Changed
- When Claude Code's sign-in has expired, the pop-up says what to do about it

## Fixed
- After the PC's clock was set back, Claude's limits and logs were not read until it had caught up

# 1.0.4

## Added
- Calendar pop-up: a click on a day keeps its events listed, so that the pointer can cross other days on its way to them. Click it
  again to let go
- Settings, *General*: *Check for updates* asks GitHub for the latest version, and *Update to ...* installs it. Nothing is asked
  before you click

## Changed
- With a calendar connected, a day in the pop-up opens in Google Calendar or Outlook with a double-click, or with *Open* beside
  the date, instead of one click

# 1.0.3

## Added
- Calendar pop-up: where a day has more events than are listed, *Show all* makes the pop-up taller and lists them there. It never
  grows past the display; where not all of them fit, the button says *Show more*

## Changed
- The calendar pop-up of a flat floating group opens above or below it, wherever there is more room, so that it can grow there

# 1.0.2

## Added
- Colors by load: graphs and meters of CPU, memory, GPU, drives and network can go from one color to another as the value rises.
  Choose one of six pairs or two colors of your own, and which gadgets use them, on the Performance page of the settings
- A floating group can lie flat or stand upright, with a button in the toolbar or in settings
- A new layer for floating groups, *Normal window*: other windows can cover the group, and a click brings it forward
- More figures in Wide and Panels. Memory: a graph, cached, committed and paging; in Wide also type and speed of the modules, memory
  waiting to be saved and memory of Windows itself, and the largest programs. Graphics card: temperature, clock, power and fan; in
  Wide also 3D, copy, decode and encode, memory clock and shared memory
- Claude: the pop-ups list each model, such as Opus 5.6, with its tokens and estimated cost. The one of a limit does so for the
  time since that limit's window began, for Claude Code on this PC
- Claude's daily bars can have a color for each model instead of each type of token, with a switch in Wide or on the Claude page
  of the settings

## Changed
- *Behind windows*: a group does nothing until you click it. The click brings it to the front, where it works as usual until you
  go on to another window
- The network graphs mark downloads with a D and uploads with a U. In Wide uploads now hang beneath downloads, on the same scale
- The steps for connecting Google Calendar are shorter. They use Google's Personal mode, for apps that only you use

## Fixed
- Installing, updating or uninstalling could stop halfway if a program, such as Claude Code's status line, ended at that moment

# 1.0.1

## Changed
- winfo is now called sys-stat-widgets. The install line replaces an installed winfo and takes over its settings, sign-ins,
  history, start at login and Claude Code status line. The commands are now `sys-stat-widgets`, `sys-stat-widgets-statusline`
  and `sys-stat-widgets-claude-setup`, and settings are in `%LOCALAPPDATA%\sys-stat-widgets`
- The README names the license of Qt (LGPL v3), which the app uses through PySide6
- `hatch_dynamic_version.py` is now `manage_versions.py`, as in claude-usage

# 1.0.0

## Added
- Groups: put gadgets in up to eight strips, each with its own name, design and place. A new winfo starts with *Performance*,
  *Time* and, where Claude Code is used, *Claude*. *Arrange in groups* in settings makes the same of what you have
- A new design, Wide (300 px), with more figures, the busiest programs and your next events
- Processes: see which programs use the processor and memory most, and pin those you want to keep an eye on
- Claude: your plan's limits, today's tokens with an estimated cost, and a chart of the last days, where Claude Code is
  installed. If claude-usage is on the PC, winfo shares its history
- Events from any Outlook, also the new one and Outlook.com, by the link of a calendar you publish
- A button in the toolbar for the next design of a group
- Install or update with one line: `irm https://github.com/bmanc2000/winfo/releases/latest/download/install.ps1 | iex`
- MIT licence

## Changed
- The settings window is wider and has pages: Groups, Performance, Calendar, Claude and General
- Your settings of 0.1.0 stay as they are, as one group. Claude's gadgets are off there until you turn them on
- Uninstalling also takes winfo out of Claude Code's settings

## Fixed
- An editor could now and then not save `config.toml` while winfo was running
- Processor load could be missing at the first reading

## Known
- Connecting Google Calendar works only with a client of your own, and its setup steps are not complete yet

# 0.1.0

## Added
- A strip of desktop gadgets for Windows 11: CPU, memory, GPU, drives, network, a round clock and a month calendar
- Three designs: Sliver, Dials and Panels, dark or light, on frosted glass
- Docking to any edge of any display, sliding along it, or floating
- Events from Google Calendar and classic Outlook
