# sys-stat-widgets: architecture

Status: approved 2026-12-24. See [spec.md](spec.md) for what and why.

## Stack

- Python 3.14, uv, Taskfile, hatchling, ruff, pytest, pytest-qt and pytest-xdist, laid out like `claude-usage`.
- PySide6-Essentials (Qt Widgets), with all gadgets drawn by `QPainter`. No web engine.
- Windows APIs through `ctypes`. The only other runtime dependency is `tzdata`, the time zones for Python's `zoneinfo`, which finds none in
  Windows.
- **No database** for readings: the last five minutes live in memory. Settings are a TOML file. Only what is read about Claude is
  in SQLite.
- Installed with `uv tool install` by `scripts/install.ps1`, so each PC needs only uv. An old uv is left alone and only used
  to run a newer one. One script serves three ways: `irm ... | iex`, a script block (for options) and a file beside a wheel.
  The release workflow stamps its version into it, so a release's script installs that release's wheel, taking it from
  beside the script or giving uv its address. It runs inside `& { }` and ends with `exit` only when it runs from a file,
  so it never closes the PowerShell it was piped into. Astral's uv installer runs in a process of its own for that reason.
- The script closes a running sys-stat-widgets with `sys-stat-widgets --quit`, which goes through the pipe of the
  single-instance check, so that settings are saved and reserved space is given back.
  - Before that it loads the wheel in a throwaway environment (`uv tool run --isolated`), which also downloads Python and
    Qt, so an update that can't be fetched or started changes nothing. It stops if sys-stat-widgets is still running afterwards,
    also one that hides its path (started as administrator). If installing fails, the sys-stat-widgets that was there is started
    again, as far as it survived; if it did not, the script says that sys-stat-widgets is not installed now, and how to run it again.
  - Claude Code can start `sys-stat-widgets-statusline` at any moment, and uv removes the old sys-stat-widgets before it meets a file in use, which would
    leave half of it. So that command has another name while uv works, and one that runs is waited for, then ended.
  - uv prints UTF-8, so its folders are read as that, and refused if they can't be right.
  - Shortcuts are made by the installed sys-stat-widgets (`sys-stat-widgets --make-shortcut <folder>`). `-Uninstall` removes them before it
    looks for uv, and before removing sys-stat-widgets it runs `sys-stat-widgets-claude-setup --remove`, which takes out only sys-stat-widgets' own line.
  - Up to 1.0 the app was called winfo. If uv has that installed, the script closes it, installs this app, runs
    `sys-stat-widgets-claude-setup --replace-winfo`, which changes only winfo's own line, and then removes winfo and its shortcuts.
    If installing fails, winfo stays and is started again. The folder with the settings is renamed by the app when it first needs it
    (`paths.py`); while a file in it is in use it goes on in the old one. `protect.py` keeps the old name in what it encrypts with,
    as sign-ins could not be read otherwise.
- **One Python:** 3.14 stands in `.python-version`, in both workflows and in `install.ps1`, and a test compares them. Without it
  uv takes the newest one it finds, such as 3.15 on GitHub's runners.
- **Versions and releases**, as in `claude-usage`: bump-my-version writes `.bumpversion.toml`, `sys_stat_widgets/version.py` and
  `manage_versions.py`, which gives hatchling the version. `release.yml` runs on main by hand, refuses a version that
  is not `X.Y.Z`, and attaches the wheel and the stamped `install.ps1`. Only the
  steps that make the release and push the next version get the write token. `release_notes.py` keeps `RELEASE_NOTES.md` in step.
- Start at login is a shortcut in the Startup folder (`autostart.py`), off by default. Shortcuts are written through the
  shell's `IShellLinkW` with `ctypes`: `WScript.Shell` can't handle names outside the PC's code page.

Reused from `claude-usage` by copying and adapting: `autostart.py`, `startup_error.py`, logging, the
config loader, the single-instance check and the Qt-free launcher.

## Layout

