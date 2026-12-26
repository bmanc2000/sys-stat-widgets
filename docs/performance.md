# sys-stat-widgets: CPU, memory and the Rust question

Measured 2026-12-24 on the first PC: Core i9-13900K (32 threads), RTX 4070 Ti, 64 GB, one 3840 x 1600 display at 100%.
sys-stat-widgets was the installed copy (`uv tool install`), one update a second, blur on, left edge, 120 seconds per design. The old
gadgets (`sidebar.exe`: clock, calendar, CPU, drives and network) were measured once for 60 seconds, just before.

## Results

| | Sliver | Dials | Panels | Old gadgets |
|---|---|---|---|---|
| CPU, whole PC | 0.013% | 0.012% | 0.023% | 0.251% |
| CPU, one core | 0.40% | 0.38% | 0.74% | 8.02% |
| Memory in use (working set) | 79 MB | 78 MB | 81 MB | 58 MB |
| Of which not shared with other programs | 37 MB | 36 MB | 38 MB | 39 MB |
| Private memory reserved | 40 MB | 39 MB | 42 MB | 111 MB |

- Add about 1.3 MB of unshared memory for the two small starter processes that Python and uv keep open.
- Limits in the spec: 0.5% of the PC and 150 MB.
- Blur is drawn by Windows itself (`dwm.exe`). An earlier comparison put the strip's share at about 0.8% of one core,
  varying by 0.46. The same share for the old gadgets was not measured.
- After milestone 6 (corners, graphs, calendars, frosted settings) the installed copy was measured again, Sliver closed, 60
  seconds: 0.015% of the PC, 0.47% of one core, 81 MB in use. The other designs were not measured again as installed: the
  display went to rest during the run and sys-stat-widgets paused. Costs with a pop-up open are in architecture.md.
- sys-stat-widgets 1.0.0 as a whole, from the source folder: Performance, Time and Claude, all in Wide, with five processes, a pinned one
  and 100,000 made-up messages of Claude Code, 60 seconds: 0.043% of the PC, 1.38% of one core, 93 MB in use. That was in a remote
  session. `task perf -- --groups --design wide --claude --pin explorer` measures it again.
- 1.0.2-dev0 with colors, layers and more figures, the same groups, 60 seconds on 2026-12-25: 0.151% of the PC, 4.84% of one core,
  110 MB in use. The last commit before these changes gave 0.101%, 3.23% and 110 MB right after, so part of the
  difference from the line above is the PC that day. One group alone, 40 seconds: Sliver 0.033% and 85 MB, Panels 0.026% and
  86 MB, Wide 0.045% and 90 MB.
- 1.0.2 with Claude by model, the same groups, 60 seconds on 2026-12-25: 0.163%, 5.21% of one core, 111 MB in use.
- Installed size: 215 MB, nearly all Python packages for Qt.

## What Rust would change

Nothing below is measured except where it says so. A prototype would be needed to be sure.

- **CPU: little.** Asking Windows for the readings takes 1.6 to 2.7 ms of processor time a second (measured), so 0.16 to
  0.27% of a core out of Sliver's 0.40%. A Rust version makes the same calls.
- **Memory: probably a clear drop,** because Python and Qt would go. A guess is 10 to 25 MB in use instead of about 80.
- **Installing: the biggest gain.** One small program file with no uv, Python or Qt, which suits several PCs.
- **Design: no change by itself,** but every shape, text and hover effect would be drawn again with Direct2D and compared
  with the mockup again. The settings window would need a toolkit or be built by hand.
- **Work: a rewrite.** The geometry, tests, reference images and the list of Windows pitfalls in architecture.md carry
  over. The Python code does not.

## Recommendation

Stay with Python and use it for a while. It is well inside its limits and about a tenth to a twentieth of the old
gadgets' processor use. Choose Rust if installing on many PCs, or about 60 MB of memory, matters enough for a rewrite.
