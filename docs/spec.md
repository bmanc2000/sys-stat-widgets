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
- An OAuth client of sys-stat-widgets' own at Google. The user makes one in their Google account, see [the steps](../sys_stat_widgets/google-calendar-setup.md).
- Events of more than one Google account.
- Events read from the new Outlook itself. A published calendar shows them, whichever Outlook is used, see "Events from a link".
- From classic Outlook: other calendars than the default one, and shared ones.
- More than one calendar link.
- Temperatures and fan speeds other than the graphics card's. Those of the processor and the board generally need a driver or
  admin rights.
- Syncing settings between PCs.
- A history of readings longer than five minutes, or one that survives a restart.

## Gadgets

Each is in one group, or off. The order within a group can be changed in settings.

| Gadget | Shows | On hover |
|---|---|---|
| Clock | Round analog face; second hand optional, off by default. In Wide also the time, the date and other time zones | Time, full date and week, how long the PC is on, and the other time zones |
| Calendar | Current month, today highlighted | Three months, and the events of a day |
| CPU | Total, and load for every thread | Graph of the total and of every core, performance and efficiency cores labeled |
| Memory | Used, and a graph where the design has room | Used and free |
| GPU | Usage and video memory (including main memory, for a GPU that shares it) | Graphs of usage and video memory, and GB used |
| Drives | Space used per drive, and read/write speed | Free, used, read and write per drive |
| Network | Download and upload speed, last-minute graph with a D beside its download half and a U beside its upload half | Graph of both directions, current and peak speeds |
| Claude limits | Each plan limit of Claude Code: how much is used, and when it resets | Source and age of the number, and what is wrong if it can't be renewed; tokens and cost by model since its window began |
| Claude usage | Tokens and estimated cost of today; in Wide also of 7 and 30 days | Tokens and cost by type and by model |
| Claude days | A bar for each day, by cost or tokens: 7, 30 or 90 days; always 14 in Sliver | The same for the day under the pointer |

**Other time zones:** up to three, chosen on the Calendar page of the settings by typing a city, each with a name that can be
changed. They apply to all groups. Wide has them beside the face, with the day of the week where it is another day there; a name
that is too long is shortened. Without any, Wide has the weekday, the date, the week and how long the PC is on. The other designs list them in the
clock's pop-up, as Wide does too. Times have 12 hours with AM and PM, as everywhere in the app.

**Calendar:** the pop-up shows the month before, the current and the next one. Arrows move by month or year, the scroll wheel by
month; clicking a month's name returns to today. The next time it opens at today again. In Dials and Panels the month in the
strip can be used the same way, and turns together with the pop-up. The highlight moves at midnight and after sleep.

**Opening a day:** a click opens it in the calendar chosen in settings; in the pop-up, while it lists events, that takes a
double-click, or *Open* beside the date above the events. *Automatic* follows the PC's app for mail links:
Outlook if that is classic Outlook, Outlook on the web if it is the new Outlook, anything else Google Calendar. *Outlook app*
means classic Outlook; where only the new one is installed, the web opens, as the new one can't be told to show a day.
In Sliver, clicking the compact month opens the current month.

**Events:** below the months there is a column for each connected calendar, by name and with a badge: Google Calendar a green
circle, Outlook a blue square. The same marks show which days have events. The list is for the day last pointed at, today at
first, with up to four events of each calendar (three where it is narrow); clicking one opens its day in that calendar. A click
on a day keeps it, with an outline, so that the pointer can cross other days on its way to the events. A click on another day
keeps that one instead, a second click on the same day lets go of it, and so does closing the pop-up or turning to months
without that day. Where a day has more, *Show all* beside "N more in ..." makes the pop-up taller until it closes, to list them
all, or as many as fit on the display (the button then says *Show more*); it does not get scaled down for this. With no calendar connected there
is no such part. A calendar that can't be read keeps what was read last and says how old that is.

