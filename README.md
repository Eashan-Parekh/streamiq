# StreamIQ

Local livestream chat analysis and clip-candidate detection. It reads Twitch chat
(live or from saved logs), finds moments where chat activity rises well above its
recent norm, explains why, and exports them. Everything runs on your Mac.

> Scores estimate **chat engagement relative to recent activity**. They are not a
> measure of how entertaining a moment is. Audio and video are not analyzed yet.

## What it does

| Feature | Needs a Twitch account? |
|---|---|
| Analyze saved chat logs and export ranked moments | No |
| Capture a live channel and detect moments as they happen | Yes |
| Create a Twitch clip for a detected moment | Yes |
| Watch several streamers and publish clips automatically | Yes |

Not built: video download, subtitles, and posting to YouTube, Instagram or TikTok.

## Install (first time, macOS)

1. Install [Homebrew](https://brew.sh) if you do not have it.
2. Install Git, Python and Node.js:

   ```bash
   brew install git python@3.13 node
   ```

3. Download the project (replace `YOUR-USERNAME` with the owner of the repository):

   ```bash
   git clone https://github.com/YOUR-USERNAME/streamiq.git
   ```

   A private repository asks you to sign in. The easiest way is
   `brew install gh`, then `gh auth login`.

4. Start it:

   ```bash
   cd streamiq
   ./start.sh
   ```

5. Open <http://localhost:8000>.

The first run takes a few minutes: it creates `backend/.venv`, installs packages,
builds the web interface and sets up the database. Stop with Ctrl+C. Use another
port with `PORT=8010 ./start.sh`.

Requirements: Python 3.12 or 3.13, Node.js 20.19 or newer (tested with 3.13 and 24).

### Try it without a Twitch account

Create sample chat logs (generated data, not a real stream):

```bash
cd backend && .venv/bin/python -m tests.synthetic
```

Then open **Chat analyzer** and drop in `data/synthetic/sudden_spike.jsonl` from the
project folder.

## Analyze existing chat logs (no Twitch account needed)

1. Open **Chat analyzer**.
2. Drop a `.jsonl`, `.json` or `.txt` file, or click **Analyze** next to a file in
   `data/captures/`.
3. Read the import report (imported, skipped, duplicates, and why).
4. Open **Clip candidates** to sort, filter, expand and export.

Accepted formats:

| Format | Shape |
|---|---|
| `.jsonl` | One object per line: `timestamp`, `username`, `message`; optional `user_id`, `message_id`, `badges`, `channel`, `emotes`, `metadata` (the capture format) |
| `.txt` | `[2026-11-14T22:35:04.800000+00:00] username: message`, or `[1:02:03] username: message` |
| `.json` | An array of the objects above, `{"messages": [...]}`, or VOD chat downloads with `comments[].content_offset_seconds` |

Timestamps may be ISO-8601 (no timezone is read as UTC), epoch seconds or
milliseconds, or offsets from stream start. Records without a usable timestamp are
skipped and reported; none are invented. At least 70 s of continuous chat (with
default settings) is needed before anything can be scored.

## Get your Twitch API credentials

Needed for everything live. Each person uses **their own** app and credentials.

### 1. Prepare your Twitch account

Verify your email address and turn on two-factor authentication in Twitch under
**Settings → Security and Privacy**. The developer console requires both.

### 2. Register an application

Already have one? Skip to step 3.

1. Open <https://dev.twitch.tv/console/apps> and sign in.
2. On **Applications**, click **Register Your Application**.
3. Fill in:

   | Field | Value |
   |---|---|
   | Name | Anything unique, for example `streamiq-yourname` |
   | OAuth Redirect URLs | `http://localhost` (required by the form; StreamIQ does not use it), then **Add** |
   | Category | Application Integration |
   | Client Type | Confidential |

4. Complete the "I'm not a robot" check and click **Create**.

### 3. Copy the Client ID and Secret

1. Click **Manage** next to your app.
2. In the project folder, create your private settings file and open it:

   ```bash
   cp -n .env.example .env
   open -e .env
   ```

3. Copy the **Client ID** into `TWITCH_CLIENT_ID=`.
4. Click **New Secret** and copy it into `TWITCH_CLIENT_SECRET=`. Twitch shows it
   only once, and a new secret invalidates the previous one. A **Public** app has no
   secret; leave that line empty.
5. No spaces around `=`. Save the file.

> **Keep `.env` private.** Never commit it, screenshot it or send it to anyone. It is
> listed in `.gitignore`. If a secret leaks, click **New Secret** to replace it.

### 4. Connect StreamIQ to your account

1. Start StreamIQ (restart it if it was already running).
2. Open **Settings** and click **Connect Twitch**.
3. Follow the link, check the code and approve.
4. Settings shows **Signed in as** your username.

StreamIQ asks for two permissions: **`chat:read`** (read chat over Twitch IRC) and
**`clips:edit`** (create clips as you: on click, or automatically on **Auto clips**).
(`user:read:chat` is the EventSub scope and does not work for IRC.)

This uses Twitch's [Device Code Grant Flow](https://dev.twitch.tv/docs/authentication/getting-tokens-oauth/#device-code-grant-flow).
The login is cached in `data/.twitch_token.json` (readable only by you) and refreshed
when it expires. If **Settings** shows a missing permission, click **Reconnect
Twitch**; the saved login is replaced only after Twitch confirms both permissions.
With a **Public** client type, refresh tokens expire after 30 days; reconnect when
asked.

Alternative: put a token you already have in `TWITCH_ACCESS_TOKEN`. It cannot be
refreshed automatically.

### Troubleshooting

| Problem | Fix |
|---|---|
| **Connect Twitch** is greyed out | `TWITCH_CLIENT_ID` is empty, or StreamIQ was not restarted |
| "needs your Client Secret" | Add `TWITCH_CLIENT_SECRET` and restart |
| Missing permission warning | **Reconnect Twitch** |
| Port 8000 is in use | Another copy is running, or use `PORT=8010 ./start.sh` |
| No candidates | Wait out the 70 s warm-up, or raise **Sensitivity** in Settings |

## Live capture

1. Open **Live capture** and enter a channel name.
2. **Connect** shows chat and statistics. **Start capture** also saves messages and
   detected moments (it connects first if needed).
3. Detection starts after about 70 s of connected time, while the baseline builds.
4. **Stop capture** keeps everything: the session, its candidates, and
   `data/captures/<channel>_<date>_<time>.jsonl` and `.txt`.

Dropped connections reconnect with backoff. After an interruption longer than one
window the baseline is rebuilt. An offline channel can be joined but may send
little or no chat. If the app is killed mid-capture, saved data is kept and the
session is marked *interrupted*.

The original terminal script is kept at `scripts/twitch_chat_test.py`.

## Create Twitch clips

A moment detected during live capture shows **Create Twitch clip** on its card and
in the notification. Click it, then **Publish clip on Twitch** to confirm. The Live capture
page never clips by itself; for automatic clipping see below.

- The clip is **public, under your account**.
- You have **45 seconds after the chat peak**. Twitch clips the broadcast around
  the moment of the request, so later clicks would miss it. Detection itself uses
  some of that time. Older moments and imported logs cannot be clipped.
- StreamIQ asks for a 60 s clip and gives it an automatic title from the chat
  reaction, such as "channel: Chat can't stop laughing (5.4x usual chat speed)".
  The wording is fixed; chat messages are never put in titles. If Twitch rejects the
  title, its default is used. Use **Edit on Twitch** to trim or retitle.
- Subtitles are not added: the clip request has no option for them.
- The channel must be live and allow you to clip.
- StreamIQ does not download video.

## Watch streamers and clip automatically

Open **Auto clips** and add channel names.

> With **Auto-publish clips** on (the default), strong moments become **public clips
> under your Twitch account without asking**. There is no per-clip or daily limit.

- Live status is checked every minute. Up to 7 live channels (adjustable to 15) are
  captured at once; list order decides who gets a free slot.
- Capture of a channel stops after two checks show it offline.
- A moment scoring **65** or more (adjustable) is clipped about 10 s after its chat
  peak. Detection and the 70 s warm-up work as on the Live capture page.
- The **review list** shows every attempt with Watch and Edit links, or why it
  failed. Delete unwanted clips on Twitch. Failed attempts are not retried.
- Turn off **Auto-publish clips** to stop publishing, or **Watch streamers** to stop
  capturing. The list is remembered, and watching resumes when StreamIQ starts.
- StreamIQ must be running and the Mac awake. To prevent idle sleep:

  ```bash
  caffeinate -i ./start.sh
  ```

## Export

On **Clip candidates** (or after an import), click **Export JSON** or **Export CSV**.
The export follows the current sort and minimum-score filter. Times are UTC ISO-8601
(or `H:MM:SS` offsets); the web interface shows your local time. CSV cells that
could run as spreadsheet formulas are prefixed with `'`.

## How detection works

Code: [`backend/app/analysis/`](backend/app/analysis). Live and offline analysis
use the same detector.

1. Every second, the trailing **10 s window** is measured: messages, rate, unique
   chatters and ratio, emote messages, most shared emote and phrase, reaction
   messages (laughter, hype, shock, negative, clip requests), change in velocity.
2. The **baseline** is the median of earlier windows (default 5 minutes), never
   future ones. The recent 60 s median raises it when activity grows gradually.
   Spread uses median absolute deviation with a floor of √(expected + 1).
3. Each signal (velocity, participation, emotes, reactions) needs both a high
   robust z-score (1.5 → 6) **and** a relative increase (1.25× → 3×).
4. A window triggers when it has enough messages and chatters, is above baseline, at
   least two signals fire, and the weighted score passes the threshold
   (`70 − 50 × sensitivity`).
5. Triggers within 30 s merge into one candidate. The strongest window gives the
   peak; the clip interval is 30 s either side.
6. Final score = weighted mean of the four signals at the peak plus persistence
   (how long activity stayed elevated). Default weights: 35 / 25 / 15 / 15 / 10.

Only 3 messages per person per window count toward activity, so one spammer cannot
create a moment. All values are editable in **Settings**.

Limitations: emote recognition for logs without emote data is heuristic; reaction
patterns are mostly English; a spike during the first 70 s cannot be detected; the
thresholds have been checked on synthetic data and one 17-minute real log, not
validated against human-labelled highlights. Chat lags the stream by several
seconds, so widen the lead-in if clips start late.

## Architecture

```text
Twitch IRC ──> twitch/irc.py ──> services/capture.py ──┬─> JSONL + TXT files
                                        │              ├─> SQLite
log files ──> chat/parsers.py ──> analysis/detector.py ┴─> WebSocket ─> React UI
```

```text
backend/app/
  analysis/   settings, message signals, detector, offline runner
  chat/       normalized message model and file parsers
  twitch/     authentication and IRC client
  services/   storage, capture, background jobs, exports, WebSocket fan-out
  api/        REST and WebSocket routes (docs at /docs)
backend/alembic/  database migrations
frontend/src/     React + TypeScript + Tailwind + Recharts + Lucide
data/             chat captures and token cache (gitignored)
media/            SQLite database (gitignored)
```

Decisions: IRC was kept because it already worked (Twitch recommends EventSub; the
client is isolated in `twitch/` if that is needed later). Chat results have their
own tables, because the existing `highlight_candidates` schema requires a media file;
it is unchanged for future audio/video work.

The server listens on `127.0.0.1` only and rejects foreign hosts and cross-site
requests. It has no login, so do not expose it to a network.

## API

`GET /api/health`, `GET /api/status`, `POST /api/capture/{connect,start,stop,disconnect}`,
`GET /api/capture/{stats,messages}`, `POST /api/analyze/{upload,run}`,
`GET /api/analyze/jobs/{id}`, `GET /api/candidates[/{id}]`, `GET /api/export/{json,csv}`,
`GET|PUT /api/settings`, `GET /api/sessions`, `POST /api/candidates/{id}/clip`,
`GET|PUT /api/monitor`, `GET /api/clips`, `WS /api/ws`.
Full reference: <http://localhost:8000/docs>.

## Development

```bash
cd backend && .venv/bin/python -m pytest
```

```bash
cd backend && .venv/bin/python -m tests.synthetic
```

The second command writes synthetic sample logs to `data/synthetic/`.

The interface is React, TypeScript, Tailwind CSS (design tokens in
`frontend/src/index.css`), Recharts and Lucide icons, with the Geist fonts bundled
locally. Press ⌘K to jump between pages; on Clip Candidates, `j`/`k` or the arrow
keys move through moments and `/` focuses search.

Frontend with hot reload (backend running on port 8000), at <http://localhost:5173>:

```bash
cd frontend && npm run dev
```

## Configuration

See `.env.example`. `STREAMIQ_DATA_DIR` (default `media`) holds the database and
`STREAMIQ_CHAT_DIR` (default `data`) holds captures. Relative paths resolve from the
project folder. Only local SQLite is supported. To reset detection settings, use
**Settings → Restore defaults**.
