# winfo: architecture

Status: approved 2026-12-24. See [spec.md](spec.md) for what and why.

## Stack

- Python 3.14, uv, Taskfile, hatchling, ruff, pytest and pytest-qt, laid out like `claude-usage`.
- PySide6-Essentials (Qt Widgets), with all gadgets drawn by `QPainter`. No web engine.
- Windows APIs through `ctypes`. No other runtime dependency.
- **No database.** The last 60 seconds of readings live in memory; settings are a TOML file.
- Installed with `uv tool install`, so each PC needs only uv.

Reused from `claude-usage` by copying and adapting: `winblur.py`, `autostart.py`, `startup_error.py`, logging, the
config loader, the single-instance check and the Qt-free launcher.

## Layout

```
winfo/
  model.py          Reading, History, Topology: frozen dataclasses
  config.py         settings: load, validate, save
  paths.py  log.py  autostart.py  startup_error.py
  sensors/
    pdh.py          ctypes wrapper for Windows performance counters
    topology.py     cores and their types, drives, adapters, memory
    source.py       everything the sampler asks Windows for, behind one interface tests can replace
    sampler.py      one sample per tick -> Reading
  placement.py      pure geometry: edges, snapping, scaling, fallback display
  win32/
    blur.py         glass and window shape
    appbar.py       reserve and release screen space
    zorder.py       on top, behind, full-screen detection
    session.py      lock, sleep and display-off events
  ui/
    strip.py        the window: layout, drag, layer
    toolbar.py  flyout.py  settings.py  tray.py  theme.py
    designs/
      base.py       Design interface and shared drawing helpers
      sliver.py  dials.py  panels.py
  service.py        timer; connects sampler to UI
  cli_tools/        launcher and main
```

Everything outside `ui/`, `service.py` and `cli_tools/` is Qt-free, so it can be tested without a window.

## Data flow

`QTimer` (1 s) -> `Sampler.sample()` -> `Reading` -> `History` -> the strip repaints only gadgets whose drawn values changed.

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
| Core types | `GetLogicalProcessorInformationEx`, efficiency class per core |

Checked on the current PC without admin rights: every row above, including the core types (8 performance cores with two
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
- **Clock corrections:** processor counters are stamped with the time of day. If that differs by more than 20% from the time
  that really passed, CPU load is unknown for that sample.
- **Drives:** fixed and removable drives with readable space. Network and optical drives are left out.

## Designs

A design turns readings into drawing and knows nothing about docking:

```python
class Design(Protocol):
    thickness: int
    def size(self, gadget: GadgetId, vertical: bool, topology: Topology) -> QSize: ...
    def paint(self, p: QPainter, gadget: GadgetId, rect: QRect, view: View) -> None: ...
    def panes(self, layout: Layout) -> list[Pane]: ...   # glass shapes behind the gadgets
```

Adding a design or gadget means adding one drawing function per design, with no change to the strip.

## Window and glass

The strip is one frameless Qt tool window. The toolbar and flyout are separate windows, so they never change its size.
`claude-usage`'s blur fills a window's whole rectangle. Panels has gaps between panes and Dials has round panes, so the
window must be cut to shape.

**Provisional choice (plan step 2, not finished): one window cut to shape.** `winfo/win32/blur.py` turns on
`ACCENT_ENABLE_BLURBEHIND` and cuts the window with `SetWindowRgn`. A region cannot be smooth, so it keeps every pixel a
pane touches and leaves the smooth edge to antialiased painting. With blur off there is no region: painting alone gives
smooth panes and clear gaps.

| Question | Answer | Evidence |
|---|---|---|
| Does Windows accept blur and a region together? | Yes | Both calls succeed on real Qt windows |
| Do clicks in the gaps reach what is behind? | Yes, with one window, with a window per pane and without blur | `WindowFromPoint` in the gaps, at 100% and 150% |
| Does the blur stop at the region, leaving gaps clear? | **Not seen yet** | |
| Do Dials' circles look jagged? | **Not seen yet.** Simulated, steps show faintly and only where the background contrasts strongly | A drawing that assumes blur stops at the region |

The desktop session was disconnected when this was tested, and Windows draws nothing then, so there are no photographs.
To finish the step, on a connected and unlocked desktop run `uv run python scripts/glass_check.py docs/images` and look at
the result. It shows this method beside one window per pane and no blur. If the choice fails, the options are, in order:
one small window per pane; tinted glass without blur for Dials only. `set_glass` takes shapes, so callers stay the same.

`DwmEnableBlurBehindWindow` accepts a region too, but its effect was not seen either. It is not used.

## Docking and displays

- `placement.py` takes display rectangles, scaling, edge and strip length, and returns a rectangle. No Windows calls, so
  every multi-display arrangement can be tested, including negative coordinates and mixed scaling.
- Displays are identified by manufacturer, model and serial number, falling back to device name.
- *Reserve space* registers the strip as an app bar (`SHAppBarMessage`), which also places it correctly beside the
  taskbar. It is released on quit, on layer change and on undocking. A crash destroys the window, and startup checks that no space is
  still reserved.
- Display changes, scaling changes and Explorer restarts all trigger placement again.

## Settings

`%LOCALAPPDATA%\winfo\config.toml`, separate on each PC. Tests redirect it with `WINFO_HOME`. Invalid values fall back
to defaults and are logged. Writes go to a temporary file first, then replace the original. A locked file is retried for
half a second.

Nothing the user wrote is lost on a save. The file is read again first: settings edited by hand since then are kept,
unless the app changes the same one. If anything in the file was not used (locked at startup, a typo, an unknown or rejected
setting, the same setting changed twice), it is first copied to `config.kept-<time>.toml`. A file that can't be read is
never replaced.

## Testing

- Unit: placement, config, calendar maths, sampler with recorded counter data from different PC shapes (4 threads, hybrid,
  128 threads, no GPU, two GPUs).
- Drawing: each design rendered offscreen for each PC shape and compared with reference images.
- By hand on real hardware: blur, reserved space, mixed-scaling displays, unplugging a display, sleep. A checklist will
  live in `docs/manual-tests.md`.
- Performance: `task perf` runs the app for five minutes and reports CPU and memory against the spec.