**Events from Google Calendar** come from one Google account, after the user connects it in settings. That takes an
OAuth client file, which the user makes in Google's Personal mode, and a sign-in on Google's page in the browser. Settings then lists the calendars; those that Google's own page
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
cores and number of processes; memory and video memory, see below; how busy each drive is; the kind and link speed of the network adapter, peak and total since sys-stat-widgets started. A figure that
Windows does not give is left out. Below its month, which works as in Panels, are the next events of the connected calendars with
their marks; a click opens the day. Lying flat, lists are beside the rest instead of below it.

**More figures of memory and graphics card**, in Wide and Panels ([mockup](../mockups/colors.html)). None needs admin rights.

- *Memory* in Wide: a graph, the type and speed of the modules, in use, cached and free, committed and how much can be, paging (what
  is read from and written to the drives because it is not in memory, in MB/s), what is waiting to be saved to a drive before
  its memory is free, the memory of the Windows kernel, and the three programs that use most, unless no processes are listed. In
  Panels: the graph, cached, committed and paging.
- *Graphics card* in Wide: how busy 3D, copying, decoding and encoding are, temperature and its limit, clock of the card and of its
  memory, power as a part of its limit, fan, and how much of the main memory it uses besides its own. In Panels: temperature,
  clock, power and fan. A fan that stands still is "Off".
- What this PC has never given is left out, and the rest closes up. What it gives but is not known now is a dash, so nothing jumps.
- With several graphics cards the gadget has room for the most figures any of them has given, so it keeps its size when
  another one becomes the busiest. What the shown card lacks is a dash or an empty place.
- The card is asked every other second, and only while a group that shows these figures can be seen. In a PC with two or more
  graphics cards, one with its own memory is asked only while it works and for 10 seconds after, since asking might keep it
  awake. Otherwise its figures are dashes, or left out if it was not asked yet. The only card of a PC is always asked.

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
- *Expired sign-in:* the pop-up says that Claude Code's sign-in has expired and that a message to Claude Code renews it. With
  *Renew Claude Code's sign-in when it expires* (off by default) sys-stat-widgets runs Claude Code hidden with a tiny message, which uses a
  little of the plan and can start a 5-hour window, and then asks Anthropic again. It does so only when Anthropic was to be asked,
  the sign-in has expired and Anthropic can be reached; offline it is not tried and does not count. By itself it does so at most once
  an hour, whether it worked or not, also after a restart. Turning the setting off and on allows a try at once. If Claude Code ran well but its sign-in
  is still expired, sys-stat-widgets does not try again by itself until that sign-in changes, as every try could be billed in another way. If it did not work
  the pop-up says why. After 120 s, not counting time asleep, Claude Code is ended. When sys-stat-widgets ends before that, Claude Code
  goes on by itself, as it may just be saving its new sign-in.
- *Check now* on the Claude page asks Anthropic at once and says when it was checked last, and what went wrong if it failed. It and *read now* in the toolbar may also renew the
  sign-in before the hour is over, if that is turned on. While no Claude gadget can be seen, or without Claude Code's folder, *Check
  now* is disabled and says why.
- *Colors of the limits:* by load, the usual setting, or plain. By load a limit has a color between two, as under "Colors" below, from
  a pair of its own: the same six presets or two colors of the user's own. Plain is the color of text, amber from 60% and red from 85%, or as set. A number older than 15 minutes is dim, with an amber dot. After the time
  of its reset a limit has no number until there is a new one.
- *Tokens* come from Claude Code's logs, read every minute. *Cost* is an estimate at the list prices of Anthropic's API, not what
  the plan charges. A new model of a known family counts as the newest known one of it, and the pop-up says so; a model of an
  unknown family has no cost.
- *By model:* pop-ups list every model by its name, such as Opus 5.6, also if there is only one: tokens and cost, each with its
  share, the most expensive first. Ids of the same model count as one, also with a dot in the version (`claude-opus-4.5`); an id of an unknown form is shown as it is, shortened if
  it is long. A model without a known price has a dash for its cost. With more than eight, the last row is "Other".
