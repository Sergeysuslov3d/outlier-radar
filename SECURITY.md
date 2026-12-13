# Security

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's **private vulnerability reporting**: the *Security* tab of this repository → *Report a vulnerability*. You will get an answer within a few days.

## How Outlier Radar protects you

- **Local only.** The server binds to `127.0.0.1` and answers only connections from the same computer. Other devices on your network cannot reach it.
- **Other websites cannot use it.** The server accepts requests only from its own page: the `Host` and `Origin` must be exactly `127.0.0.1` or `localhost` on its own port, cross-site `Sec-Fetch-Site` requests are refused, and every change must be a JSON request (which browsers will not send cross-site without permission the server never grants). This blocks cross-site requests, DNS rebinding, and pages served by other apps on other localhost ports. The page cannot be framed by other sites.
- **Untrusted text stays text.** Video titles and channel names are written by strangers. The interface escapes every one of them, and a strict Content Security Policy forbids inline and third-party scripts. CSV exports neutralize cells that spreadsheet apps would run as formulas.
- **Your API key stays with you.** It is stored in `data/radar.sqlite` (ignored by git; on macOS and Linux readable only by your user), sent only to `googleapis.com` over HTTPS, and never sent back to the browser (the settings page shows only its last four characters).
- **No dependencies.** Only the Python standard library, so there are no third-party packages to compromise.

## What you should do

- Restrict your API key in Google Cloud Console to *YouTube Data API v3*. Without a billing account on the project, a leaked key can only use up your free daily quota, never cost money.
- Never commit the `data/` folder or share `radar.sqlite`: it contains your key.
- Anything already running on your computer with your user rights can read your files, including the database. Outlier Radar cannot protect against malware on the same machine.
