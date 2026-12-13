# Getting your YouTube API key

Outlier Radar reads public YouTube data through the official **YouTube Data API v3**. Every user needs their own key. It is free, needs no credit card, and takes about 3 minutes.

[Русская версия](api-key.ru.md)

## What you need

- A Google account (the one you use for Gmail or YouTube works).
- No billing account and no credit card. Skip any offer of a free trial.

## Step 1. Create a project

1. Open **[console.cloud.google.com/projectcreate](https://console.cloud.google.com/projectcreate)** and sign in.
2. On your first visit, choose your country and accept the Terms of Service.
3. Type any project name, for example `outlier-radar`. Leave *Location* as *No organization*.
4. Click **Create** and wait a few seconds until the notification says the project is ready.

Check that your new project is selected in the project picker at the top of the page.

## Step 2. Turn on YouTube Data API v3

1. Open **[YouTube Data API v3 in the API Library](https://console.cloud.google.com/apis/library/youtube.googleapis.com)**.
2. Make sure your project is selected at the top.
3. Click **Enable**.

## Step 3. Create the key

1. Open **[Credentials](https://console.cloud.google.com/apis/credentials)**.
2. Click **+ Create credentials** → **API key**.
3. A window shows your new key. It starts with `AIza`. Copy it.

## Step 4. Restrict the key (recommended)

A restricted key can only be used for YouTube data, so it is useless for anything else if it ever leaks.

1. On the **Credentials** page, click the name of your key (or *Edit API key* in the window from step 3).
2. Under **API restrictions**, choose **Restrict key** and tick **YouTube Data API v3**.
3. Under **Application restrictions**, leave **None**. Outlier Radar runs on your computer, so website or app restrictions would block it.
4. Click **Save**. Changes can take up to 5 minutes to apply.

## Step 5. Paste the key into Outlier Radar

Start Outlier Radar, paste the key into the welcome box and click **Save key**. You can change it later in **Settings**.

The key is stored only on your computer, in `data/radar.sqlite`. It is sent only to Google's API over HTTPS. The `data/` folder is never committed to git.

You can also pass the key as an environment variable instead of saving it in the app:

```sh
YOUTUBE_API_KEY=AIza... python -m outlier_radar          # macOS / Linux
```

```powershell
$env:YOUTUBE_API_KEY = "AIza..."; python -m outlier_radar  # Windows PowerShell
```

## How much can I scan?

Each project gets **10,000 units per day** for free. The counter resets at midnight Pacific time. Outlier Radar shows how many units you used today in the top right corner and stops a scan before the limit.

| Action | Cost |
| --- | --- |
| Topic search, per 50 results | 100 units |
| Scanning one channel | about 2 units |
| Typical topic search, 50 results | about 170 units |

That is roughly 50 topic searches a day. To see the usage in Google's console, open *APIs & Services → YouTube Data API v3 → Quotas & System Limits*.

Need more? Google reviews requests for a higher quota through the [YouTube API Services audit and quota extension form](https://support.google.com/youtube/contact/yt_api_form). It is free but takes time.

## Problems

**"The API key is not valid"**
The key was copied with a missing character or an extra space. Copy it again from the Credentials page. A brand new key can also take a minute or two to start working.

**"YouTube Data API v3 has not been used in project … or it is disabled"**
Step 2 was skipped, or it was done in a different project. Enable the API in the same project the key belongs to, then wait a few minutes.

**"Requests to this API … are blocked"**
The key's restrictions do not allow YouTube. Open the key, check that *API restrictions* include **YouTube Data API v3** and that *Application restrictions* are **None**.

**"Daily YouTube API quota is used up"**
You used 10,000 units today. Wait until midnight Pacific time, or create a key in another project.

**Can this cost me money?**
No. YouTube Data API v3 has no paid tier, and a project without a billing account can never be charged.

**I think my key leaked.**
Open [Credentials](https://console.cloud.google.com/apis/credentials), delete the old key (trash icon) and create a new one as in step 3. Then paste the new key into Outlier Radar's Settings. The old key stops working right away.