- A *limit's* pop-up lists the models since its current window began, 5 hours or 7 days before its reset; a weekly limit of a
  single model lists only that family. It says that this is only Claude Code on this PC, while the limit counts all use. There is
  no list if that time is not known or the window has ended. It has the usage pop-ups' notes on tokens that are priced like a
  similar model, have no known price, or are older ones without a type. Tokens known only from `stats-cache.json` for the day
  on which the window began are left out, as their time of day is not known.
- *Colors of the daily bars:* by type of token, the usual setting, or by model, in all designs, for cost and tokens. The four largest
  models of the last 90 days, by cost, have a color each and the rest is "Other", whatever days are shown. Older tokens without
  a type count with their model. While the app runs, a model that stays among the four keeps its color, and a new one takes the
  color that became free; after a start they are given by name. Wide has a legend; elsewhere the pop-ups show the colors beside the names.
- In Wide, switches in the chart choose cost or tokens, the colors and the days. The toolbar has a button that reads everything now.
- Several groups share one set of these settings.

**Colors:** blue is always read or download, orange is always write or upload. A load above 90% turns red. That is *Plain*, the
usual setting. *By load* shows values with a pair of colors instead, one for low and one for high, and every color between them:

- One pair for the whole app: six presets (blue to red at first), or two colors of the user's own. Each of CPU, memory, GPU, drives
  and network can be left plain.
- Meters of cores, engines, drives and memory, and the small graph of each core, have the color of their value now. Graphs of totals
  go from the low color at the bottom to the high one at full scale.
- The high color takes the place of the red. Cached memory is gray, and the letters R and W are dim, and Sliver's graphs of
  reading and writing have the color of text. Figures keep the color of text. The graphs of processes do not change, and Claude's limits have colors of their own.
- *Network*: one color per direction, low for downloads and high for uploads, or by speed. In graphs uploads hang beneath
  downloads, on the same scale, also in Plain.
- In the light theme a color that is too bright to be seen on the glass is shown darker, in the same hue: at least about 3:1
  against the glass. Sliver's squares for the cores fade with a low load besides. The chosen colors themselves do not change.

## Groups

Gadgets are in groups, at most eight. Each is a strip with its own name, gadgets, design, place, layer and glass.

- **First start:** *Performance*, *Time* and, where Claude Code is used, *Claude*, in Panels, one below another at the right edge.
  If they do not fit at full size, Performance goes to the left edge and Claude to the bottom right. Settings from 0.1.0 stay one
  group; *Arrange in groups* makes the same groups of them, after a question, in the look of the first group and with a copy of the
  settings file kept. Gadgets that were off stay off.
- **Beside each other:** groups docked to the same display never cover each other, and keep 6 px between them. One that grows
  pushes its neighbors as little as possible; they go back when there is room. In a corner the upright group stays and the
  flat one ends before it. A floating group may lie over others.
- **Dragging:** a group also snaps to the end of a neighbor. Dropped onto one, it lands at the nearest free place; only if none is
  large enough do the others give way. The outline shows the true result.
- **No room for all:** the groups at an edge shrink together, to 75% at most. Then gadgets are left out, from the last group first;
  every group keeps one as long as it can.
- **Reserve space:** the groups at one edge share one band, as thick as the thickest that reserves.
- **Design button** in the toolbar: a click goes to the next design of that group only, a right-click or Shift+click to the
  one before. The toolbar stays under the pointer meanwhile. Reserved space follows 0.7 s after the last click, so that other
  windows move once.
- **Settings** can add, name, fill, hide and delete groups. Deleting turns the group's gadgets off and can be undone there.

## The strip

- **No permanent controls.** On hover, a small toolbar appears beside the strip (its group's name, move, design, while floating
  upright or flat, layer, with a Claude gadget *read now*, settings), outside its footprint. Nothing in the strip shifts.
- **Moving:** drag the strip. Near an edge of any display, an outline shows exactly where it will land and dropping docks it
  there; anywhere else it floats. The map in settings does the same, with the mouse or the keyboard: an arrow key moves the chosen group
  along its edge, from where it is, by a twentieth of the free length. A neighbor in the way changes places with it, and the others stay. At the end of
  the edge it goes round the corner, and across to another edge or display. Ctrl with an arrow key undocks it. A floating group moves in steps.
