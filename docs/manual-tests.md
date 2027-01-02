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
- [ ] Settings, the map: the arrow keys move the chosen group along its edge, to another edge and to another display. Ctrl with an arrow
      undocks it, and then the arrows move it in steps. In a stack of groups every press moves it: past one neighbor, or round the corner.
- [ ] Dropped elsewhere it floats, and is there again after a restart.
- [ ] Floating, the toolbar's turn button makes the group flat and upright again, on the same display, and stays under the pointer.
      Docked and pulled off again, the group floats as it did last. Where it turns, the outline shows how it lands.
- [ ] Dragging with the toolbar's grip does the same.
- [ ] Between displays with different scaling, the strip stays under the pointer and has the right size when dropped.
- [ ] Unplugging its display moves it to the main one; plugging it in again brings it back.

## Groups

- [ ] Without a settings file, Performance and Time (and Claude, where it is used) appear below each other, or on both sides.
- [ ] Dragged beside, onto and between others, a group lands where the outline is. Another design or one more gadget
      pushes the neighbors; undone, they go back. The same with an upright and a flat group in one corner.
- [ ] *Reserve space* for two groups at one edge: a maximized window stops beside the thicker one, and stays there while either is
      hidden, moved away or deleted. After ending sys-stat-widgets in Task Manager and starting it again no empty band is left.
- [ ] The design button, clicked quickly many times at each edge and corner: the button stays under the pointer, only that group
      changes, and a maximized window moves once, after the last click. Right-click and Shift+click go back.
- [ ] Full screen on one display hides only the groups there. The tray's *Groups* menu hides and shows each.

## Hover

- [ ] The toolbar appears beside the strip, and nothing in the strip moves.
- [ ] Every gadget's flyout can be reached with the pointer, and never covers the toolbar.
- [ ] CPU, GPU and network show moving graphs. 5 min stays chosen after a restart. After sleep or Win+L there is a gap.
- [ ] Typing in another app goes on without interruption while hovering, and while clicking a group that is on top.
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
      those colors, also when switched to another contrast theme while it is open, and goes back afterwards.

## Colors and figures

- [ ] *By load* on the Performance page changes every group at once; *Plain* brings the old look back. Presets, own colors, the five
      switches and the network choice do what they say, in every design, dark, light and with a contrast theme.
- [ ] The dialog for a color opens in front of the settings window and of groups on top, on the same display, and can be used with
      the keyboard alone. The groups follow while a color is tried. Cancel, Esc and closing the settings window bring the old one back.
      Quitting from the tray with the dialog open does too: after a new start the old color is there.
- [ ] In the light theme every preset can be told from the glass, also at a low load, and its hue is still the chosen one.
- [ ] In Wide, temperature, clocks, fan and memory of the graphics card agree with the Task Manager, also during a game. Try cards of
      AMD and Intel: so far only one of NVIDIA was there.
- [ ] A PC with two graphics cards: groups keep their size when the other card becomes the busiest.
- [ ] A laptop with two graphics cards: while nothing uses the faster one, it still turns off (NVIDIA's notification icon, or
      battery use) with the GPU gadget in Wide or Panels, and its figures are dashes or missing.
- [ ] Type and speed of the memory agree with the Task Manager's *Memory* page, also on a laptop with LPDDR.

## Clock

- [ ] In Wide the clock fills its tile, flat and upright, with none, one, two and three time zones, dark and light.
- [ ] Settings, *Calendar*: typing a city lists it, with the keyboard alone too; the list looks like the window. A chosen one shows at once in Wide and in the
      clock's pop-up of every design. Its name can be changed, and it can be removed.
- [ ] The times agree with Windows' *Clock* app, also around midnight, where the day of the week is added. They have AM and PM, whatever Windows uses.

## Calendar

- [ ] Arrows, wheel and touchpad change the month; clicking its name returns to today.
- [ ] Pointing at the calendar shows three months in every design, on every edge, without covering the strip.
- [ ] In Dials and Panels the month in the strip works too and turns with the pop-up; its arrows show only while the pointer is
      on it.
- [ ] *Open dates in*, each choice: a double-clicked day (without calendars connected, a clicked one) opens there, at that day.
      Outlook, closed before, starts and comes to the front.
- [ ] Pointing at a day lists its events. Checked against Outlook: a recurring one, one that lasts all day, one past midnight, a
      private one (shows "Private"), a canceled one (is not there).
- [ ] A click on a day near the top keeps it, with an outline: its events stay while the pointer crosses other days, and can be
      clicked. A second click lets go. Today can be told apart when kept, dark and light.
