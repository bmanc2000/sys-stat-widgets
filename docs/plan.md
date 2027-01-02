# sys-stat-widgets: implementation plan

Status: approved 2026-12-24. Read [spec.md](spec.md) and [architecture.md](architecture.md) first.

**How it runs:** an orchestrator agent hands each milestone to an implementation agent, then to a separate review agent.
Findings are fixed or declined with a reason. A step is checked off only when its tests pass, and a milestone only after review.

## Design

- [x] Interactive mockup of Sliver, Dials and Panels
- [x] All three designs chosen as options
- [x] Counter probe: readings available without admin rights
- [x] Spec, architecture and plan approved

## Milestone 1: foundations

- [x] 1. Project skeleton: git, uv, Taskfile, ruff, pytest, CI with caching
- [x] 2. Test shaped glass: Sliver, Panels and Dials panes with real blur; record the choice in architecture.md
- [x] 3. Test that GPU counters pick up newly started apps; record the result
- [x] 4. Config, paths and logging
- [x] 5. Topology and sampler, with recorded data for other PC shapes
- [x] Review 1 (no blockers; 12 findings, fixed at the start of milestone 2)

## Milestone 2: a usable strip

- [x] 6. Placement geometry for all edges and displays
- [x] 7. Strip window with Sliver and all seven gadgets
- [x] 8. Drag, edge highlight, docking and floating
- [x] 9. Hover toolbar and flyouts
- [x] 10. Calendar navigation and Google Calendar links
- [x] 11. Tray icon, single instance and quit
- [x] Review 2 (no blockers; 13 findings, all fixed)

## Milestone 3: all designs and layers

- [x] 12. Panels
- [x] 13. Dials
- [x] 14. Top and bottom layouts for all three designs
- [x] 15. On top, behind windows and reserve space
- [x] 16. Settings window
- [x] Review 3 (no blockers; 11 findings, all fixed)

## Milestone 4: every PC

- [x] 17. Display unplugged and returned, mixed scaling, short displays
- [x] 18. Full screen, lock, sleep and Explorer restart
- [x] 19. Performance check against the spec
- [x] 20. Start at login, install script, README
- [ ] 21. Manual test checklist run on a second PC
- [x] Review 4 (3 findings to fix and 6 smaller, all fixed; targeted recheck clear)

## Milestone 5: measure, then decide on Rust

- [x] 22. Install on this PC with `uv tool install`
- [x] 23. Compare each design on screen with the mockup and fix differences
- [x] 24. Measure CPU and memory of the installed app for each design, next to the current gadgets
- [x] 25. Write up the results and what a Rust version would change ([performance.md](performance.md))
- [ ] 26. User tries it with the mouse, and decides on Rust

## Milestone 6: corners and richer pop-ups

Look: the updated mockup. Work happens in a worktree on `feature/corners-and-popups`.

- [x] 27. Mockup: corner docking, three-month calendar, graphs for CPU, GPU and network
- [x] 28. Docking to the start, middle or end of any edge; the way into a corner decides the direction
- [x] 29. Five minutes of history in memory; graphs per core, GPU and network, for 1 or 5 minutes
- [x] 30. Three-month calendar pop-up in every design
- [x] 31. Open dates in Google Calendar or Outlook, chosen from the PC's mail app or in settings
- [x] 32. Events of the day from Outlook on this PC, read only, without sign-in. Look: layout A of
  [google-events.html](../mockups/google-events.html), a column for each connected calendar, chosen by the user
- [x] 36. A docked strip slides along its edge to any position; start, middle and end only attract it when close
- [x] 34. Settings window of frosted glass, always, whatever the strip's transparency and blur are
- [x] 33. Events from Google Calendar, clearly marked as such: read-only sign-in in the browser, with a client the user makes
  in their own Google account (approved by the user; signing in for real is theirs to do)
