# sys-stat-widgets: spec

Status: approved 2026-12-24. Approved look: [mockups/index.html](../mockups/index.html).

## Intent

A Windows desktop gadget strip that replaces 8GadgetPack. It shows system readings, a clock and a month
calendar in as little screen width as possible, looks good, and costs almost nothing to run.

## Goals

1. **Narrow.** 64, 104 or 136 px, depending on the design. The gadgets it replaces take 173 px. Wide takes 300 px, for those
   who want more figures.
2. **Four designs, all shipped as options:** Sliver, Dials, Panels and Wide. Switching is instant and keeps every other setting.
3. **Any edge of any display.** Any place along the left, right, top or bottom of any connected display, or floating
   anywhere.
4. **Works on different PCs** with no per-machine setup: any core count, GPU brand, number of drives, display scaling
   and Windows language.
5. **Light.** See the limits under "Performance".

## Not included

- Attaching the strip to other apps' windows.
- Running existing `.gadget` files.
- Changing calendar events. sys-stat-widgets only reads them.
- A Google key of sys-stat-widgets' own. The user makes one in their Google account, see [the steps](../sys_stat_widgets/google-calendar-setup.md).
- Events of more than one Google account.
- Events read from the new Outlook itself. A published calendar shows them, whichever Outlook is used, see "Events from a link".
- From classic Outlook: other calendars than the default one, and shared ones.
- More than one calendar link.
- Temperatures and fan speeds, which generally need a driver or admin rights.
- Syncing settings between PCs.
- A history of readings longer than five minutes, or one that survives a restart.

## Gadgets

Each is in one group, or off. The order within a group can be changed in settings.

| Gadget | Shows | On hover |
|---|---|---|
| Clock | Round analog face; second hand optional, off by default | Time and full date |
| Calendar | Current month, today highlighted | Three months, and the events of a day |
| CPU | Total, and load for every thread | Graph of the total and of every core, performance and efficiency cores labelled |
| Memory | Used, and a graph where the design has room | Used and free |
| GPU | Usage and video memory (including main memory, for a GPU that shares it) | Graphs of usage and video memory, and GB used |
| Drives | Space used per drive, and read/write speed | Free, used, read and write per drive |
| Network | Download and upload speed, last-minute graph | Graph of both directions, current and peak speeds |
| Claude limits | Each plan limit of Claude Code: how much is used, and when it resets | Source and age of the number, and what is wrong if it can't be renewed |
| Claude usage | Tokens and estimated cost of today; in Wide also of 7 and 30 days | Tokens and cost by type and by model family |
| Claude days | A bar for each day, by cost or tokens: 7, 30 or 90 days; always 14 in Sliver | The same for the day under the pointer |

**Calendar:** the pop-up shows the month before, the current and the next one. Arrows move by month or year, the scroll wheel by
month; clicking a month's name returns to today. The next time it opens at today again. In Dials and Panels the month in the
strip can be used the same way, and turns together with the pop-up. The highlight moves at midnight and after sleep.

**Opening a day:** a click opens it in the calendar chosen in settings. *Automatic* follows the PC's app for mail links:
Outlook if that is classic Outlook, Outlook on the web if it is the new Outlook, anything else Google Calendar. *Outlook app*
means classic Outlook; where only the new one is installed, the web opens, as the new one can't be told to show a day.
In Sliver, clicking the compact month opens the current month.

**Events:** below the months there is a column for each connected calendar, by name and with a badge: Google Calendar a green
circle, Outlook a blue square. The same marks show which days have events. The list is for the day last pointed at, today at
first, with up to four events of each calendar; clicking one opens its day in that calendar. With no calendar connected there
is no such part. A calendar that can't be read keeps what was read last and says how old that is.

**Events from Google Calendar** come from one Google account, after the user connects it in settings. That takes a key the user
makes themselves and a sign-in on Google's page in the browser. Settings then lists the calendars; those that Google's own page
shows are on at first. Recurring events, events over several days and other time zones show as in Google Calendar. Private events
show as "Private", those without a title as "(No title)"; canceled and declined ones and working locations are left out. The
events are read again after 10 minutes, or on opening the pop-up if they are older than 2. When the sign-in runs out, the
pop-up and settings say so. A calendar whose events Google does not let sys-stat-widgets read is left out, and settings name it. *Setup
steps* in settings opens the steps as a page on this PC.