- [ ] A double-click on a day opens it once and keeps it; *Open* beside the date opens the day that is listed. Without calendars
      connected one click opens the day.
- [ ] With a link to a published calendar (HTML, then ICS): the card shows its name, and the days match Outlook: a recurring event, one
      date of it moved and one deleted, one that lasts all day, one from another time zone, a private one.
- [ ] After *Unpublish* in Outlook the pop-up says "Link no longer works" within 15 minutes, and settings say why.
- [ ] With Outlook closed the pop-up says so, and sys-stat-widgets does not start it. With a question open in Outlook, sys-stat-widgets goes on working.
- [ ] Left on overnight, and after sleep, today is marked correctly.
- [ ] A day with more events than are listed: *Show all* makes the pop-up taller, on the display on every edge, and it stays open
      under the pointer. A double-click on it opens nothing. The next opening is of the usual size.

Links to a day in Outlook on the web are not documented by Microsoft, so they can stop working. They then open the calendar at
today. The new Outlook has no way to be shown a day at all; sys-stat-widgets opens the web instead.

## Claude

Where Claude Code is used. Compare with claude-usage if that is installed.

- [ ] The limits match `/usage` in Claude Code, and today's tokens and cost those of claude-usage.
- [ ] *Connect* on the Claude page: Claude Code shows sys-stat-widgets' line, and the pop-up of a limit says "status line". *Disconnect* takes it
      out, and nothing else in `settings.json` has changed.
- [ ] With the status line disconnected, limits come from Anthropic; with *Ask Anthropic when that is old* off, they get dim.
- [ ] *Check now* on the Claude page says "Last checked:" with the date and time, and what is wrong if it failed. With every Claude gadget hidden it is disabled and
      says why.
- [ ] With a sign-in that has really expired and *Renew Claude Code's sign-in when it expires* off, the pop-up of a limit says so. Turned
      on, the limits are new after some seconds, no window appears, and no session is added to Claude Code's history.
- [ ] The same without a network: the page says "Offline or unreachable", and the limits are back some minutes after the network is.
- [ ] The same after `/logout` in Claude Code: nothing is started, and the page says that there is no login.
- [ ] *By load* on the Claude page colors the limits in every design, with a pair of its own; *Plain* has amber and red. The groups follow while a
      color is tried, and Cancel brings the old one back.
- [ ] *By model* in Wide colors the bars of every group by model, with a legend, and the pop-ups show the same colors. The colors stay
      when the days or cost and tokens change, and can be told apart on your own wallpaper, dark and light.
- [ ] The pop-up of a limit lists the models used on this PC since its window began. Right after a reset the list is short or gone.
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
- [ ] After a restart of sys-stat-widgets it is still connected. After 8 days too.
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

- [ ] *Normal window*, docked and floating: another window covers it and stays in front of it. A click on a part that can be seen brings the
      whole group with its glass forward, without flicker, and works as usual; a click on the window from before brings that forward
      again. Nothing sends it to the back. Alt+F4 does not close it.
- [ ] *Normal window*, half covered by another window: after a full-screen video, after unlocking, after sleep and after the display was off it
      is still behind that window. Show in the tray brings it forward.
- [ ] Dragging a covered group, also by its toolbar's grip, brings it forward at once.
- [ ] Right-click on a group, in each layer: it comes to the front and the menu opens in front of it, also of a group on top, and at a display's
      corner. Layer, design, settings and hide work. The menu closes with Esc and on a click on the group, another group, the desktop,
      the taskbar and another program's window. The gadgets go on while it is open.
- [ ] The layer can be changed from the menu, the toolbar, in settings and with *On top of windows* in the tray menu. Unchecked there, all
      groups are normal windows.
- [ ] After an update from a version with *Behind windows*, a group that was behind is a normal window.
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
- [ ] With an older release installed that has *Check for updates*: it finds the new version, *Update to ...* opens a window with the
      progress, sys-stat-widgets closes and the new one starts with the same settings, and the window closes by itself.
- [ ] The same without a network: *Check for updates* says that GitHub can't be reached. Cut off after the check, *Update to ...* says so too.
      Cut off while the window works, the window stays with its messages until Enter. sys-stat-widgets still runs, and then says that the update did not finish.
- [ ] *Check for updates* on the newest version says that it is up to date.
- [ ] An update, and `-Uninstall`, while Claude Code works and shows sys-stat-widgets' status line, which is there again after the update.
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