```
sys_stat_widgets/
  model.py          Reading, History, Topology: frozen dataclasses
  config.py         settings: load, validate, save
  paths.py  log.py  autostart.py  startup_error.py
  sensors/
    pdh.py          ctypes wrapper for Windows performance counters
    topology.py     cores and their types, drives, adapters, memory
    processes.py    all processes: number, start, processor time, memory, name
    system.py       number of processes, committed memory, memory of the kernel, time since Windows started
    gpu.py          temperature, clocks, power and fan of a graphics card
    firmware.py     type and speed of the memory modules
    source.py       everything the sampler asks Windows for, behind one interface tests can replace
    sampler.py      one sample per tick -> Reading
  groups.py         make, fill, name, delete and arrange groups
  placement.py      pure geometry: edges, snapping, scaling, several groups at an edge, fallback display
  history.py        five minutes of every graph, in compact arrays
  processes.py      processes added up by program, the top list in a steady order, pinned ones
  month.py          calendar arithmetic
  zones.py          other time zones: what time it is there, and the cities that can be chosen
  calendars.py      where a clicked day opens, and which Outlook this PC has
  events.py         events by day, and the interface of whatever they come from
  outlook.py        classic Outlook: read events, show a day
  google.py         Google Calendar: sign in, keep the sign-in, read events
  calendar_link.py  a published calendar: its link, requests, and the source of its events
  ics.py            reads the iCalendar format: time zones, recurring events
  vault.py          files that only this Windows user can read
  colors.py         pairs of colors, those between them, and which gadgets have them
  updates.py        the latest release at GitHub, and its installer
  view.py           what a drawing is made from: readings and the time, turned into series, marks and texts
  claude/           limits, logs, prices, database, status line, renewing the sign-in and what is said about them; ported from claude-usage
  win32/
    glass.py        blurred panes behind a window
    messages.py     lock, sleep, display, taskbar and settings messages; whether anybody can see the desktop
    localtime.py    the PC's local time
    appbar.py       reserve and release screen space
    zorder.py       on top, brought to the front, the active window; full-screen detection
    monitors.py     which output a display is connected to
    job.py          a program that can be ended together with everything it started
    dispatch.py     automation of other programs (COM), used by the Outlook helper
    protect.py      encryption for this Windows user only (DPAPI)
  ui/
    glass.py        GlassWindow: base of strip, toolbar and flyout; keeps the glass beneath its window
    shadow.py       soft shadow of toolbar and flyout
    painting.py     a painter that always ends and logs what went wrong
    strip.py        the window: layout, drag
    places.py       puts all strips in their places together, and reserves space for them
    controller.py   strip, toolbar, flyout and menu of one group: hover, design, layer, links
    group_menu.py   what a right-click on a group opens
    displays.py     Qt's screens as placement displays
    guide.py        where a dragged strip will land
    graphs.py  tables.py  months.py  what the flyout shows: graphs, words, three months with events
    settings.py     the settings window; groups_page.py, group_map.py, performance_page.py, color_settings.py, pair_chooser.py,
                    zone_settings.py, claude_page.py and form.py are parts of it, frosted.py is its glass and controls
    program_lists.py  the list of processes at the foot of the CPU and memory pop-ups
    claude_tables.py  the pop-ups about Claude
    toolbar.py  flyout.py  google_card.py  link_card.py  update_part.py  tray.py  theme.py
    setup_steps.py  `google-calendar-setup.md`, which is in the package, as a page for the browser
    designs/
      base.py       Design interface, shapes and their painting
      compact_month.py  the calendar of Dials and Panels, used in the strip itself
      sliver.py  dials.py  panels.py  wide.py
      process_list.py  rows of programs, for Wide and the pop-ups
      claude.py     Claude's gadgets for every design, with claude_<design>.py and claude_parts.py
  service.py        timer that connects sampler to UI; events; updates; settings that follow edits of the file
  claude_service.py keeps Claude's numbers current on worker threads
  cli_tools/        launcher, app, the helper that talks to Outlook, and `sys-stat-widgets-statusline` and `sys-stat-widgets-claude-setup`
```

Everything outside `ui/`, `service.py`, `claude_service.py` and `cli_tools/` is Qt-free, so it can be tested without a window.

## Data flow

Timer -> `Sampler.sample()` -> `Reading` -> `History` -> `View` -> the strip repaints only gadgets whose drawing changed.

The strip draws from `History`, whole readings of the last minute. The pop-ups' graphs come from `history.Trace`: one array
of 300 four-byte numbers for each core, the total, every GPU and its memory, download and upload. That is 34,800 bytes on
the current PC (24 cores, one GPU) and 160 KB for 128 cores. Adding a second takes 0.03 ms. A second without a reading is NaN,
which the graphs leave open. Graphs are only worked out while their pop-up is open: 8 ms a second for the CPU pop-up with
one minute, 26 ms with five.

The timer is aimed at just after each full second, so the clock is right. The time comes from `GetLocalTime`, which follows
time zone changes while the app runs. The timer stops while the strip is hidden, the PC is locked or asleep, or the
display is off (`WM_WTSSESSION_CHANGE`, `WM_POWERBROADCAST` with `GUID_CONSOLE_DISPLAY_STATE`). On return it takes a sample
at once. Should Windows' message about the return be missed, the pointer on the strip counts as one. In a remote session the
state of this PC's own display is ignored.

A reading that fails is logged once and unknown for that sample. The others go on, and drives stay listed, so the strip keeps
its size.

Sampling runs on the UI thread at first. Measured on the current PC (32 threads, about 1000 GPU Engine instances), 40
full samples one second apart: 3.3 ms on average, 4.6 ms at most, and 1.6 ms of processor time each. Opening the query
takes about 120 ms once. If any PC exceeds 10 ms, sampling moves to a worker thread. The sampler's interface does not change.

## Readings

All rates come from Windows performance counters (PDH) in one query, added with `PdhAddEnglishCounterW` so they work on
any Windows language.

| Reading | Source |
|---|---|
| Per-thread CPU | `\Processor Information(*)\% Processor Time` |
| GPU usage | `\GPU Engine(*)\Utilization Percentage`: sum by engine across processes, then take the busiest engine per adapter |
| Video memory used | `\GPU Adapter Memory(*)\Dedicated Usage` |
| Main memory used by a GPU that shares it | `\GPU Adapter Memory(*)\Shared Usage` |
| Video memory total, adapter name | DXGI adapter description, matched by LUID |
| Drive read and write | `\LogicalDisk(*)\Disk Read Bytes/sec` and `Write` |
| Drive space | `GetDiskFreeSpaceExW`, every 30 s; removable drives every 5 s |
| Network | `\Network Interface(*)\Bytes Received/sec` and `Sent`, for the adapters `GetIfTable2` calls physical and connected (listed again every 5 s) |
| Memory | `GlobalMemoryStatusEx` |
| Clock speed | `\Processor Information(_Total)\Actual Frequency` |
| Memory that is free and empty | `\Memory\Free & Zero Page List Bytes`; "cached" is what is neither in use nor empty |
| Memory waiting to be saved | `\Memory\Modified Page List Bytes` |
| Paging | `\Memory\Pages/sec` times the size of a page |
| Memory of the Windows kernel | `K32GetPerformanceInfo`, `KernelTotal` |
| Type and speed of memory modules | SMBIOS tables of type 17 through `GetSystemFirmwareTable`, once at the start |
| Temperature, clocks, power, fan of a GPU | `D3DKMTQueryAdapterInfo` in gdi32, the adapter opened by its LUID and closed again |
| Drive busy | `\LogicalDisk(*)\% Idle Time` |
| GPU engines | the same counter as GPU usage, busiest engine of each kind |
| Kind, link speed and totals of adapters | `GetIfTable2`. Its rows also hold the adapter's description, which is only used to match counters |
| Number of processes, commit, time since start | `K32GetPerformanceInfo`, `GetTickCount64` |
| Processes | `NtQuerySystemInformation`, one call for all |
| Core types | `GetLogicalProcessorInformationEx`, efficiency class per core |

