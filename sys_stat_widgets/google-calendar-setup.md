# Show Google Calendar events in sys-stat-widgets

sys-stat-widgets has no account of its own at Google. You make a key in your own Google account, which Google calls an OAuth client, and
sys-stat-widgets uses that to read your calendar. sys-stat-widgets can read events but never change them.

Google's texts were checked in December 2026. Nobody has gone through these steps with a real account for sys-stat-widgets yet, so a
button can have a slightly different name. What could not be checked is marked **(not checked)**.

## Make the key

1. Open [console.cloud.google.com](https://console.cloud.google.com/) and sign in with the account whose calendar you want.
2. At the top, open the project list and make a new project, for example named *sys-stat-widgets*. Select it.
3. Open the [Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com) page and click
   **Enable**.
4. Open [Google Auth Platform, Branding](https://console.cloud.google.com/auth/branding) and click **Get started**. Give a name,
   such as *sys-stat-widgets*, and your email address. As audience choose **External**. Finish.
5. Open [Audience](https://console.cloud.google.com/auth/audience) and click **Publish app**, so that the status is
   **In production**. See "Why publish" below.
6. Open [Clients](https://console.cloud.google.com/auth/clients), click **Create client**, choose the type **Desktop app** and
   create it.
7. Click **Download JSON** in the window that appears. Google shows this only once. If you miss it, make another client.

## Connect sys-stat-widgets

1. Open sys-stat-widgets' settings and go to **Calendar**, **Google Calendar**.
2. Click **Choose file** and pick the file you downloaded. Its name starts with `client_secret`.
3. Click **Connect Google Calendar**. Google's page opens in your browser.
4. Sign in. Google warns that it has not verified this app. That is because you made it yourself a moment ago. Continue by
   way of **Advanced** and **Go to sys-stat-widgets** **(not checked)**.
5. Leave both boxes ticked: one is for the list of your calendars, the other for their events. Continue.
6. The page says that sys-stat-widgets is signing in. Close it. In settings, tick the calendars you want to see.
7. sys-stat-widgets has kept what it needs, so delete the downloaded file or put it somewhere safe. Don't share it.

## Why publish

While the status is **Testing**, Google ends every sign-in after 7 days, and sys-stat-widgets asks you to sign in again each week. In
production that limit does not apply. Publishing does not list your app anywhere and gives nobody access to your calendar: others
would need your key, and could then only sign in to their own.

If you would rather stay in **Testing**, add your own address under **Audience**, **Test users**, and expect to sign in weekly.

Google asks for verification of apps that many people use. Google says an app only for yourself does not need it; it stays limited
to 100 users and shows the warning in step 4.

## If something goes wrong

| sys-stat-widgets says | What to do |
|---|---|
| The Google Calendar API is not turned on for this client | Step 3, in the same project as the client. It can take some minutes to work |
| This client is for a website | Make a new one of the type *Desktop app* |
| sys-stat-widgets needs both permissions | Connect again and leave both boxes ticked |
| Google needs you to sign in again | Click **Sign in again**. If that comes back every week, publish the app |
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

- [OAuth 2.0 for desktop apps](https://developers.google.com/identity/protocols/oauth2/native-app)
- [Audience: testing and production](https://support.google.com/cloud/answer/15549945)
- [Unverified apps](https://support.google.com/cloud/answer/7454865)
- [Calendar API scopes](https://developers.google.com/workspace/calendar/api/auth)
