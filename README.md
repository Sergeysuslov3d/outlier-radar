# Outlier Radar

**Find YouTube videos that got many times more views than their channel usually gets.** Free, open source, runs on your own computer.

A video with 2 million views means little on a channel that always gets 2 million. The same video on a channel that usually gets 40,000 is a **50x outlier**: proof that the topic, title or thumbnail hit something. Creators use outliers to find video ideas that already worked for small channels, before a niche gets crowded.

Paid tools sell this as a monthly subscription. Outlier Radar does the core of it locally with your own free YouTube API key.

<!-- TODO: add a screenshot or GIF of the results grid here -->

## Features

- **Search any topic.** Outlier Radar searches YouTube, scans every channel it finds and keeps the videos that beat their channel's median.
- **Add channels directly.** Paste links, @handles or channel IDs to scan your competitors.
- **Filter and sort.** Multiplier (2x to 50x+), views, channel size, upload date, length, language, keyword. Sort by multiplier, views, views per subscriber or newest.
- **Spot paid promotion.** Videos with millions of views but almost no likes are tagged as probable ads and hidden by default.
- **Hide topics you do not want.** Music videos, trailers, kids content, sport, ambient, podcasts, reactions, clips, news networks, Shorts.
- **Favorites, channel blocklist, CSV export.**
- **Stays within the free quota.** A live meter shows the units used today, and scans stop before the daily limit.
- **Private.** Your database, favorites and API key never leave your machine. There is no account, no telemetry and no server other than YouTube's API.
- **No dependencies.** Plain Python 3.9+ and a browser. Nothing to `pip install`.

## Quick start

1. Install [Python 3.9 or newer](https://www.python.org/downloads/) (on Windows, tick *Add python.exe to PATH*).
2. Download this repository (green **Code** button, then **Download ZIP**) and unzip it, or:
   ```sh
   git clone https://github.com/Sergeysuslov3d/outlier-radar.git
   cd outlier-radar
   ```
3. Start it:
   - Windows: double-click `run.bat`
   - macOS / Linux: `sh run.sh` (or `python3 -m outlier_radar`)
4. Your browser opens `http://127.0.0.1:5193`. Paste your YouTube API key (see below) and search a topic.

Options: `python -m outlier_radar --port 8080 --no-browser`. If the port is busy, the next free one is used. Starting it a second time just opens the running copy. You can also pass the key as the `YOUTUBE_API_KEY` environment variable instead of saving it in the app.

## Getting a YouTube Data API key (free, about 3 minutes)

1. Open the [Google Cloud Console](https://console.cloud.google.com/projectcreate) and create a project.
2. Enable [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com) for it.
3. Open [Credentials](https://console.cloud.google.com/apis/credentials), choose **Create credentials → API key**.
4. Optional but recommended: edit the key and restrict it to *YouTube Data API v3*.

**Step-by-step guide with fixes for common errors: [docs/api-key.md](docs/api-key.md)** ([на русском](docs/api-key.ru.md)).

No billing account is needed. Every project gets **10,000 quota units per day**, reset at midnight Pacific time.

| Action | Cost |
| --- | --- |
| Topic search, per 50 results | 100 units |
| Scanning one channel (details, recent uploads, their stats) | about 2 units |
| One typical topic search, 50 results, ~35 new channels | about 170 units |

So a free key covers roughly 50 topic searches a day, or about 4,000 channel rescans.

## How an outlier is calculated

For each channel, Outlier Radar reads its 50 most recent uploads and takes the **median views of the videos longer than 3 minutes** (Shorts would distort it). Every upload gets a multiplier:

```
multiplier = video views / channel median
```

Videos at 2x or more are saved. Channels with fewer than 6 long videos are skipped, because their median means nothing yet. The median is used instead of the average so that one viral hit does not hide itself.

A channel scanned in the last 7 days is skipped by later searches to save quota. Use **Rescan** to refresh view counts.

YouTube's developer policies require stored API data to be refreshed or deleted within 30 days, so outliers that were not rescanned for 30 days are removed automatically. Favorites are kept.

## Where your data lives

Everything is in `data/radar.sqlite` next to the code (or in `~/.outlier-radar/` if you installed it with pip): channels, outliers, favorites, blocked channels, settings and your API key. Delete the folder to start over. `data/` is in `.gitignore`, so it is never committed.

The server listens only on `127.0.0.1`, answers only this computer, and rejects requests made by other websites open in your browser. See [SECURITY.md](SECURITY.md).

## Topic filters

Topics are matched by words in titles and channel names. The rules are in [`outlier_radar/topics.py`](outlier_radar/topics.py). They are deliberately narrow, so some videos will slip through. Pull requests with better rules are welcome.

## Development

```sh
python -m unittest -v
```

The tests run against a fake YouTube API ([`tests/fake_api.py`](tests/fake_api.py)), so they need no key and use no quota.

Project layout:

```
outlier_radar/
  youtube.py   YouTube Data API client, parsing, outlier math
  server.py    local web server, scan jobs, queries
  db.py        SQLite storage and quota tracking
  lang.py      language detection from titles
  topics.py    optional topic filters
  static/      the web interface (plain HTML, CSS, JS)
tests/
```

## Roadmap

- Track how fast fresh outliers grow (views per day between rescans)
- Scheduled rescans of saved channels
- "New channels" view: channels under 6 months old with a breakout video
- More languages for the topic filters

Ideas and bug reports: [open an issue](https://github.com/Sergeysuslov3d/outlier-radar/issues).

## License

MIT. Outlier Radar is not affiliated with YouTube or Google. It uses the official YouTube Data API, and you are responsible for following the [YouTube API Services Terms of Service](https://developers.google.com/youtube/terms/api-services-terms-of-service).