Checked on the current PC without admin rights: every row above (the GPU's with one NVIDIA card only), including the core types (8 performance cores with two
threads, 16 efficiency cores with one).

- **Newly started apps:** a wildcard counter is matched again on every collection. A process that began using the GPU
  after the query was opened showed up in `GPU Engine(*)` at the next one-second samples (14 new instances, with its load
  on the 3D engine) and was gone after it ended, without adding the counter again.
- **Unknown values:** rates need two samples, so the first sample has none. After a pause of more than 5 seconds they are
  also unknown once, because they would be the average over the pause.
- **Idle threads:** Windows books idle time late, which can make a load negative. PDH calls such a value invalid, and
  refuses every thread's value if it happens to the total (14 of 100 samples at 0.1 s, 2 of 60 at 0.3 s, 0 of 150 at 1 s
  on this PC; likelier on an idle one). So CPU load is worked out from the counter's raw idle time, and limited to 0-100%.
- **More than 64 threads:** counter names are "group,number". If the first number turns out to be a memory node instead,
  the names are matched to threads by order. Tested with made-up data only; no such PC was available.
- **Several GPUs:** the busiest is chosen on smoothed load, so a short burst does not switch the gadget. The list is read
  again when an adapter appears, disappears or restarts. While a counter belongs to an adapter Windows does not list yet
  (driver update, login), it is read again after 5, 10, 20 seconds and so on, at most 5 minutes apart.
- **Integrated graphics (decided 2026-12-24):** a GPU with less than 1 GiB of its own memory works mostly in main memory.
  For those, used and total are dedicated plus shared. Other GPUs show only their own memory. When loads are equal, the
  GPU with its own memory is shown.
- **What a graphics card says about itself:** `KMTQAITYPE_ADAPTERPERFDATA` (62), its caps (63) and `NODEPERFDATA` (61, of engine 0,
  which draws). No maker's library is needed. Structures are as in the documentation of d3dkmthk.h. Windows takes only its own
  size of them: build 26300 wants 56 bytes for the engine's, without the documented last field, so both sizes are tried and the one
  that works is remembered. Zero means "not given", except for the fan of a card that reports a highest speed. The measured cost
  is 0.006 ms for a reading.
  - It is read every other second while a `StripController` says that Wide or Panels show the GPU (`gpu_wanted`). Nothing says
    whether asking keeps a card awake that Windows has turned off to save power. So in a PC with two
    or more GPUs, one that is not known to share the main memory is asked only while its counters show work and for 10 seconds
    after. No such PC was available.
  - `GpuFigures` tells "not given" (`None`, left out) from "not known now" (NaN, a dash). A figure once given stays, so that a
    failed reading does not change the height of a group. `Gpu.figures` is `None` until the card was asked. A figure that only
    another card has given is NaN too, and `view.most_figures` gives the most any card has: Wide and Panels take their size from it.
  - `Gpu.shared` works the same way, and `Reading.memory_gives` names the figures of the memory this PC has ever given. Paging is
    given up after two failed tries at the start.
- **Memory modules:** firmware is often incomplete. Empty slots are skipped, a type is given only if all modules agree, and
  the speed is the lowest one set, never the one a module could reach. What makes no sense is left out.
- **Clock corrections:** processor counters are stamped with the time of day, somewhere while they are collected, which can take
  long the first time. If the stamps differ by more than 20% from every time that can really have passed, CPU load is unknown
  for that sample.
- **Drives:** fixed and removable drives with readable space. Network and optical drives are left out.

## Calendar events

`EventSource.read(first, after)` gives the events of some days and says how it went. It may block: a `Feed` calls it on a
thread of its own and keeps the last good answer in memory. `CalendarService` has one feed for each connected calendar and
turns them into the columns of the pop-up. Another source, such as Microsoft Graph, needs only a class with `read` and
`close`. A question can change while its answer is on its way, for example when a calendar is turned off. Questions are numbered, an
answer to an older one is dropped, and the feed asks again. Another account or client gets a feed of its own; the old one is
closed and its answers are ignored. Nothing is read while the pop-up is closed. While it is open Outlook is asked again after 5 minutes, or on opening
if the last answer is older than a minute; after a failure from 15 seconds on, up to a minute apart. After a refusal it is
not asked again until sys-stat-widgets restarts or the setting is turned off and on.

**Outlook is read by a helper process** (`cli_tools/outlook_helper.py`) that lives for a moment and writes JSON to a pipe. COM
calls into Outlook wait as long as Outlook is busy, for example while it shows a question. A thread stuck like that can't be
ended, and a mistake in the hand-written COM calls would take the strip along; a process can simply be killed, which happens
after 20 seconds. It costs a third of a second of start-up and no memory in between. It uses `GetActiveObject`, which finds
a running Outlook and never starts one. The order matters: sort by start, include recurring events, then restrict to the
visible months, so that a calendar with thousands of items is not walked through. At most 2000 events or 12 seconds; days
after that say so. Titles never appear in `repr`, in the log or in error messages, and the helper's error output is thrown away.

**Google** (`google.py`) is read directly on the feed's thread, as its requests have time limits: 15 seconds without an answer and
60 for a whole read. Only the standard library is used. Google's own packages would add some ten more for what is one form, one
answer from the browser and two addresses to read. `http`, `ssl` and the encryption load only once Google is connected.

- *Signing in* is OAuth 2.0 for installed apps: the system browser, PKCE, a random `state`, and an answer to a random port on
  127.0.0.1 that no other program can share. Requests without the right `state` get "404" and do not end the wait. Google's
  addresses are fixed, whatever the client file says, and redirects are not followed, as they would take the token along.
