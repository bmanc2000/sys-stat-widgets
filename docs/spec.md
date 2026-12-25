# winfo: spec

Status: approved 2026-12-24. Approved look: [mockups/index.html](../mockups/index.html).

## Intent

A Windows desktop gadget strip that replaces 8GadgetPack. It shows system readings, a clock and a month
calendar in as little screen width as possible, looks good, and costs almost nothing to run.

## Goals

1. **Narrow.** 64, 104 or 136 px, depending on the design. The gadgets it replaces take 173 px.
2. **Three designs, all shipped as options:** Sliver, Dials and Panels. Switching is instant and keeps every other setting.
3. **Any edge of any display.** The middle or either end of the left, right, top or bottom of any connected display, or
   floating anywhere.
4. **Works on different PCs** with no per-machine setup: any core count, GPU brand, number of drives, display scaling
   and Windows language.
5. **Light.** See the limits under "Performance".

## Not included

- Attaching the strip to other apps' windows.
- Running existing `.gadget` files.
- Showing calendar events. The calendar only opens Google Calendar.
- Temperatures and fan speeds, which generally need a driver or admin rights.
- Syncing settings between PCs.
- A history of readings longer than five minutes, or one that survives a restart.

## Gadgets

Each can be turned on or off. Order can be changed in settings.

| Gadget | Shows | On hover |
|---|---|---|
| Clock | Round analog face; second hand optional, off by default | Time and full date |
| Calendar | Current month, today highlighted | Sliver: the full month |
| CPU | Total, and load for every thread | Graph of the total and of every core, performance and efficiency cores labelled |
| Memory | Used, and a graph where the design has room | Used and free |
| GPU | Usage and video memory (including main memory, for a GPU that shares it) | Graphs of usage and video memory, and GB used |
| Drives | Space used per drive, and read/write speed | Free, used, read and write per drive |
| Network | Download and upload speed, last-minute graph | Graph of both directions, current and peak speeds |

**Calendar:** arrows or the scroll wheel move by month, and Sliver's pop-out also moves by year. Clicking the month name returns to today.
Clicking a day opens that day in Google Calendar in the default browser. In Sliver, clicking the compact month opens
Google Calendar's month view. The highlight moves at midnight and after sleep.

**Graphs in the pop-ups** show the last minute or the last five; the choice is remembered. They move while the pop-up is open.
Time asleep, locked or hidden is a gap, never a line. With many cores the columns get longer, then the graphs smaller, and in
the end they are left out, so that every core fits on the display.

**Colours:** blue is always read or download, orange is always write or upload. A load above 90% turns red.

## The strip

- **No permanent controls.** On hover, a small toolbar appears beside the strip (move, layer, settings), outside its
  footprint. Nothing in the strip shifts.
- **Moving:** drag the strip. Near an edge of any display, an outline shows exactly where it will land and dropping docks it
  there; anywhere else it floats. Settings offers the same choices by display, edge and place along the edge.
- **Corners:** near the first or last quarter of an edge the strip docks into that corner, otherwise at the middle. The edge
  reached first is kept as long as the pointer stays near it: sliding along the right edge into a corner keeps the strip
  upright, along the top edge flat.
- **Layer:** *On top*; *Behind windows*; *Reserve space*, where maximized windows stop beside the strip. Reserve space
  needs a docked strip. A floating strip uses On top instead.
- **Full screen:** the strip hides while an app is full screen on its display. Show in the tray brings it back anyway.
- **Glass:** transparency, blur on or off, dark or light. Text stays solid. Blur has no strength setting because
  Windows does not offer one through the method used.
  Blur needs Windows 11 with transparency effects turned on; otherwise the tint is stronger instead.
- **Tray icon:** show or hide, on top of windows (so a strip behind windows can be brought back), settings, start at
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

No network requests and no telemetry. Clicking the calendar opens a browser link that contains only the date.

## Must never happen

- Leaving reserved screen space behind after quitting or crashing and restarting.
- The strip ending up where it cannot be reached.
- Showing an old reading as if it were current.
- Needing admin rights.