**Events from Outlook** come from classic Outlook on the same PC while it is open: title, start, end and whether it lasts all
day, of the default calendar. sys-stat-widgets never starts Outlook to read them. Private events show as "Private"; canceled and
declined ones are left out. This is on when dates open in Outlook, and can be turned off.

**Events from a link** come from a calendar the user publishes in Outlook on the web and whose link they paste in settings.
Either link works, HTML or ICS, also with webcal://. The link is checked at once, and settings say what is wrong: not a
calendar, not published or no longer, only shows busy times (it is used all the same), can't be reached. Recurring events
with their changed and deleted dates, events over several days and other time zones show as in Outlook; private and untitled
ones as above, canceled ones are left out. The events show in the Outlook column, wherever dates open. While a link is set
classic Outlook is not read, so that nothing shows twice; settings say so. The calendar is read again on opening the pop-up,
and while it is open, once it is older than 15 minutes. Offline the last events stay, with their age. Outlook decides how
far back and ahead a published calendar goes; days beyond that show no events.

**Graphs in the pop-ups** show the last minute or the last five; the choice is remembered. They move while the pop-up is open.
Time asleep, locked or hidden is a gap, never a line. With many cores the columns get longer, then the graphs smaller, and in
the end they are left out, so that every core fits on the display.

**Wide** has more figures ([mockup](../mockups/groups.html)): ISO week number and time since Windows started; clock speed, kinds of
cores and number of processes; memory in use, cached, free and committed; video memory and how busy 3D, decoding and encoding
are; how busy each drive is; the kind and link speed of the network adapter, peak and total since sys-stat-widgets started. A figure that
Windows does not give is left out. Below its month, which works as in Panels, are the next events of the connected calendars with
their marks; a click opens the day. Lying flat, lists are beside the rest instead of below it.

**Processes:** the 5 or 10 programs that use the most CPU, or none, with their memory (private, as in Task Manager), and up to five
pinned ones. All processes of a program count as one. A click pins or unpins. A pinned program stays in the list with a graph of
the last one or five minutes, and shows a dash while it does not run; it is not repeated among the others. The CPU figure is a
part of the whole PC, averaged over some seconds, and programs with nearly the same load keep their places. The list is in
Wide, and in the CPU pop-up of the other designs. The memory pop-up lists the largest programs.

**Claude:** its gadgets are offered only where Claude Code's folder exists. A first run and *Arrange in groups* then make a group
of them; settings from 0.1.0 stay as they are. They look and work like those of
claude-usage, whose history they share if it is on this PC.

- *Limits* come from Claude Code's status line, `sys-stat-widgets-statusline`. The user connects and disconnects it on the Claude page of the
  settings, or with `sys-stat-widgets-claude-setup --add` and `--remove`; nothing else changes it, and another program's status line is never
  replaced. When it has said nothing for 10 minutes, sys-stat-widgets asks Anthropic instead, at most every 5 minutes. That can be turned off.
  Weekly limits of single models are known only from there, and asked for every 15 minutes while there are any.
- A limit turns amber at 60% and red at 85%, or as set. A number older than 15 minutes is dim, with an amber dot. After the time
  of its reset a limit has no number until there is a new one.
- *Tokens* come from Claude Code's logs, read every minute. *Cost* is an estimate at the list prices of Anthropic's API, not what
  the plan charges. A new model of a known family counts as the newest known one of it, and the pop-up says so; a model of an
  unknown family has no cost.
- In Wide, switches in the chart choose cost or tokens and the days. The toolbar has a button that reads everything now.
- Several groups share one set of these settings.

**Colours:** blue is always read or download, orange is always write or upload. A load above 90% turns red.

## Groups

Gadgets are in groups, at most eight. Each is a strip with its own name, gadgets, design, place, layer and glass.

