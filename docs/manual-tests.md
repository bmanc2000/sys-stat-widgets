# winfo: manual tests

What the automated tests can't see, because it needs a real desktop, mouse or second display. Start winfo with `task run`.
`uv run python scripts/glass_check.py` checks blur, clicks in gaps, stacking and focus by itself.

## Look

- [ ] Beside [the mockup](../mockups/index.html), the strip looks the same, dark and light, vertical and horizontal.
- [ ] Text and edges are crisp at 100, 125, 150 and 200% scaling.
- [ ] What is behind is blurred. With *Transparency effects* off in Windows, the tint gets stronger; turned on again, blur returns.

## Moving

- [ ] A small movement while clicking does not move the strip.
- [ ] Dragging is smooth and the blur stays with the strip.
- [ ] Each of the four edges lights up near it, on every display. Dropping docks there, centred, beside the taskbar.
- [ ] Dropped elsewhere it floats, and is there again after a restart.
- [ ] Dragging with the toolbar's grip does the same.
- [ ] Between displays with different scaling, the strip stays under the pointer and has the right size when dropped.
- [ ] Unplugging its display moves it to the main one; plugging it in again brings it back.

## Hover

- [ ] The toolbar appears beside the strip, and nothing in the strip moves.
- [ ] Every gadget's flyout can be reached with the pointer, and never covers the toolbar.
- [ ] Typing in another app goes on without interruption while hovering and clicking.
- [ ] In a full-screen app nothing takes the focus. (Hiding the strip there comes in milestone 4.)

## Settings

- [ ] Every setting applies at once, and is still there after a restart. Dragging the transparency slider is smooth.
- [ ] Dragging a gadget in the list changes the order in the strip.
- [ ] An edit in `config.toml` shows in the open window on saving.
- [ ] The window looks right with Windows in dark mode, and at 150% scaling.

## Calendar

- [ ] Arrows, wheel and touchpad change the month; clicking its name returns to today.
- [ ] Clicking a day opens it in Google Calendar; in Sliver, clicking the compact month opens the month view.
- [ ] In Dials and Panels all of that works in the strip; the arrows show only while the pointer is on the calendar.
- [ ] Left on overnight, and after sleep, today is marked correctly.

## Layer and tray

- [ ] *Behind windows*: other windows cover the strip and it does not come forward on hover. The tray menu brings it back.
- [ ] *Reserve space*: a maximized window stops beside the strip, on every edge and display and at 150% scaling. The space is
      free again after a layer change, hiding, undocking and Quit.
- [ ] With space reserved, moving the taskbar or making it hide itself keeps the strip beside it.
- [ ] A tray click hides and shows the strip; Settings opens the settings window; Quit ends winfo.
- [ ] The strip is not in the taskbar or in Alt+Tab.
- [ ] Starting winfo a second time shows a hidden strip and starts no second one.

## After interruptions

- [ ] Blur is there again after unlocking, after sleep, and after connecting or leaving a remote session.
- [ ] After a change of resolution or scaling the strip is docked and sized correctly.