- [x] Review 6 (two reviews of 10abf77..436e24f; 6 findings and 5 smaller, all real and all fixed, each with a test)
  - Months still being read said "Too many events"; the narrow pop-up cut off its last row when offline
  - An answer from before a calendar was turned off could still be shown; reads are now numbered. Disconnecting and another
    account were safe already, and now have a test
  - One failed save deleted a sign-in that still held; now it is saved again later
  - One calendar that Google refuses hid all events; now only that one is skipped
  - Changing between two contrast themes kept the old colours. Not tried live, as that changes the user's Windows settings
  - A strip that fills its edge lost its place when dragged; "&" in a calendar's name made a shortcut; opening the pop-up could
    wait 30 minutes after a failure; "updated" now uses the strip's clock; the setup steps are in the package
- [ ] 35. Events with the new Outlook: waits for the user (a Microsoft sign-in can need a company's approval)

## Milestone 7: sys-stat-widgets 1.0.0

Asked for by the user on 2026-12-24. Look: [groups.html](../mockups/groups.html) (groups, Wide, settings). Work happens on
`build/1.0`, with a worktree and branch for each part. The reference for Claude is the user's own repository
bmanc2000/claude-usage (MIT), cloned to the git-ignored `build/ref/claude-usage`.

- [x] 37. Mockup: groups, the Wide design, settings with tabs
- [x] 38. **Groups** (branch `v1/groups`): several strips, each with a name, gadgets, design, place, layer and glass of its own;
  dragged and docked like one strip; groups at the same edge never overlap. A toolbar button cycles through the designs of
  that group alone
  - Differs: groups dropped onto each other find the nearest free place; the first start spreads them to both sides if one is too short
- [x] 39. **Settings window** (`v1/groups`): wide, with tabs Groups, Performance, Calendar, Claude, General; glass tint 66%
  - Differs: the tint is 72%, for enough contrast; theme, second hand and minutes of the graphs apply to all groups
- [x] 40. **Claude** (`v1/claude`): everything claude-usage does, as gadgets in all four designs
  - Differs: the backup source's sign-in is never renewed; Sliver's chart always has 14 days. Not tried with the real endpoint
- [x] 41. **Wide** (`v1/wide`): 300 px design for the other gadgets with more figures; top processes, pinned processes
  - Differs: lying flat, lists are beside the rest; the CPU and memory pop-ups of the other designs list processes too
- [x] 42. **Outlook calendar link** (`v1/link`): events from a published calendar, with the HTTPS (HTML) or the ICS link
  - Differs: while a link is set, classic Outlook is not read. Not tried with a real published calendar
- [x] 43. **Release** (`v1/release`): bump-my-version and `manage_versions.py` as in claude-usage, release workflow, one-line
  installer, licence, release notes
  - Differs: the installer also keeps Claude Code from starting sys-stat-widgets' status line while uv works. No release was made yet
- [x] 44. Pictures in the docs on a plain background, as in claude-usage
  - Differs: also one of three groups in different designs, which opens the README, and one of every settings page
- [x] Review 7 (two reviews; all findings real and fixed, each with a test, except one that was declined)
  - Claude: groups of the first start were squeezed at one edge; an idle session brought old limits back; times kept the time zone
    of the start; half a character in a log stopped all reading; history vanished when claude-usage came later; a damaged database
    stayed broken; `settings.json` is written only if every other value stays exact, with a copy for each change
  - Calendar link: the full time limit after connecting, a hard end for the whole request, a budget for repeating events, and
    5000 events in 0.02 s instead of 0.6 s
  - Groups that were deleted kept 6 windows each
  - Installer: a failed update that leaves no sys-stat-widgets says so; uninstalling takes the status line out
  - Settings of 0.1.0 get the usual gadgets that they don't mention
  - Release: go-task is pinned, the write token goes only to the steps that need it; Python 3.14 everywhere (CI had taken 3.15)
  - Two tests that failed now and then showed real faults: Qt's file watcher kept `config.toml` open, so saving it could be
    refused, and a slow first reading of the processors gave no load
  - Declined: private host names behind a system proxy (low impact; a known limit in architecture.md)
  - The fixes were reviewed once more by a fresh reviewer: nothing serious; two small open points are in TODO.md
- [x] Release 1.0.0
- [x] Rename to sys-stat-widgets, with the settings and the installation of winfo taken over
- [x] Review 8, of the rename: nothing that blocks a release
  - Declined for 1.0.1: if winfo was removed by hand with `uv tool uninstall winfo`, the installer leaves its Startup shortcut and
    its line in Claude Code's settings. No data is lost, and *Connect* on the Claude page replaces the line
- [x] Release 1.0.1

## Milestone 8: layers, floating, colors and more figures

Asked for by the user on 2026-12-25. Look: [colors.html](../mockups/colors.html), approved. Work happens on
`feature/colors-and-layers`, one part after the other, as they share files. All text is in US English.

- [x] 45. Mockup: colors for five gadgets, new figures for GPU and memory, D and U on the network graphs
- [x] 46. **Behind windows:** pointing at a group that is behind does nothing. A click brings the whole group to the front and does
  nothing else; from then on pointing and clicking work as usual. When another window is activated, it goes behind again
  - Differs: a click makes the strip the active window, so typing focus leaves the other app; that is how going back is noticed.
    Not tried on a live desktop yet
- [x] 47. **Normal window:** a new layer, for floating groups only. A click brings the group forward, other windows can cover it, and
  it is not sent to the back when another window is activated. Docked, it counts as On top. On top itself does not change
- [x] 48. **Floating upright or flat:** a toolbar button and a setting, only while floating; each group remembers its choice
- [x] 49. **Colors:** off by default. One pair for the whole app (six presets, or two colors of the user's own; blue to red at
  first), mixed in OKLab, with a switch for each of CPU, memory, GPU, drives and network. Core meters have one color each, by load;
  graphs of totals have the gradient from bottom to top; small graphs have the color of the value now. In color mode the high
  color takes the place of the red above 90%, and cached memory is gray
- [x] 50. **Network colors:** one per direction (low is download, high is upload; the default) or by speed. D and U beside the
  halves of every network graph, in color or not
- [x] 51. **New figures** in Wide and Panels, as in the mockup, for GPU (temperature, clocks, power, fan, shared memory, engines) and
  memory (graph, type and speed, paging, waiting to be saved, kernel, largest programs). What Windows does not give is left out
- [x] 53. **Claude by model** (asked for by the user on 2026-12-25; built after the fixes of review 9): the pop-ups of Claude usage and
  Claude days list every model by its exact name, such as Opus 5.6, also if there is only one: tokens and estimated cost, each
  with its share, the most expensive first. The pop-up of a plan limit lists the same for the time since that limit's window
  began, and says that it only knows of Claude Code on this PC. Tokens without a known price have a dash as their cost
- [x] 54. **Daily bars by model** (asked for by the user on 2026-12-25; built with step 53): a switch in Wide's chart, and a setting on
  the Claude page for all designs, colors the parts of each bar by type of token (as now, the default) or by model. It works with
  both cost and tokens. Each model keeps its color whatever the days shown; beyond the four largest the rest is "Other". Wide has a
  legend; in the other designs the pop-up shows the colors beside the models' names. Tokens without a type or price stay visible
- [x] 52. Performance still within the spec; spec, architecture, README, pictures, manual tests and release notes up to date
- [x] Review 9 (two reviews of steps 45 to 51; 9 findings, all real and all fixed, each with a test)
  1. A group in Normal window came to the front whenever it was shown again, as after a full-screen app
  2. With two graphics cards the GPU gadget changed its size with the busiest card
  3. One failed sample of the counters took rows out of the memory gadget for a second
  4. The first start could judge whether the groups fit before a card that may sleep had been asked
  5. Dragging a Normal window group by its toolbar left it beneath other windows
  6. Quitting with the color dialog open kept the color that was only being tried
  7. A raised group behind windows stayed raised through lock, sleep and display off
  8. Two graphics cards of which neither shares memory: the discrete one was asked all the time, which may keep it awake
  9. Paging showed a dash forever where Windows does not count it
- [x] Review 10, of steps 53 and 54 (one independent review; 4 findings, none that loses data or crashes; all fixed, each with a test)
  1. The pop-up of a limit did not say that a price was taken from a similar model
  2. When another model entered the four largest, the colors of the others could move
  3. In a weekly limit's pop-up, older tokens without a type made a cost too low without a word
  4. A model id with a dot in its version, as from a gateway, was not recognized

The Google Calendar setup steps are no longer on hold: the user connected a real account on 2026-12-25 with Google's Personal mode,
and the steps were rewritten for it. What is still to be confirmed is in [TODO.md](../TODO.md).

- [x] Release 1.0.2
  - The first run of the release workflow stopped at a test, before anything was published: the installer could stop halfway if
    a program ended while it was looked at. Fixed with a test; an independent review found nothing serious

- [x] 55. **All events of a day** (asked for by the user on 2026-12-26): a *Show all* button in the calendar pop-up's "N more" row
  makes the pop-up taller, never beyond the display, until it closes
- [x] Independent review of step 55 (3 findings, all of the pop-up leaving the pointer and so closing; all fixed, each with a test)
  1. Beside a flat floating strip the taller pop-up could flip from above the strip to below it
  2. In months with fewer events, or when such months had been read, the expanded pop-up shrank
  3. Beside an upright strip the taller pop-up could reach the toolbar and move sideways, away from it
- [x] Release 1.0.3
- [x] 56. **Keep a day** (asked for by the user on 2026-12-26): a click on a day in the calendar pop-up keeps its events listed while the
  pointer moves on; a double-click or *Open* opens the day
- [x] 57. **Updates from the settings** (asked for by the user on 2026-12-26): *Check for updates* on the General page, and an update by
  the release's own installer, whose digest is compared first
- [x] Independent review of steps 56 and 57 (4 findings, all minor; fixed)
  1. After an update a relative data folder was looked for in another place
  2. Behind some proxies the message that GitHub can't be reached misled
  3. A module that only a download needs added a little to the startup
  4. Four behaviors had no test
- [x] Release 1.0.4
- [x] 58. **Renew the sign-in** (asked for by the user on 2026-12-27): when Claude Code's sign-in has expired, sys-stat-widgets runs Claude
  Code hidden with a tiny message, so that Claude Code renews it. Off by default; at most once an hour by itself
- [x] 59. **Check now** (asked for by the user on 2026-12-27): a button on the Claude page asks Anthropic and says what came of it
- [x] Independent review of steps 58 and 59 (9 findings; all fixed, each with a test)
  1. Ending Claude Code when sys-stat-widgets ends could lose its sign-in or cut off an update. Now only the time limit ends it, after 120 s
     awake
  2. Offline, a renewal was started all the same, blamed on the sign-in, and used up the hour
  3. With the backup turned off during a renewal the credentials file was still opened and Anthropic asked
  4. Proxies and certificates in Claude Code's own settings were left out
  5. The hour was forgotten at a restart
  6. `claude.cmd` did not run from a folder such as `R&D` or `p(1)`, and part of the path could be run instead
  7. The message of a failed renewal stayed when the setting had been turned off meanwhile
  8. *Check now* did nothing, and did not say so, without Claude Code's folder
  9. A clock that was set back held up renewals, and also questions to the backup source and reading the logs, which was older
- [x] Second review of steps 58 and 59, of the fixes (1 plausible finding; fixed, with a test)
  1. Where a company's settings give Claude Code another way to pay, a renewal that changed nothing was repeated, and billed, every hour
- [x] Test with a sign-in that has really expired (confirmed by the user on 2026-12-27, on a work PC)
- [x] Release 1.0.5
- [x] 60. **Claude page** (asked for by the user on 2026-12-27): *Check now* says when it was checked last, by date and time. The History
  section is gone; what is wrong with the history is still said
- [x] Independent review of step 60 (no findings)
- [x] Release 1.0.6

### Agreed between the parts

- **Group** is the user's word; in code and in the file it stays `StripConfig` and `[[strips]]`, with a new `name: str = ""`. A
  gadget is in one group at most. A 0.1.0 file loads unchanged as one group. `MAX_STRIPS` stays 8.
- **Shared:** one sampler, one calendar service, one Claude service and one tray icon for all groups. Each takes readings
  only while a group that needs them can be seen.
- **`Design.WIDE = "wide"`**, 300 px thick, in `ui/designs/wide.py` (class `Wide`). The part *Wide* makes that file; the part
  *Claude* draws its gadgets for all four designs in `ui/designs/claude.py`, which every design calls for them.
- **New gadgets** (`GadgetId`): `CLAUDE_LIMITS = "claude_limits"` (all plan limits), `CLAUDE_USAGE = "claude_usage"` (today; in Wide
  the table of today, 7 and 30 days), `CLAUDE_DAYS = "claude_days"` (chart). Gadgets a file does not mention are off, not added to
  the user's groups; only a file of 0.1.0 gets the usual ones. Claude gadgets are offered only when Claude Code's folder exists.
- **Settings of the whole app** (`Config`): Claude: `claude_measure` (cost, tokens), `claude_days` (7, 30, 90), `claude_warn`,
  `claude_critical`, `claude_backup_source`, `claude_renew_sign_in`. Processes: `top_processes` (0, 5, 10), `pinned_processes` (names, at most 5).
- **Claude data:** if `%LOCALAPPDATA%\claude-usage\usage.db` exists, and sys-stat-widgets has no `claude.db` yet, sys-stat-widgets uses it where it is, so history and the status line go
  on working beside claude-usage. Otherwise sys-stat-widgets keeps `claude.db` in its own folder. The schema stays version 3.
- **Secrets** (the calendar link, Google, Claude's token) never appear in config.toml, logs, errors or pictures. The link is kept
  like `google.dat`, encrypted for the Windows user, in `calendar-link.dat`.
- **Settings pages:** *Groups* makes the window and its pages. The other parts deliver their card or page as a widget of its
  own (`ui/claude_page.py`, `ui/performance_page.py`, `ui/link_card.py`) with `set_config` and signals, as `ui/google_card.py` does.
- Limits in the spec still hold: below 0.5% of the PC on average and 150 MB, now with three groups in Wide.

## Milestone 9: layers like windows, Claude's colors, a larger clock

Asked for by the user on 2027-01-01. Work happens on `feature/layers-claude-colors-clock`, one step after the other, as they share files.

- [x] 61. **Layers:** *On top*, *Normal*, *Reserve space*. Normal works docked and floating: a click brings the whole group to the front,
  besides what it does otherwise, and it stays there until another window covers it. *Behind* is gone; `behind` in a file is read as
  `normal`, without a complaint. The tray's *On top of windows*, unchecked, makes all groups Normal
- [x] 62. **Right-click on a group:** brings it to the front and opens a small menu: layer, design, settings, hide. In every layer
- [x] 63. **Groups page:** edge, place along it, position and display are gone, as the map does all that. The arrow keys move the chosen
  group in the map, so that it works without a mouse. *Upright* and *Flat* stay, shown only while the group floats
- [x] 64. **Colors of Claude's limits:** on the Claude page, *By load* (the default) or *Plain*. By load has the same six pairs or two
  colors of the user's own, as a pair separate from that of the other gadgets. Plain is amber and red from the percentages that are set
- [x] 65. **Clock in Wide:** the face fills the height of a flat strip, and is larger in an upright one. Up to three other time zones of
  the user's choice, each with a name that can be changed, and the day where it differs. Without any: weekday, date, week and time
  since the start. Needs `tzdata` at run time, as Windows has no data for Python's `zoneinfo`
- [x] 66. Spec, architecture, README, pictures, manual tests and release notes up to date
- [x] Independent review (5 findings; all fixed, each fix of the code with a test)
  1. In a stack of groups at one edge the arrow keys went by the settings and not by where a group is: it jumped past its neighbors or
     did not move for many presses. Redesigned: it starts from its real place and changes places with a neighbor in the way
  2. The spec and the manual tests promised times with 24 hours, which the app does not have
  3. Mumbai with another name showed as Kolkata later. The chosen city is kept in `clock_zones` now
  4. Tab reached time zones that were added later only after everything else on the page
  5. A name that was cut, or an unknown key, in `clock_zones` was lost without a kept copy of the file
- [x] Second review, of the fixes (1 minor finding; fixed, with a test)
  1. A `city` in `clock_zones` that was written by hand as an empty list or table broke the settings window
- [x] Release 1.0.7

## Decisions

- Up to 0.1.0 there was one strip per PC. From 1.0.0 each group is a strip.
- The mockup is the visual reference. Differences from it are defects unless recorded here.
- Panels counts 1024 GB as 1 TB, as Explorer does; the mockup divides by 1000.