- **First start:** *Performance*, *Time* and, where Claude Code is used, *Claude*, in Panels, one below another at the right edge.
  If they do not fit at full size, Performance goes to the left edge and Claude to the bottom right. Settings from 0.1.0 stay one
  group; *Arrange in groups* makes the same groups of them, after a question, in the look of the first group and with a copy of the
  settings file kept. Gadgets that were off stay off.
- **Beside each other:** groups docked to the same display never cover each other, and keep 6 px between them. One that grows
  pushes its neighbours as little as possible; they go back when there is room. In a corner the upright group stays and the
  flat one ends before it. A floating group may lie over others.
- **Dragging:** a group also snaps to the end of a neighbour. Dropped onto one, it lands at the nearest free place; only if none is
  large enough do the others give way. The outline shows the true result.
- **No room for all:** the groups at an edge shrink together, to 75% at most. Then gadgets are left out, from the last group first;
  every group keeps one as long as it can.
- **Reserve space:** the groups at one edge share one band, as thick as the thickest that reserves.
- **Design button** in the toolbar: a click goes to the next design of that group only, a right-click or Shift+click to the
  one before. The toolbar stays under the pointer meanwhile. Reserved space follows 0.7 s after the last click, so that other
  windows move once.
- **Settings** can add, name, fill, hide and delete groups. Deleting turns the group's gadgets off and can be undone there.

## The strip

- **No permanent controls.** On hover, a small toolbar appears beside the strip (its group's name, move, design, layer, with
  a Claude gadget *read now*, settings), outside its footprint. Nothing in the strip shifts.
- **Moving:** drag the strip. Near an edge of any display, an outline shows exactly where it will land and dropping docks it
  there; anywhere else it floats. Settings offers the same choices by display, edge and place along the edge.
- **Sliding:** a docked strip that is dragged stays at its edge and slides along it, until it is pulled 48 px away. It stays
  exactly where it is dropped. Within 16 px of the start, middle or end of the edge it goes exactly there. The place is kept as
  a part of the edge's free length, so it still fits after a restart and when the strip or the display gets another size.
  Settings has buttons for start, middle and end, and a slider for any place, which also works with the arrow keys.
- **Corners:** the edge reached first is kept as long as the pointer stays near it: sliding along the right edge into a corner
  keeps the strip upright, along the top edge flat.
- **Layer:** *On top*; *Behind windows*; *Reserve space*, where maximized windows stop beside the strip. Reserve space
  needs a docked strip. A floating strip uses On top instead.
- **Full screen:** the strips on a display hide while an app is full screen there. Show in the tray brings it back anyway.
- **Glass:** transparency, blur on or off, dark or light. Text stays solid. Blur has no strength setting because
  Windows does not offer one through the method used.
  Blur needs Windows 11 with transparency effects turned on; otherwise the tint is stronger instead.
- **Settings window:** 860 x 600 and resizable, with the pages Groups, Performance, Calendar, Claude and General. Its map shows the
  groups on the displays, to choose one or drag it elsewhere. Theme, second hand and the graphs' minutes apply to all groups.
  Frosted glass too, dark or light like the strips, with a tint of 72% whatever their transparency and blur are (the mockup's 66%
  gives quiet text a contrast of only 3.8). Otherwise an ordinary window: in the taskbar, moved by its title row, closed with its
  button, Alt+F4 or Esc, and usable with the keyboard alone. Pages scroll when the window is low. Without blur it is nearly solid (97%); in high contrast it
  is solid and in the colours of the contrast theme. Text has a contrast of at least 4.5 over anything.
- **Tray icon:** show or hide all, or one group by its name, on top of windows (so a strip behind windows can be brought back), settings, start at
  login, quit.

## Installing and updating

