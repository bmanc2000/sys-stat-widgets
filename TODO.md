# sys-stat-widgets: to confirm and to do

Open points for release 1.0.0 (2026-12-25). The full check list is [docs/manual-tests.md](docs/manual-tests.md); this is what
matters most from it, and what waits for a decision.

## Google Calendar setup: on hold

The user tried it on 2026-12-24 and found that the Google Calendar setup **does not have all the information it needs**. Put
on hold by the user. Until this is done, treat events from Google Calendar as unfinished.

- [ ] Find out what is missing: in the setup steps, in sys-stat-widgets' settings, or in the file from Google. Ask the user where they
  got stuck and what the screen said. Never ask for the file or its contents.
- [ ] Correct [the setup steps](sys_stat_widgets/google-calendar-setup.md), and the settings card if needed.
- [ ] Confirm the button names and the order of pages in Google's console. The steps were written from Google's documentation.
- [ ] Confirm the "unverified app" page: *Advanced*, then *Go to sys-stat-widgets*.
- [ ] Confirm that a client of the type *Desktop app* signs in with the downloaded file.
- [ ] Confirm that real events show with the right days and times: recurring, all day, over several days, private.
- [ ] Confirm that the sign-in still holds after a restart, and after 8 days with the app published.
- [ ] Confirm that *Disconnect* removes sys-stat-widgets from the Google account's connections.
- [ ] Confirm what Google answers for a calendar shared as free/busy only. The code allows for a refusal, partly from memory.
- [ ] Confirm whether a work or school account blocks it.

## Outlook

- [ ] Confirm that events show from a real, open classic Outlook. It was closed at every check so far.
- [ ] Confirm that clicking a day opens classic Outlook at that day.
- [ ] Calendar link with a real published calendar, from Microsoft 365 and from Outlook.com: titles, days and times, recurring and
  changed events. So far only made-up files were read.
- [ ] On a PC managed by a company: does it allow installing sys-stat-widgets, reading classic Outlook, and publishing a calendar?
- [ ] Reading the new Outlook directly needs a Microsoft sign-in, which a company may have to approve (plan, step 35). Decide
  whether the calendar link is enough.

## Claude

- [ ] Real limits: connect the status line and compare with `/usage` in Claude Code, also after a reset.
- [ ] Limits asked from Anthropic while Claude Code is closed. The real address was never called in a test.
- [ ] sys-stat-widgets beside a running claude-usage, with one history.

- [ ] A limit that Anthropic raises or resets early shows only after sys-stat-widgets has asked Anthropic, about 10 minutes later, or
  after the window resets if that is off. Decide whether that is good enough.
- [ ] claude-usage installed after sys-stat-widgets and serving the status line: sys-stat-widgets then gets limits only by asking Anthropic.

## Using it

- [ ] Docking to corners, sliding along the edge and dropping groups between others with a real mouse.
- [ ] *Reserve space* with several groups at one edge and at different edges, with maximized windows.
- [ ] The strip comes back after the display was off, after lock and after sleep.
- [ ] Several displays, and scaling other than 100%.
- [ ] Settings window with a contrast theme, and with transparency effects off.
- [ ] Install on a second PC (plan, step 21), with the one line from the README, and update from 0.1.0.
- [ ] *Start at login* after signing out and in.

## Measure and decide

- [ ] Measure Dials and Panels again as installed. In the last run the display went to rest and sys-stat-widgets paused.
- [ ] Decide on Rust (plan, step 26; [docs/performance.md](docs/performance.md)).
