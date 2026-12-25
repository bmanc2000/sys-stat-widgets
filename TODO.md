# winfo: to confirm and to do

Open points as of release 0.1.0 (2026-12-24). The full check list is [docs/manual-tests.md](docs/manual-tests.md); this is what
matters most from it, and what waits for a decision.

## Google Calendar setup: on hold

The user tried it on 2026-12-24 and found that the Google Calendar setup **does not have all the information it needs**. Put
on hold by the user. Until this is done, treat events from Google Calendar as unfinished.

- [ ] Find out what is missing: in the setup steps, in winfo's settings, or in the file from Google. Ask the user where they
  got stuck and what the screen said. Never ask for the file or its contents.
- [ ] Correct [the setup steps](winfo/google-calendar-setup.md), and the settings card if needed.
- [ ] Confirm the button names and the order of pages in Google's console. The steps were written from Google's documentation.
- [ ] Confirm the "unverified app" page: *Advanced*, then *Go to winfo*.
- [ ] Confirm that a client of the type *Desktop app* signs in with the downloaded file.
- [ ] Confirm that real events show with the right days and times: recurring, all day, over several days, private.
- [ ] Confirm that the sign-in still holds after a restart, and after 8 days with the app published.
- [ ] Confirm that *Disconnect* removes winfo from the Google account's connections.
- [ ] Confirm what Google answers for a calendar shared as free/busy only. The code allows for a refusal, partly from memory.
- [ ] Confirm whether a work or school account blocks it.

## Outlook

- [ ] Confirm that events show from a real, open classic Outlook. It was closed at every check so far.
- [ ] Confirm that clicking a day opens classic Outlook at that day.
- [ ] Work PC: is it only the new Outlook (`olk`), or is "Outlook (classic)" there too?
- [ ] Work PC: does company policy allow installing winfo, and reading Outlook from another program?
- [ ] Events with only the new Outlook need a Microsoft sign-in, probably approved by the IT department (plan, step 35). Decide
  whether to ask for it.

## Using it

- [ ] Docking to corners and sliding along the edge with a real mouse, also with *Reserve space* and maximized windows.
- [ ] The strip comes back after the display was off, after lock and after sleep.
- [ ] Several displays, and scaling other than 100%.
- [ ] Settings window with a contrast theme, and with transparency effects off.
- [ ] Install on a second PC (plan, step 21).
- [ ] *Start at login* after signing out and in.

## Measure and decide

- [ ] Measure Dials and Panels again as installed. In the last run the display went to rest and winfo paused.
- [ ] Decide on Rust (plan, step 26; [docs/performance.md](docs/performance.md)).