- *Kept* in `google.dat`, encrypted with DPAPI: client, refresh token, account name, and the calendars with their choice. Not in
  `config.toml`, which people copy and share. The access token lasts an hour and stays in memory. If saving fails, sys-stat-widgets tries
  again for a moment, then every 30 seconds and when it ends. The old file is deleted only if its sign-in no longer holds.
- *Reading*: `singleEvents` has Google expand recurring events. At most 4 pages of 2500 events for each calendar; days after that
  say so. The list of calendars is read again every hour. Times are converted by Windows with the rules of that year.
- *Pace*: again after 10 minutes, or on opening after 2; after a failure from 30 seconds on, doubled each time up to 30 minutes.
  Opening the pop-up never waits longer than 2 minutes, unless Google said how long in `Retry-After` (at most a day). After `invalid_grant` not until the user signs in again.
- *Refusals*: a 403 with `requiredAccessLevel`, `forbidden` or only `PERMISSION_DENIED` is about one calendar, such as one shared
  for free/busy only. That calendar is skipped, unless no other could be read either. A missing permission asks the user to sign
  in again; every other 403, such as `rateLimitExceeded`, is a failure of the whole read. Google documents the limits, but not
  the answer for a free/busy calendar, so that one is not checked with a real one.
- Errors carry Google's one-word reason at most. The log has the kind of failure or its number, never an address or an answer.

**The calendar link** (`calendar_link.py`, `ics.py`) takes the column of Outlook, in place of classic Outlook.

- *Addresses.* The two links differ in how they end: `calendar.html` at Microsoft 365 and `index.html` at Outlook.com become
  `calendar.ics`, and `/calendar/published/`, which the browser shows, becomes `/owa/calendar/`. An unknown link gets no 404
  from Outlook but a redirect to `errorFE.aspx?httpCode=404` (tried with made-up links on 2026-12-24).
- *Requests:* HTTPS only, 15 seconds without an answer, 60 in all, after which the connection is cut, also under a server that
  sends a byte now and then; 20 MB, at most 5 redirects, no cookies. The name is
  looked up once, every address must be public, and the connection goes to that address; so neither a link nor a redirect
  leads into the user's own network. Behind a proxy the proxy looks the name up, so only addresses written as numbers are
  checked. **Known limit:** a name that leads into the private network is then not refused. That matters little, as the proxy decides
  what it lets through, and what comes back is shown only if it is a calendar.
- *Pace:* the source keeps the whole calendar in memory, so other months need no request and also show offline. It asks
  again after 15 minutes, with `If-None-Match` and `If-Modified-Since`; after a failure after one minute, or as long as
  `Retry-After` says. `Events.as_of` tells the feed how old its answer is.
- *Own reader rather than a package.* `recurring-ical-events` is under the LGPL; `icalendar` (BSD) took 3.5 s and 48 MB for
  5000 events, `ics.py` 0.15 s. `python-dateutil` (BSD) goes through a series from its first day, and on to the year 9999
  for a rule that nothing fits. It is used in the tests instead: 3000 random rules gave the same dates.
- *Time zones:* as the file defines them, else by the Windows name, else by the IANA name, which Windows' own ICU
  translates. An unknown one counts as this PC's. A series keeps its time of day in its own zone.
- *Budget:* what repeats is worked out in steps, at most 200,000 for a calendar and 40,000 for one event, which took 0.6 s at most
  in tests. Events that need little come first; what is left out is counted and logged. The last answer is kept
  until the calendar, the days or the PC's time zone change. 5000 single events of a year take 0.02 s, 5000 weekly
  series 1.3 s (before 0.6 s and 8.7 s).
- *Not read:* rules by hour, minute, second or week number, which Outlook does not make. Such an event is skipped and
  counted in the log.

**The new Outlook** (`olk.exe`) offers other programs no automation, and Microsoft documents no link to a day in it or in
Outlook on the web. Days open at `https://outlook.office.com/calendar/view/day/2026/12/24`, the address the web app itself
shows. As the app for mail links the new Outlook is an `AppX...` name; its application id tells which app that is.

## Processes

`ProcessWatch` reads all processes in one call, at most every 2 seconds, and only while a `StripController` says that a list can
be seen (`processes_wanted`). A process is known by number and start time, so a number that is used again is another process.
One that started since the last reading counts with all its time; one that ended counts no more. A gap of more than 5 seconds
starts over. Loads are smoothed, and two programs change places only when they differ clearly (`steady`). Names come with the
data, need no further call, and characters that can't be shown are replaced.

Cost on the current PC with 412 processes: 8.7 ms each time on the UI thread, so 0.43% of one core or 0.013% of the PC. The whole
of sys-stat-widgets, 45 s each: Wide 0.027% of the PC and 87 MB, Sliver 0.014% and 82 MB, Sliver with the CPU pop-up and its list 0.042% and
90 MB.

The next events in Wide come from `CalendarService.follow`. It reads the months the pop-up opens with, so both use one answer.
While the pop-up is open it decides what is read, and Wide shows what it had.

## Claude

`ClaudeService` runs four kinds of jobs, each on a thread and a connection of its own and never two of a kind at once: look at the
database (every 30 s), read the logs (60 s), ask the backup source (when due), have an expired sign-in renewed (if turned on). It runs only while a group with a
Claude gadget can be seen. Its `ClaudeView` is a field of `View`. Switches change `Config` and the last view at once, without a new look.

- **Database:** `claude.db` beside the settings if it is there already, else `usage.db` in claude-usage's folder, else a new
  `claude.db`. So history stays when claude-usage comes later; copying it into the other app's file would risk more. sys-stat-widgets never makes that
  folder. A damaged `claude.db` is renamed to `claude.damaged-<time>.db` and begun anew from the logs. claude-usage's file is never
  moved or replaced; the Claude page says that it is damaged. Both apps write at once: WAL, a busy timeout of 5 s (0.2 s in the status line), `BEGIN IMMEDIATE`, and messages saved by
  their ids, so that reading a log twice counts nothing twice. The schema stays at claude-usage's version 3. A file with a higher
  number is only read, which is checked again under the lock of every write. A sys-stat-widgets started with `SYS_STAT_WIDGETS_HOME` ignores the real
  `usage.db`, unless `CLAUDE_USAGE_HOME` names it.
