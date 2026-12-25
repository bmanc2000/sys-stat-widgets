# sys-stat-widgets: manual tests

What the automated tests can't see, because it needs a real desktop, mouse or second display. Start sys-stat-widgets with `task run`.
`uv run python scripts/glass_check.py` checks blur, clicks in gaps, stacking and focus by itself.

## Look

- [ ] Beside [the mockup](../mockups/index.html), the strip looks the same, dark and light, vertical and horizontal.
- [ ] Text and edges are crisp at 100, 125, 150 and 200% scaling.
- [ ] What is behind is blurred. With *Transparency effects* off in Windows, the tint gets stronger; turned on again, blur returns.

## Moving

- [ ] A small movement while clicking does not move the strip.
- [ ] Dragging is smooth and the blur stays with the strip.
- [ ] Near each of the four edges, on every display, an outline shows where the strip lands. Dropping puts it exactly there,
      beside the taskbar.
- [ ] Sliding along the right edge into a corner keeps the strip upright; along the top edge it stays flat. The same in all
      four corners, with *Reserve space*, and at 150% scaling.
- [ ] Dragging a docked strip slides it along its edge; it stays where it is dropped, also after a restart, another design and
      another resolution. Near the middle and the ends it goes exactly there. Pulled well away, it comes off.
- [ ] With *Reserve space*, sliding does not make a maximized window move or flicker.
- [ ] Settings, *Position*: the arrow keys move the strip along its edge.
- [ ] Dropped elsewhere it floats, and is there again after a restart.
- [ ] Dragging with the toolbar's grip does the same.
- [ ] Between displays with different scaling, the strip stays under the pointer and has the right size when dropped.
- [ ] Unplugging its display moves it to the main one; plugging it in again brings it back.

## Groups

- [ ] Without a settings file, Performance and Time (and Claude, where it is used) appear below each other, or on both sides.
- [ ] Dragged beside, onto and between others, a group lands where the outline is. Another design or one more gadget
      pushes the neighbours; undone, they go back. The same with an upright and a flat group in one corner.
- [ ] *Reserve space* for two groups at one edge: a maximized window stops beside the thicker one, and stays there while either is
      hidden, moved away or deleted. After ending sys-stat-widgets in Task Manager and starting it again no empty band is left.
- [ ] The design button, clicked quickly many times at each edge and corner: the button stays under the pointer, only that group
      changes, and a maximized window moves once, after the last click. Right-click and Shift+click go back.
- [ ] Full screen on one display hides only the groups there. The tray's *Groups* menu hides and shows each.

## Hover

- [ ] The toolbar appears beside the strip, and nothing in the strip moves.
- [ ] Every gadget's flyout can be reached with the pointer, and never covers the toolbar.
- [ ] CPU, GPU and network show moving graphs. 5 min stays chosen after a restart. After sleep or Win+L there is a gap.
- [ ] Typing in another app goes on without interruption while hovering and clicking.
- [ ] Pressing Win+L while dragging puts the strip back where it was.

## Settings

- [ ] Every setting applies at once, and is still there after a restart. Dragging the transparency slider is smooth.
- [ ] Dragging a gadget in the list changes the order in the strip. Dragging a group in the map moves it on the desktop.
- [ ] The window can be resized at every edge and corner, also on a display with other scaling.
- [ ] An edit in `config.toml` shows in the open window on saving.
- [ ] The window looks right with Windows in dark and in light mode, and at 150% scaling. The lists that drop down match it.
- [ ] It is in the taskbar and in Alt+Tab. Its glass follows when it is dragged, also to a display with other scaling, and is gone
      when it is minimized, closed or left behind on another virtual desktop.
- [ ] Tab goes through every control and a ring shows where; Esc and Alt+F4 close it.
- [ ] With transparency effects off it is nearly solid. With a contrast theme (Left Alt+Left Shift+Print Screen) it takes over
      those colours, also when switched to another contrast theme while it is open, and goes back afterwards.

## Calendar

- [ ] Arrows, wheel and touchpad change the month; clicking its name returns to today.
- [ ] Pointing at the calendar shows three months in every design, on every edge, without covering the strip.
- [ ] In Dials and Panels the month in the strip works too and turns with the pop-up; its arrows show only while the pointer is
      on it.
- [ ] *Open dates in*, each choice: a clicked day opens there, at that day. Outlook, closed before, starts and comes to the front.
- [ ] Pointing at a day lists its events. Checked against Outlook: a recurring one, one that lasts all day, one past midnight, a
      private one (shows "Private"), a canceled one (is not there).
- [ ] With a link to a published calendar (HTML, then ICS): the card shows its name, and the days match Outlook: a recurring event, one
      date of it moved and one deleted, one that lasts all day, one from another time zone, a private one.
- [ ] After *Unpublish* in Outlook the pop-up says "Link no longer works" within 15 minutes, and settings say why.
- [ ] With Outlook closed the pop-up says so, and sys-stat-widgets does not start it. With a question open in Outlook, sys-stat-widgets goes on working.
- [ ] Left on overnight, and after sleep, today is marked correctly.

Links to a day in Outlook on the web are not documented by Microsoft, so they can stop working. They then open the calendar at
today. The new Outlook has no way to be shown a day at all; sys-stat-widgets opens the web instead.

## Claude

Where Claude Code is used. Compare with claude-usage if that is installed.

