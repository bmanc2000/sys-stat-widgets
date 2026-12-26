# Show Google Calendar events in sys-stat-widgets

sys-stat-widgets has no account of its own at Google. You make a small file in your own Google account, which Google calls an OAuth
client, and sys-stat-widgets uses it to read your calendar. It is not an API key: those cannot read a private calendar.
sys-stat-widgets can read events but never change them.

These steps use Google's *Personal mode*, which is for apps that only you use. They were followed with a real account in
December 2026.

## Make the file

1. In your browser, sign in to Google with the account whose calendar you want. The file works for no other account.
2. Open [Google's page for Personal mode](https://console.cloud.google.com/auth/overview/personal?apis=ws&clientType=desktop).
3. Leave **Create a new project** as it is. A project made earlier in another way can't be changed to Personal mode.
4. Leave **Desktop app** as it is. As name you can give *sys-stat-widgets*. Leave the box about an AI-powered agent empty.
5. Tick the box to agree to Google's policy and click **Continue**.
6. Click **Download JSON** before you close the window that appears. Google shows the whole secret only once. If you miss it, make
   another client.

The link also turns on the Google Calendar API, together with Google's other Workspace APIs. The project is called
*personal-mode-app*, whatever name you gave.

## Connect sys-stat-widgets

1. Open sys-stat-widgets' settings and go to **Calendar**, **Google Calendar**.
2. Click **Choose file** and pick the file you downloaded. Its name starts with `client_secret`. If you chose a file before, the
   button is called **Other file**.
3. Click **Connect Google Calendar**. Google's page opens in your browser.
4. Sign in with the account that made the file.
5. Leave both boxes ticked: one is for the list of your calendars, the other for their events. Continue.
6. The page says that sys-stat-widgets is signing in. Close it. In settings, tick the calendars you want to see.
7. sys-stat-widgets has kept what it needs, so delete the downloaded file or put it somewhere safe. Don't share it.

## If something goes wrong

| sys-stat-widgets says | What to do |
|---|---|
| The Google Calendar API is not turned on for this client | Open the [Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com) page, select the project of the file at the top and click **Enable**. It can take some minutes to work |
| This client is for a website | Make a new one of the type *Desktop app* |
| sys-stat-widgets needs both permissions | Connect again and leave both boxes ticked |
| Google did not allow the sign-in | Sign in with the account that made the file |
| Google needs you to sign in again | Click **Sign in again**. If that comes back every week, the file is from a project in *Testing*: make a new one with the steps above |
| Google does not know this client any more | It was deleted. Google also deletes clients that were not used for six months. Make a new one |
| Google does not let sys-stat-widgets read the events of a calendar | Its owner shares only when they are busy. Untick it, or ask for more access |
| Google can't be reached now | sys-stat-widgets tries again by itself and shows the events it read last |

With a work or school account, the administrator can block such apps **(not checked)**.

## Stop

**Disconnect** in sys-stat-widgets' settings takes back the access at Google and deletes the sign-in from this PC. The client stays, so you
can connect again without the file. To remove that too, quit sys-stat-widgets and delete `%LOCALAPPDATA%\sys-stat-widgets\google.dat`, and delete the
client or the whole project in the Google console. Everything that has access to your account is listed at
[myaccount.google.com/connections](https://myaccount.google.com/connections).

## Sources

- [Personal mode](https://support.google.com/cloud/answer/15544987)
- [Audience: personal, testing and production](https://support.google.com/cloud/answer/15549945)
- [OAuth clients](https://support.google.com/cloud/answer/15549257)
- [OAuth 2.0 for desktop apps](https://developers.google.com/identity/protocols/oauth2/native-app)
- [Calendar API scopes](https://developers.google.com/workspace/calendar/api/auth)