- **Logs** are read on from where they ended the last time; from the start if one shrank or was replaced. A last line without its
  end waits. A line or file that can't be read never stops the others. Days before the oldest log come from `stats-cache.json`, which knows no types and so has no cost.
- **Which limit counts:** a Claude Code session that is idle can redraw its status line with old numbers. So a status line's number
  is ignored if its window has ended, or if a later reset or more use in the same window is known. The endpoint's
  answer always counts. The rule holds for saving and for reading, as claude-usage's status line writes into the same database.
- **Times** follow the PC's time zone while sys-stat-widgets runs (`localtime.py`); Python would keep the one it started with.
- **Status line:** `sys-stat-widgets-statusline` prints first and saves then, always ends with 0 and never loads Qt; it takes about 0.1 s.
- **Setup** changes only `statusLine` in `settings.json`: a copy first (`settings.json.bak-sys-stat-widgets`, never overwritten, and
  `settings.json.bak-sys-stat-widgets-<time>` for each change), then a new file in place of the old, unless that changed meanwhile. Nothing is
  written if any other value would not come back exactly as it was, such as a number with too many digits. claude-usage's own status line serves sys-stat-widgets as well and is left alone.
- **Backup source:** `limits_api.py` alone knows the undocumented `GET /api/oauth/usage` and the sign-in. Redirects don't get the
  sign-in, and of an error only its kind is logged. An expired sign-in is raised as `SignInExpired`, so that the service can tell it from other errors. A limit of a single model goes when
  the last good answer no longer has it; the two main limits always stay.
- **Renewing the sign-in:** `renew.py` runs Claude Code itself (`claude -p`, the smallest model, no tools, settings or session log), so
  the app never uses the refresh token or writes the credentials file. Whether it worked is judged only by the file: it has to hold a
  token that has not expired. It is not opened if the backup source was turned off meanwhile.
  - *Program:* from an absolute folder on the PATH or from `~/.local/bin`, never from the current folder. npm's `claude.cmd` is run by
    the system folder's `cmd.exe` with its path always in quotes; one with a % in its path is passed over, as cmd.exe would change it.
  - *Ending it:* it runs in a job object (`win32/job.py`), which is ended only after 120 s awake. Killed at the wrong moment, Claude
    Code can lose its sign-in: the old refresh token is used up and the new one not saved. So it goes on when sys-stat-widgets ends or
    crashes, what it leaves running goes on too, and its automatic update is turned off for this run.
  - *Environment:* of the variables for Claude Code only a few go along, so that it can't use an API key or another provider from
    there. Proxies and certificates in the `env` of the user's `settings.json` are added by name, as `--setting-sources ""` leaves
    them out. By its documentation Claude Code can fall back to a profile of `ant auth login`, billed to that organization, when its
    own sign-in has expired; `ANTHROPIC_CONFIG_DIR` points to an empty folder, so that it finds none. Not prevented: an API key that
    `/login` itself saved, and a provider or gateway that a company's managed settings prescribe.
  - *Folder:* the empty folder `renew` beside the settings, always the same one.
  - *When:* `ClaudeService` starts it after an answer that the sign-in has expired, if `limits_api.reachable` finds Anthropic, and
    then asks once more. The next try by itself is an hour later at the earliest (`pace.RENEW_S`). `claude-renewal.txt` keeps the time
    over a restart; it is not in the database, whose schema is shared with claude-usage. *Check now*, the toolbar's *read now* and
    turning the setting off and on need not wait. After exit code 0 with a sign-in that is still expired, the file also keeps time and
    size of the credentials file, and nothing is tried by itself until these change. A time in the future, after the clock was set back, never holds anything up.
- **Prices** are a table in `pricing.py`, with the date they were checked.
- **Models** go by the name that `model_name` makes of an id, so that all ids of one model add up. Names and prices strip an id
  in the same way (`bare_id`). For a limit only the rest of the day in which its window began is asked of the database; the days
  after it are added up already. With 1,000,000 made-up messages in 90 days that takes 1 to 4 ms a limit, on the worker thread,
  of the 0.5 s that a look takes. Whole days known only from `stats-cache.json` are in it, the first day of the window not.
  `Usage.caveats` keeps by model which tokens were guessed, unpriced or without a type, so that a limit of one family says only
  its own.
- **Colors of models** are `model1` to `model4` in `theme.py`. `assign_colors` in `claude/view.py` leaves a model among the four
  largest the color it had and gives a new one a free color, by name. `ClaudeService` keeps the colors given while the app runs
  and puts them on each view on the thread of the UI. A test checks them for contrast and color
  blindness. In Wide the legend takes its height from the chart, so the gadget keeps its size.
- **Cost of running**, with 100,000 made-up messages: 0.024% of the PC and 92 MB, against 0.020% and 83 MB without
  (`task perf -- --design panels --claude`).

## Designs

A design turns readings into a list of shapes and knows nothing about docking or painting:

```python
class Design(Protocol):
    thickness: int
    def draw(self, gadget: GadgetId, vertical: bool, view: View, browsing: Browsing) -> Drawing | None: ...  # None: nothing to show on this PC
    def arrange(self, drawings: Sequence[tuple[GadgetId, Drawing]], vertical: bool) -> Layout: ...  # places, glass panes
```

A `Drawing` is a size and boxes, lines, circles, paths and texts with names of colors, or colors as "#rrggbb". Two drawings can be compared, which is
how the strip knows what to repaint: a clock without a second hand once a minute, for example. It also lets tests check
positions without comparing pixels.

A drawing can also have spots that answer clicks: the calendars of Dials, Panels and Wide, and its events and processes. The strip then handles the pointer
itself. `Browsing` tells the design which month is shown and what is under the pointer.

