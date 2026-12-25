# winfo: spec

Status: approved 2026-12-24. Approved look: [mockups/index.html](../mockups/index.html).

## Intent

A Windows desktop gadget strip that replaces 8GadgetPack. It shows system readings, a clock and a month
calendar in as little screen width as possible, looks good, and costs almost nothing to run.

## Goals

1. **Narrow.** 64, 104 or 136 px, depending on the design. The gadgets it replaces take 173 px.
2. **Three designs, all shipped as options:** Sliver, Dials and Panels. Switching is instant and keeps every other setting.
3. **Any edge of any display.** Any place along the left, right, top or bottom of any connected display, or floating
   anywhere.
4. **Works on different PCs** with no per-machine setup: any core count, GPU brand, number of drives, display scaling
   and Windows language.
5. **Light.** See the limits under "Performance".

## Not included

- Attaching the strip to other apps' windows.
- Running existing `.gadget` files.
- Changing calendar events. winfo only reads them.
- A Google key of winfo's own. The user makes one in their Google account, see [the steps](../winfo/google-calendar-setup.md).
- Events of more than one Google account.
- Events from the new Outlook, from other Outlook calendars than the default one, or from shared calendars in Outlook.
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
pop-up and settings say so. A calendar whose events Google does not let winfo read is left out, and settings name it. *Setup
steps* in settings opens the steps as a page on this PC.

**Events from Outlook** come from classic Outlook on the same PC while it is open: title, start, end and whether it lasts all
day, of the default calendar. winfo never starts Outlook to read them. Private events show as "Private"; canceled and
declined ones are left out. This is on when dates open in Outlook, and can be turned off.

**Graphs in the pop-ups** show the last minute or the last five; the choice is remembered. They move while the pop-up is open.
Time asleep, locked or hidden is a gap, never a line. With many cores the columns get longer, then the graphs smaller, and in
the end they are left out, so that every core fits on the display.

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

- **No permanent controls.** On hover, a small toolbar appears beside the strip (its group's name, move, design, layer,
  settings), outside its footprint. Nothing in the strip shifts.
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
- No measurable GPU load while idle.
- Nothing is sampled or drawn while the strip is hidden, the PC is locked or the display is off.

## Privacy

No telemetry. Clicking a day opens a link, or Outlook, with nothing but the date. winfo itself uses the network for one thing
only: Google Calendar, if the user connects it. Without that it makes no request at all.

Events are kept in memory only, never in a file or the log. From Google, winfo asks for the list of calendars, and for the months
that are looked at: titles, times, whether an event is private, and the user's own answer to an invitation. The permissions are
read-only. The key, the sign-in and the names of the calendars are in `google.dat`, encrypted so that only this Windows user on
this PC can read it. Disconnect takes the sign-in back at Google and deletes it here. From Outlook, winfo reads only what is listed under "Events from
Outlook", on this PC; nothing of it goes anywhere.

## Must never happen

- Leaving reserved screen space behind after quitting or crashing and restarting.
- The strip ending up where it cannot be reached.
- Showing an old reading as if it were current.
- Needing admin rights.