- [ ] The limits match `/usage` in Claude Code, and today's tokens and cost those of claude-usage.
- [ ] *Connect* on the Claude page: Claude Code shows sys-stat-widgets' line, and the pop-up of a limit says "status line". *Disconnect* takes it
      out, and nothing else in `settings.json` has changed.
- [ ] With the status line disconnected, limits come from Anthropic; with *Ask Anthropic when that is old* off, they get dim.
- [ ] The switches in Wide change chart and settings, the toolbar's *read now* renews the numbers, and pointing at a day shows it.

## Processes

- [ ] In Wide and in the CPU pop-up the list matches Task Manager roughly. A click pins and unpins, in every group and in settings.

## Google Calendar

Needs a real account, so only the user can do this. Follow
[google-calendar-setup.md](../sys_stat_widgets/google-calendar-setup.md), and correct it where Google's pages differ.

- [ ] *Setup steps* opens the steps in the browser.
- [ ] A calendar that a colleague shares for free/busy only does not make the other events disappear.
- [ ] *Connect* opens the browser; after signing in the calendars are listed, and the browser page says it can be closed.
- [ ] *Cancel* while signing in, and refusing on Google's page, both leave sys-stat-widgets not connected and say so.
- [ ] The days and times match Google Calendar: a recurring event, one that lasts all day, one over several days, one made in
      another time zone, a private one. A calendar that is turned off disappears from the pop-up.
- [ ] Without a network the pop-up keeps the events and says "Offline, updated ... ago". Back online it recovers by itself.
- [ ] After a restart of sys-stat-widgets it is still connected. After 8 days too, if the app is published.
- [ ] *Disconnect* removes the events, and sys-stat-widgets is gone from myaccount.google.com/connections.

## On a PC managed by a company

With Office 365, before relying on it:

- [ ] Settings, *Calendar* says which Outlook applies. With classic Outlook: "Outlook events are read from classic Outlook". With only the
      new one: "Outlook events need classic Outlook on this PC".
- [ ] With only the new Outlook: *Automatic* opens a day at outlook.office.com, signed in to the work account, and the pop-up
      shows three months and no events. If it opens Google Calendar instead, choose *Outlook on the web*, and note the `ProgId` in
      `HKCU\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\mailto\UserChoice`.
- [ ] With classic Outlook open: events show within a few seconds, also with a full calendar, and Outlook asks nothing.
- [ ] If Outlook does ask whether a program may have access, answer No: the pop-up says that Outlook does not let sys-stat-widgets read
      events, and Outlook does not ask again until sys-stat-widgets restarts.
- [ ] Only the default calendar of the profile is read, not those of further accounts or colleagues.
- [ ] Outlook started as administrator: "Outlook can't be reached now".

## Layer and tray

- [ ] *Behind windows*: other windows cover the strip and it does not come forward on hover. The tray menu brings it back.
- [ ] *Reserve space*: a maximized window stops beside the strip, on every edge and display and at 150% scaling. The space is
      free again after a layer change, hiding, undocking and Quit.
- [ ] With space reserved, moving the taskbar or making it hide itself keeps the strip beside it.
- [ ] A tray click hides and shows the strip; Settings opens the settings window; Quit ends sys-stat-widgets.
- [ ] The strip is not in the taskbar or in Alt+Tab.
- [ ] Starting sys-stat-widgets a second time shows a hidden strip and starts no second one.

## After interruptions

- [ ] Blur is there again after unlocking, after sleep, and after connecting or leaving a remote session.
- [ ] After a change of resolution or scaling the strip is docked and sized correctly.
- [ ] While locked, asleep or with the display off, sys-stat-widgets uses no processor time (Task Manager, or `sys-stat-widgets.log` stays quiet).
      Back again, the numbers are current within two seconds. Tested so far with messages sent to the strip only.
- [ ] A full-screen video, game and slide show each hide the strip on their display within a second, and it returns after.
      On another display it stays. Alt+Tab, Start and the volume display do not hide it. A maximized window with a taskbar
      that hides itself does not either.
- [ ] After restarting Explorer (Task Manager, Windows Explorer, Restart) the tray icon is back, and with *Reserve space*
      maximized windows still stop beside the strip.

## Installing

- [ ] `install.ps1` on a PC without uv and Python installs and starts sys-stat-widgets; the Start menu entry has its icon.
- [ ] Run again while sys-stat-widgets runs, it updates it and starts it again, with the same settings.
- [ ] The same, and `-Uninstall`, while Claude Code works and shows sys-stat-widgets' status line, which is there again after the update.
- [ ] On a PC with winfo 1.0 running, starting at login, connected to a calendar and serving Claude Code's status line: the install
      line replaces it, and all of that goes on. winfo is gone from the Start menu and from `uv tool list`.
- [ ] *Start at login* in the tray menu works after signing out and in; turned off, sys-stat-widgets no longer starts.
- [ ] `-Uninstall` removes sys-stat-widgets and both shortcuts, and keeps the settings.
- [ ] Once a release is out and the repository is public: the `irm ... | iex` line of the README installs it, and the
      script block form takes `-StartAtLogin`.

## Several displays

- [ ] Two displays of the same model: the strip is on the same one after a restart, and after unplugging the other one.
- [ ] Docked to a display with other scaling than the main one: right size, right edge, and right width of reserved space.
- [ ] Unplugging the strip's display during a drag leaves it on a connected one.