A drawing can have `zones` too: parts with a pop-up of their own (a day, a column, a limit) or switches. The strip marks the one under
the pointer and the controller fills the pop-up for it. A drawing with `panes` has glass for each part instead of one: the limits
in Panels and Dials, which are one gadget however many there are.

**Colors by load.** `View.colors` is `None` while they are off, and then designs draw exactly what they did before there were any;
a test compares that with codes kept from then (`tests/plain_drawings.py`). `View.pair` gives the pair for a gadget that has color.
The pair of Claude's limits is `ClaudeView.limit_colors`, `None` in Plain; `claude_parts.limit_color` applies it in every design.
`Pair.at` mixes in OKLab, rounded to a hundredth and cached, so a drawing changes no more often than its figures. Graphs of totals
have a `Ramp`: the pair and the heights of its two ends. The painter makes a gradient of five colors from it, also cached. Two graphs
of the network share one scale, so equal speeds have equal colors in both. In the light theme `ui/theme.py` passes such colors
through `colors.on_light`, which scales their linear RGB down to a luminance of at most 0.185: the hue stays, and only what is
painted changes, not the drawing or the settings.

Adding a design or gadget means adding one drawing function per design, with no change to the strip.

## Window and glass

The strip is one frameless Qt tool window. The toolbar and flyout are separate windows, so they never change its size. None
takes the focus, except a strip in the layer *Normal window* when it is clicked, and any strip on a right-click.

**Choice (plan step 2): a second window with composition blur beneath each of them.** `win32/glass.py` makes a window that
never gets the focus or a click, directly beneath the content window. In it Windows.UI.Composition draws one host backdrop
visual per pane, cut to a rounded rectangle. The content window paints tint, light edge and gadgets, all antialiased.
Needs Windows 11 (build 22000).

| Question | Answer | Evidence |
|---|---|---|
| Does blur stop at the panes, leaving gaps clear? | Yes, with smooth edges, circles too | `scripts/glass_check.py`: photographed with blur on the left, none on the right |
| Do clicks in the gaps reach what is behind? | Yes | `WindowFromPoint` in gaps and on panes, at 100% and 150% |
| Does it look right behind the strip, toolbar and flyout? | Yes | The same photographs, of all designs, dark and light |
| Does the glass stay directly beneath after a drag and a layer change? | Yes | `GetWindow`, asked after each |

Accent blur (`ACCENT_ENABLE_BLURBEHIND`), which `claude-usage` uses, was tried first and dropped: it ignores the window's
region and fills the whole rectangle. `uv run python scripts/glass_check.py` takes the photographs again, into `build/glass`.

- **Following the window.** `ui/glass.py` is the only caller. It moves both windows in one step while dragging
  (`DeferWindowPos`, physical pixels), puts the glass back beneath when Windows reports a new stacking order, and redoes the
  shapes when the scaling changes.
- **Making it again.** After unlock, resume or a display change the glass is closed and made anew. When a Windows setting
  changes, it is checked again whether transparency effects are on.
- **Old blur.** Windows keeps the blurred picture until something it takes for a change, and misses some: a window that
  slides away left part of its color in about 6 of 10 tries, and a window that appears just as the strip shows was
  missed in 11 of 14. Every second, and 0.4 s after the glass is made or restacked, the opacity of the glass window changes
  between 255 and 254 of 255, which makes Windows look again. That corrected all 21 such cases on this PC. Changing an
  opacity, offset, size, clip or brush inside the composition did not. Cost, from a test with 20 a second instead of one:
  about 0.07% of one core in dwm.exe, 0.03% in sys-stat-widgets and 0.01% of the GPU.
- **Shadow.** The toolbar and flyout have the mockup's shadow (`ui/shadow.py`), in a third window beneath the glass that lets
  clicks through. Painted in the content window it would catch them, because its pixels are not fully transparent.
- **Without blur** (Windows 10, transparency effects off, or a failure) the tint is made stronger, so text stays readable.

## Layers

`Backing.on_top` is `True` (On top, Reserve space) or `False` (like any other window: Normal window). The toolbar, the flyout and the
menu are always on top.

- **Raising.** `Strip.come_forward` puts the window among the topmost ones and takes it out again, which leaves it above all
  normal windows; the glass follows, as after every new stacking order. Then `zorder.make_active` makes it the active window with
  `SetForegroundWindow`. Windows allows that to the program that got the last input, which is the click. It is done on pressing the
  button, so a drag can follow. Nothing sends the group back: other windows cover it when they are used.
- **Shown again.** A hidden window keeps its place in the stack, but showing it raises a normal one. So `GlassWindow.setVisible`
  looks which window is above it (`zorder.window_above`) and puts a *Normal window* group beneath that one again after showing it.
  `Backing.follow` raises only for a new choice of layer, and `App` only for Show from the tray.
- **The menu** (`ui/group_menu.py`) opens when the right button is released, without waiting for an answer, so the gadgets go on. Every controller keeps
  one and fills it anew, as Qt closes an open menu when another is deleted. Qt may not hear of a click in another program. So a right-click
  makes also a group on top the active window, and while the menu is open `zorder.elsewhere` looks every 150 ms whether the active window is
  another program's.
- **Alt+F4** reaches an active strip. `GlassWindow` swallows it (`WM_SYSCOMMAND`), as the group would be gone until a restart.
- **Up to 1.0.6** there was a layer *Behind windows*. `behind` in a file is read as `normal`, which is no mistake in the file.
- Not tested live yet: see [manual-tests.md](manual-tests.md), *Layer and tray*.

## Other time zones

`Config.clock_zones` has up to three `ClockZone`, an IANA name, a name to show and the city that was chosen, if the zone
is not named after it: Mumbai and Kolkata are both `Asia/Kolkata`. `service.py` puts their times on `View.zones`, worked out from
the time in UTC. A zone that is not known is left out and logged when the file is read, and again in `zones.times`, so the clock never fails for one.
`zones.py`, `zoneinfo` and `tzdata` load only when zones are chosen or the settings look for a city. The list to choose from
is made from the tables in `tzdata`, with countries; large cities without a zone of their own, such as Mumbai, are added in `zones.py`.