- **Sliding:** a docked strip that is dragged stays at its edge and slides along it, until it is pulled 48 px away. It stays
  exactly where it is dropped. Within 16 px of the start, middle or end of the edge it goes exactly there. The place is kept as
  a part of the edge's free length, so it still fits after a restart and when the strip or the display gets another size.
- **Corners:** the edge reached first is kept as long as the pointer stays near it: sliding along the right edge into a corner
  keeps the strip upright, along the top edge flat.
- **Upright or flat:** at an edge the edge decides. A floating group is upright, or flat if the user turns it with the toolbar's
  button or in settings; both are shown only while it floats. Each group remembers its choice. Turned, it stays on its
  display. If a group turns when it is pulled off an edge, the outline shows where and how it will float.
- **Layer:** *On top*; *Normal window*; *Reserve space*, where maximized windows stop beside the strip and which needs a docked one. A
  floating group that reserves space is on top, and the choice is remembered.
- **Normal window:** docked or floating, the group is like any other window. Others can cover it, and a click brings the whole group
  forward, besides what it does otherwise. It stays there until another window covers it.
  Choosing this layer and Show in the tray bring it forward too. After a full-screen app, a lock or the display being off it
  comes back at its old place among the windows. Nothing sends it to the back. Pointing at a part that can be seen works as usual.
- **Right-click on a group:** in every layer it brings the group to the front and opens a small menu: layer, design, settings, hide.
  On a toolbar button the right button goes back one step instead.
- **Active window:** a click on a group that is a normal window makes it the active window, as with any other, so typing no longer goes to
  the app before. In a group that is on top or reserves space only a right-click does. Pointing never does.
- **Full screen:** the strips on a display hide while an app is full screen there. Show in the tray brings it back anyway.
- **Glass:** transparency, blur on or off, dark or light. Text stays solid. Blur has no strength setting because
  Windows does not offer one through the method used.
  Blur needs Windows 11 with transparency effects turned on; otherwise the tint is stronger instead.
- **Settings window:** 860 x 600 and resizable, with the pages Groups, Performance, Calendar, Claude and General. Its map shows the
  groups on the displays, to choose one or drag it elsewhere. A color is tried on the groups while it is being chosen, and Cancel
  brings the old one back. It is saved only once it is accepted, so quitting meanwhile keeps the old one. Theme, second hand and the graphs' minutes apply to all groups.
  Frosted glass too, dark or light like the strips, with a tint of 72% whatever their transparency and blur are (the mockup's 66%
  gives quiet text a contrast of only 3.8). Otherwise an ordinary window: in the taskbar, moved by its title row, closed with its
  button, Alt+F4 or Esc, and usable with the keyboard alone. Pages scroll when the window is low. Without blur it is nearly solid (97%); in high contrast it
  is solid and in the colors of the contrast theme. Text has a contrast of at least 4.5 over anything.
- **Tray icon:** show or hide all, or one group by its name, on top of windows, settings, start at login, quit. *On top of
  windows* is checked when every group is on top or reserves space. Checking it puts those that are normal windows on
  top; unchecking it makes all normal windows.

## Installing and updating

One line in PowerShell, `irm .../releases/latest/download/install.ps1 | iex`, installs or updates sys-stat-widgets for the current user,
without admin rights; the same script installs from a wheel beside it. An update that can't be fetched or started changes
nothing, and Claude Code running sys-stat-widgets' status line does not get in its way. If an update leaves no sys-stat-widgets behind, the script says
so and how to try again. If winfo, the app's name up to 1.0, is installed, it is replaced, and its settings, history and status line are taken over. Uninstalling also takes sys-stat-widgets' status line out of Claude Code's settings. If `claude-usage` is installed the script says that sys-stat-widgets shows the same, and removes nothing.

**From the settings.** *Check for updates* on the General page asks GitHub for the latest release and says whether it is newer. If
so, the button becomes *Update to* that version. A click fetches that release's own install script and runs it in a window that
shows its progress: sys-stat-widgets closes, is updated and starts again, with its settings. The window closes by itself, or stays with its
messages if something went wrong; settings then say so too, if sys-stat-widgets still runs, and it can be tried again. The script runs only if it is
exactly the one GitHub describes. There are no automatic checks. Run from a source folder, sys-stat-widgets can check but not update itself.

