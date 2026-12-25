# winfo: implementation plan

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
- [ ] 35. Events with the new Outlook: waits for the user and their IT department (Microsoft sign-in needs approval)

## Decisions

- One strip per PC. Settings store strips as a list, so more can be added later.
- The mockup is the visual reference. Differences from it are defects unless recorded here.
- Panels counts 1024 GB as 1 TB, as Explorer does; the mockup divides by 1000.