## Groups

A group is a `StripConfig`. `App` has one `StripController` for each; they share the sampler, the calendar, the tray and one
`Places`. After a change `groups.match` finds which controller goes on with which group, so windows are not made anew.
  The controller of a group that is gone destroys its windows and glass (`discard`).

- **Placing.** Only `Places.refit` moves strips. It gives all of a display to `placement.arrange`, a function of the settings and
  sizes alone: nothing is remembered, so a neighbor that gave way goes back by itself. Along an edge `spread` finds the places
  that differ least from the wanted ones (least squares, order kept). `land` tries the plain place and both sides of every
  neighbor, and takes the one that moves the others least. The outline and the map in settings use the same functions.
- **Arrow keys in the map.** Groups that share one place in the settings lie elsewhere, as `arrange` stacks them. So `Places.steer` and
  `placement.slide` start from where `arrange` puts a group, not from its setting. They give the settings of every group that changes: usually the one
  that moves and the neighbor it changes places with, or of all at that edge if the others would not stay otherwise. Parts of the free
  length made from real places always have the order of these places, so it holds after a restart.
- **First start.** Claude's gadgets have their size only once there is something to show, so the groups are spread after Claude's first
  view, or after 10 seconds without one. Within these 10 seconds they also wait for the first
  figures of the shown graphics card, which decide how high its gadget is. A card that sleeps may give none until then.
- **Reserved space.** `AppBars` has one `AppBar` for each edge of a display. One strip's window holds it for all, and another
  takes over only when that one is hidden, moved or closed. `reserved-space.txt` lists all these windows, for after a crash.
- **Full screen** is looked for once per display with groups. A covered strip keeps its place and space.
- **Settings window.** It holds the settings. Its pages get every change and report theirs, so that they always agree. The tab
  Claude shows where Claude Code's folder exists.

## Docking and displays

- `placement.py` takes display rectangles, scaling, edge and strip length, and returns a rectangle. No Windows calls, so
  every multi-display arrangement can be tested, including negative coordinates and mixed scaling.
- **Corners.** `snap` is given its own last answer and keeps that edge while the pointer is within 44 units of it, so the way
  into a corner decides the direction. The outline (`ui/guide.py`) is the rectangle that docking will use, from the same
  functions.
- **Sliding.** While a drag of a docked strip is attached to its edge, only the pointer's movement along the edge counts.
  `settle` turns the place it is dropped at into `start`, `middle`, `end` or `free` with a part from 0 to 1 of the free
  length, and `dock` turns that into a rectangle; the outline uses both, so it can't differ from the result. A strip that
  fills its edge has nowhere to slide and keeps the place it had.
- **Upright or flat.** `StripConfig.upright` is the only place that decides it: by the edge, or while floating by `flat`. A strip
  that is pulled off its edge keeps its direction until it is dropped; the outline shows the place if it turns. The toolbar turns
  only once the pointer has left it, so that its button stays under the pointer.
- **Contrast themes.** The settings window asks Windows for the colors, as Qt's palette can follow later, and looks again after
  each message about settings, colors or theme.
- With *Reserve space* the band still takes the whole edge, since Windows knows no shorter one.
- Displays are identified by manufacturer, model and serial number. Without a serial number the output is added: the
  monitor's device path from `EnumDisplayDevicesW`, because `QScreen.name()` is the same for two displays that are alike.
  The name does not depend on what else is connected. If the exact name is not there, a display of the same name at another
  output is taken.
- **Layout and drawings** are replaced together, by `refit` only. While the strip is dragged they stay, and gadgets that come,
  go or change size wait for the drop. A drag also ends when the window loses the mouse, such as by Win+L.
- When a window arrives on a display with other scaling, Windows can resize it once more. The strip checks its place after
  every move and resize, and corrects it up to three times. Not tested live: only one display was available.
- **Full-screen apps.** With every sample, and once a second while hidden, the windows are gone through from front to back
  (0.05 ms). The frontmost ordinary window on the strip's display decides: borderless and as large as the display hides the
  strip. Windows' own windows, click-through overlays and small windows that stay on top are passed over. A maximized
  window with a frame never counts, and on a display without a taskbar neither does one with a title bar: apps that draw
  their own can be exactly as large as the display. Reserved space is kept meanwhile, so other windows don't move. The log
  says which kind of window it was.
- If the match is wrong, the tray offers *Show* while the strip is hidden this way. That window is then disregarded until
  it changes its place or kind, or another one is matched.
- *Show*, from the tray or by starting sys-stat-widgets again, also ends an assumed absence (lock, sleep, display off), in case the
  message that ends it was missed.
- *Reserve space* registers the strip as an app bar (`win32/appbar.py`, `SHAppBarMessage`), which also places it correctly
  beside the taskbar and other app bars. It is released on quit, hiding, layer change and undocking; while the strip is
  dragged the space stays until it is dropped. Windows is only told of real changes, so its own message about a new work
  area causes no loop. The strip counts its own space as free, because Windows takes it out of the work area.
- After a crash: the window's number is in `reserved-space.txt` while it holds space. At the next start that space is given
  back if the window no longer exists. In a test with a killed process Windows 11 had already done so within 0.3 s.
- When Explorer starts again it has forgotten who reserves space. Its message `TaskbarCreated` makes the strip reserve again;
  Qt puts the tray icon back by itself.
- After space is given back Qt's work area is the old one for a moment. Until it changes, the strip counts the space as free,
  so it stays where it is.
- Tested live on all four edges of one display at 100%: the work area shrank by exactly 64 px each time, above the taskbar
  at the bottom, and was the same as before afterwards. Not tested live: other scalings and several displays.
- Display changes and scaling changes trigger placement again.

## Settings