## Displays

- The strip remembers its display by hardware identity, not by number.
- If that display is disconnected, the strip moves to the same edge of the main display. It returns when the display does.
- Sizes follow each display's scaling, including when the strip is dragged between displays with different scaling.
- If the strip is longer than the edge, it scales down to no less than 75%. If it still does not fit, gadgets are left
  out from the end, and settings lists which ones.

## Different PCs

| Situation | Behavior |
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
- The same limits hold for three groups in Wide with Claude, processes and a pinned one: 0.151% and 110 MB, from the source folder.
- Nothing is sampled or drawn while the strip is hidden, the PC is locked or the display is off.

## Privacy

No telemetry. Opening a day opens a link, or Outlook, with nothing but the date. sys-stat-widgets itself uses the network for four
things, each only when it is used: Google Calendar, if the user connects it; the calendar link, if the user adds one; Claude's
limits, while a Claude gadget is shown; and updates, only on a click on *Check for updates* or *Update to ...*. Without them it makes
no request at all. The requests for updates go to GitHub and hold nothing about the user, the PC or the installed version. The
install script, once started, gets what it needs as described in the README.

Names of processes stay in memory only, never in the log; only pinned names are in the settings. IP addresses and names of
networks are neither read nor shown.

Events are kept in memory only, never in a file or the log. From Google, sys-stat-widgets asks for the list of calendars, and for the
months that are looked at or, with the calendar in Wide, the current one and those beside it: titles, times, whether an event is
private, and the user's own answer to an invitation. The permissions are read-only. The OAuth client, the sign-in and the names of the calendars are in `google.dat`, encrypted so that only
this Windows user on this PC can read it. Disconnect takes the sign-in back at Google and deletes it here. Whoever has the
calendar link can read the calendar, so it is kept encrypted in the same way, in `calendar-link.dat`, never shown again once
it is saved, and never logged. Remove deletes it; to end the link itself, unpublish the calendar in Outlook. From classic
Outlook, sys-stat-widgets reads only what is listed under "Events from Outlook", on this PC; nothing of it goes anywhere.

**Claude.** Nothing is read before a Claude gadget is turned on. Then sys-stat-widgets reads Claude Code's logs and `stats-cache.json` in its
folder (`.claude`), and keeps when, with which model, in which project folder and with how many tokens each message was answered.
What the user or Claude wrote is not kept and never in sys-stat-widgets' log. The status line command keeps only the limits that Claude Code
hands it. All of this stays on this PC, in `claude.db` or in the database of claude-usage.

The only request about Claude that sys-stat-widgets makes with a sign-in is the backup for the limits, to `api.anthropic.com`. It carries Claude Code's own sign-in, which
sys-stat-widgets reads from Claude Code's file each time, sends nowhere else, and never keeps, logs or shows. With *Ask Anthropic when
that is old* turned off, that file is not even opened; the name of the plan, which is in it, is then not shown.

sys-stat-widgets never renews that sign-in itself: it does not use the refresh token and never writes the file. If the user turns on *Renew Claude
Code's sign-in when it expires*, sys-stat-widgets starts the Claude Code of this PC, which renews its own sign-in and sends Anthropic the
message "Reply with: ok", with nothing about the user or the PC added by sys-stat-widgets. It runs in an empty folder, without tools and
without keeping the session. What it prints is discarded; the log says only whether it worked, or the kind of error. Before that a
request without the sign-in finds out whether `api.anthropic.com` can be reached. From Claude Code's `settings.json` sys-stat-widgets takes the
proxies and certificates for it, which are only handed on, never kept or logged. The time of the last try is kept in
`claude-renewal.txt`.

## Must never happen

- Leaving reserved screen space behind after quitting or crashing and restarting.
- The strip ending up where it cannot be reached.
- Showing an old reading as if it were current.
- Needing admin rights.
