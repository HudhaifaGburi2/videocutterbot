# videocutterbot

A Telegram bot that cuts a video into parts short enough for WhatsApp Status
and other story apps, and sends the parts back in order.

## How it works

1. Send the bot a video (as a video or as a file).
2. Pick a part length: **30s**, **60s – Instagram / Snapchat**,
   **90s – WhatsApp**, **120s – Facebook**, or **Custom length** (type the seconds).
3. The bot replies with `Part 1/5`, `Part 2/5`, … ready to post.

Each part is re-encoded to H.264 + AAC MP4 and is half a second shorter than
the limit you chose, so the status app never trims it. Cuts are frame-exact,
and every part is checked against the limit before anything is sent. Videos
larger than 720p are scaled down to 720p.

It accepts the usual files (MP4, MOV, MKV, WebM, AVI and others), including
slideshows and a still picture with sound.

## Languages

The bot speaks Arabic, Russian, Kazakh, Kyrgyz, French and English. Everyone
starts in **Arabic**; `/start`, `/help` and `/language` show the language
buttons, and the choice is remembered per user (in `data/state.pickle`).

All wording lives in `messages.py`. The default language is `DEFAULT_LANGUAGE`
in `config.py`.

## Profile in Telegram

Each time it starts, the bot sets its command menu (`/start`, `/help`,
`/language`), its description and its short "about" text: in Arabic for
everyone, and in the other five languages for people whose Telegram app uses
one of them. If the bot has no profile picture yet, it also gets
`assets/profile.jpg` (scissors cutting a film strip).

The picture Telegram shows above the description in an empty chat cannot be
set by a bot. To add it, open @BotFather → `/mybots` → your bot → Edit Bot →
Edit Description Picture, and upload `assets/description.jpg`.

## Run it

You need Python 3.11+, `ffmpeg`, and a bot token from
[@BotFather](https://t.me/BotFather).

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # then put your token in .env
.venv/bin/python bot.py
```

Or with Docker (ffmpeg is included in the image):

```bash
docker build -t videocutterbot .
docker run -d --restart unless-stopped --env-file .env \
    -v videocutterbot-data:/app/data videocutterbot
```

The `-v` volume keeps users' language choices when the container is replaced.

### Coolify

Create the app from this public repository with the **Dockerfile** build pack,
add `BOT_TOKEN` as an environment variable, and add a volume mounted at
`/app/data`. The bot needs no domain.

For the health check, use path `/health` on port `8080`; it answers `200 ok`
while the bot runs. The Docker image also has the same check built in. Set
`HEALTH_PORT` to use another port.

## Limits

- Videos up to **20 MB**, **15 minutes** and 4K. 20 MB is the most Telegram's
  cloud Bot API lets a bot download.
- At most 50 parts per video, one video per user at a time, two videos being
  cut at once.
- Private chats only; the bot ignores videos posted in groups.

The part-length buttons and every limit are plain numbers in `config.py`.
Status limits change from time to time, so check the app's trim screen if a
preset looks out of date.

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

The tests cut real clips with ffmpeg and run the whole conversation against a
fake Telegram server, so they need no token and no network.

## Files

- `bot.py` – Telegram handlers and the cutting job
- `cutter.py` – split maths, `ffprobe` and `ffmpeg` calls
- `messages.py` – everything the bot says, in all six languages
- `config.py` – presets, limits and the default language
- `assets/` – the bot's pictures (`profile.svg` is the drawing they are made from)