`%LOCALAPPDATA%\sys-stat-widgets\config.toml`, separate on each PC. Tests redirect it with `SYS_STAT_WIDGETS_HOME`. Invalid values fall back
to defaults and are logged. Writes go to a temporary file first, then replace the original. A locked file is retried for
half a second. sys-stat-widgets looks once a second whether the file changed, by the folder's list and
without opening it, so edits by hand apply at once. Qt's file watcher kept it open, for which Windows refused an editor's
save now and then (125 of 1500 tries; without it 1, from some other program).

A file with one group and nothing that only 1.0 writes is from 0.1.0, or written by hand for it. There, usual gadgets it does not
mention are added at the end, as 0.1.0 did. In every other file a gadget that is not mentioned is off.

`ui/settings.py` is a window with a `Config` of its own that it shows and sends on after every change. `ui/frosted.py` has its
glass and controls: a `GlassWindow` that is an ordinary window to Windows, styled by a style sheet, with the parts painted that
a style sheet can't do. The glass is a separate window that Windows would leave behind when the user goes to another virtual
desktop, and Windows sends no message about that, so while it is open the window looks five times a second whether it is
hidden that way. The colors of the user's own are chosen in Qt's color dialog, which works with the keyboard. It has no parent widget, as that window's style would
make it unreadable, but it belongs to the window for Windows, and is on top so that groups which are can't cover it. A color
that is being tried goes only to `Service.try_colors`, which puts it on the views; the settings and the file get it on OK.

The app applies a change at once and saves it 0.4 s after the last one, because the transparency slider changes many times a second.

No setting the user wrote is lost on a save. The file is read again first, and once more just before it is replaced:
settings edited by hand since then are kept, unless the app changes the same one. If any setting in the file was not used as
written (locked at startup, a typo, a gadget in two groups, an unknown, rejected or out-of-range value, the same setting changed twice), the file is
first copied to `config.kept-<time>.toml`. Comments are not kept and do not cause a copy; the first lines of the file say so.
A file that can't be read is never replaced. While it can't be, it is tried again every 5 seconds. A change that could not be
saved is kept in memory, joined with later edits by hand, and saved with the next change or at the end.

## Updates

`updates.py` asks and fetches, `service.Updates` does that on a thread, one thing at a time and only after a click, and
`ui/update_part.py` shows it.

- *Check:* `GET api.github.com/repos/bmanc2000/sys-stat-widgets/releases/latest` without a sign-in, of which GitHub allows 60 an hour for each network.
  Only `tag_name`, which must be `vX.Y.Z`, and the `digest` of the asset `install.ps1` are used. A `-dev` version is older than
  its release. HTTPS only, also after a redirect; 15 seconds without an answer, 60 in all; 2 MB.
- *Fetch:* the address of the script is made from the checked tag, never taken from the answer. Without a SHA-256 digest, or with
  another one, nothing is saved or run. This finds a damaged or swapped download; it does not protect against somebody who can
  publish releases.
- *Run:* `update\install-X.Y.Z.ps1` in the data folder, by Windows PowerShell in a new console. An outer PowerShell runs the script in
  an inner one, as the script ends with `exit`, and waits for Enter if that failed. It starts in the data folder and finds the script from
  there, so no user name has to be quoted, and no folder of the installed app is in use.
- *It outlives the app.* uv's launcher has the app in a job that ends with it, but with `SILENT_BREAKAWAY_OK`, so what the app starts is
  not in that job. Tried on 2026-12-26 with uv 0.14.0, also with the launcher killed.
- The script closes the app through `--quit`. If its window ends while the app still runs, the update did not finish. If the app
  quits during the download, no script is started. A start of the app deletes scripts that are not of a newer version; that of
  a failed update stays, as its window says how to run it again.
- `uv-receipt.toml` in `sys.prefix` tells an installed app from one that runs from a source folder.

## Testing

- Unit: placement, config, calendar maths, sampler with recorded counter data from different PC shapes (4 threads, hybrid,
  128 threads, no GPU, two GPUs).
- Drawing: each design's shapes on each PC shape, and every combination painted offscreen.
- Look: `scripts/compare_mockup.py` draws app and mockup from the same readings into `build/compare`, with the difference
  (needs Chrome). Wide is compared with `mockups/groups.html`.
- Pictures: `scripts/render.py` (`task pictures`) draws those of the README and the docs from made-up data, on a plain
  background, without showing a window: [groups](images/groups.png), [Sliver](images/strip-sliver.png),
  [Dials](images/strip-dials.png), [Panels](images/strip-panels.png), [Wide](images/strip-wide.png), [light](images/strip-light.png),
  [Claude](images/claude.png); the pop-ups of [CPU](images/popup-cpu.png), [network](images/popup-network.png),
  [calendar](images/popup-calendar.png) and [Claude](images/popup-claude.png); the settings [Groups](images/settings-groups.png)
  ([light](images/settings-light.png)), [Performance](images/settings-performance.png), [Calendar](images/settings-calendar.png),
  [Claude](images/settings-claude.png) and [General](images/settings-general.png). A test keeps the folder and
  the links in step with the script.
- By hand on real hardware: blur, reserved space, mixed-scaling displays, unplugging a display, sleep. The checklist
  is [manual-tests.md](manual-tests.md).
- Performance: `task perf` starts a sys-stat-widgets with scratch settings, measures it for a minute (`-- --seconds 300` for longer)
  and reports processor time, memory and handles against the spec. `-- --dwm 4` compares dwm.exe with and without the strip.
  After the pop-ups, Google and the frosted settings window were added: 0.016% closed with 81 MB, 0.020 to 0.026% and 84 to
  89 MB with a pop-up open (30 s each). Before that: measured on a 32-thread PC: 0.013% of the PC (0.40% of one core) over five minutes, 79 MB working set of which 37 MB is
  private, no growth. The font settings in `theme.py` matter: letting Qt look for missing fonts opens every font on the PC,
  about 50 MB.