One line in PowerShell, `irm .../releases/latest/download/install.ps1 | iex`, installs or updates sys-stat-widgets for the current user,
without admin rights; the same script installs from a wheel beside it. An update that can't be fetched or started changes
nothing, and Claude Code running sys-stat-widgets' status line does not get in its way. If an update leaves no sys-stat-widgets behind, the script says
so and how to try again. If winfo, the app's name up to 1.0, is installed, it is replaced, and its settings, history and status line are taken over. Uninstalling also takes sys-stat-widgets' status line out of Claude Code's settings. If `claude-usage` is installed the script says that sys-stat-widgets shows the same, and removes nothing.

## Displays

- The strip remembers its display by hardware identity, not by number.
- If that display is disconnected, the strip moves to the same edge of the main display. It returns when the display does.
- Sizes follow each display's scaling, including when the strip is dragged between displays with different scaling.
- If the strip is longer than the edge, it scales down to no less than 75%. If it still does not fit, gadgets are left
  out from the end, and settings lists which ones.

## Different PCs

| Situation | Behaviour |
|---|---|
| All cores alike | One group of cores, no P/E labels |
| More than 64 threads | One mark per core instead of per thread |
| Several GPUs | The busiest adapter by default; settings can pin one |
| GPU without its own memory (less than 1 GB) | Used and total include the main memory it shares |
| No GPU readings | The gadget is hidden, and settings says why |
| More than 6 drives | The first 6; settings chooses which |
| Drive added or removed | Appears or disappears without a restart |
| Several network adapters | Sum of the connected physical adapters; settings can pin one |
| A reading fails | That gadget shows a dash; the others carry on |

## Performance

Measured in a release install on the current PC (32 threads), Sliver, updating once a second:

- CPU below 0.5% of the whole machine on average.
- Memory below 150 MB.
- Processes are read at most every 2 seconds, and only while a list of them can be seen.
- No measurable GPU load while idle.
- The same limits hold for three groups in Wide with Claude, processes and a pinned one: 0.043% and 93 MB, from the source folder.
- Nothing is sampled or drawn while the strip is hidden, the PC is locked or the display is off.

## Privacy

No telemetry. Clicking a day opens a link, or Outlook, with nothing but the date. sys-stat-widgets itself uses the network for three
things, each only when it is used: Google Calendar, if the user connects it; the calendar link, if the user adds one; and Claude's
limits, while a Claude gadget is shown. Without them it makes no request at all.

Names of processes stay in memory only, never in the log; only pinned names are in the settings. IP addresses and names of
networks are neither read nor shown.

Events are kept in memory only, never in a file or the log. From Google, sys-stat-widgets asks for the list of calendars, and for the
months that are looked at or, with the calendar in Wide, the current one and those beside it: titles, times, whether an event is
private, and the user's own answer to an invitation. The permissions are read-only. The key, the sign-in and the names of the calendars are in `google.dat`, encrypted so that only
this Windows user on this PC can read it. Disconnect takes the sign-in back at Google and deletes it here. Whoever has the
calendar link can read the calendar, so it is kept encrypted in the same way, in `calendar-link.dat`, never shown again once
it is saved, and never logged. Remove deletes it; to end the link itself, unpublish the calendar in Outlook. From classic
Outlook, sys-stat-widgets reads only what is listed under "Events from Outlook", on this PC; nothing of it goes anywhere.

**Claude.** Nothing is read before a Claude gadget is turned on. Then sys-stat-widgets reads Claude Code's logs and `stats-cache.json` in its
folder (`.claude`), and keeps when, with which model, in which project folder and with how many tokens each message was answered.
What the user or Claude wrote is not kept and never in sys-stat-widgets' log. The status line command keeps only the limits that Claude Code
hands it. All of this stays on this PC, in `claude.db` or in the database of claude-usage.

The only request about Claude is the backup for the limits, to `api.anthropic.com`. It carries Claude Code's own sign-in, which
sys-stat-widgets reads from Claude Code's file each time, sends nowhere else, and never keeps, renews, logs or shows. With *Ask Anthropic when
that is old* turned off, that file is not even opened; the name of the plan, which is in it, is then not shown.

## Must never happen

- Leaving reserved screen space behind after quitting or crashing and restarting.
- The strip ending up where it cannot be reached.
- Showing an old reading as if it were current.
- Needing admin rights.
