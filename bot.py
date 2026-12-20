"""Telegram bot: send a video, pick a part length, get status-sized parts back."""

import asyncio
import datetime as dtm
import logging
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from dotenv import load_dotenv
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputProfilePhotoStatic,
    ReplyParameters,
    Update,
)
from telegram.error import BadRequest, InvalidToken, RetryAfter, TelegramError
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    PersistenceInput,
    PicklePersistence,
    filters,
)

from config import (
    DEFAULT_LANGUAGE,
    JOB_TIMEOUT,
    MAX_CUSTOM_SECONDS,
    MAX_INPUT_BYTES,
    MAX_JOBS,
    MAX_OUTPUT_BYTES,
    MAX_PARTS,
    MAX_PIXELS,
    MAX_SOURCE_SECONDS,
    MIN_CUSTOM_SECONDS,
    PRESETS,
    PROGRESS_SECONDS,
    UPLOAD_READ_TIMEOUT,
)
from cutter import CutError, VideoInfo, cut_parts, plan_parts, probe
from messages import LANGUAGES, button_label, text

# python-telegram-bot is moving durations from numbers to timedelta; opt in to
# the new form now so the library does not warn on every video.
os.environ.setdefault("PTB_TIMEDELTA", "1")

log = logging.getLogger("videocutterbot")

# Each user's chosen language is kept here so it survives a restart.
STATE_FILE = Path(__file__).with_name("data") / "state.pickle"

# The commands in Telegram's menu; "cmd_<name>" in the catalog describes each.
MENU = ("start", "help", "language")

# Scissors cutting a film strip: given to the bot if it has no picture yet.
PROFILE_PHOTO = Path(__file__).with_name("assets") / "profile.jpg"

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
WORKDIR_PREFIX = "videocutter-"

# A typed part length: a whole number, optionally followed by a word for seconds.
_LENGTH = re.compile(r"(\d+)\s*(\D*)")
_SECOND_WORDS = {
    "", "s", "sec", "secs", "second", "seconds", "seconde", "secondes",
    "с", "сек", "секунд", "секунда", "секунды",
    "ث", "ثانية", "ثواني", "ثوان",
}


class RedactingFormatter(logging.Formatter):
    """Writes log lines with the bot token blanked out, whoever logged it."""

    def __init__(self, fmt: str, secret: str) -> None:
        super().__init__(fmt)
        self._secret = secret

    def format(self, record: logging.LogRecord) -> str:
        return super().format(record).replace(self._secret, "<BOT_TOKEN>")


def setup_logging(token: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingFormatter(LOG_FORMAT, token))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    # httpx logs every request URL at INFO, and those URLs contain the bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)


def sweep_workdirs() -> None:
    """Delete working folders left behind if the bot was killed mid-job."""
    for leftover in Path(tempfile.gettempdir()).glob(f"{WORKDIR_PREFIX}*"):
        shutil.rmtree(leftover, ignore_errors=True)


def tr(lang: str, key: str, **values) -> str:
    """A message from the catalog with the bot's limits filled in."""
    return text(
        lang,
        key,
        max_mb=MAX_INPUT_BYTES // (1024 * 1024),
        max_minutes=MAX_SOURCE_SECONDS // 60,
        min=MIN_CUSTOM_SECONDS,
        max=MAX_CUSTOM_SECONDS,
        max_parts=MAX_PARTS,
        **values,
    )


def language_of(context: ContextTypes.DEFAULT_TYPE) -> str:
    """The language this user picked, or the default if they have not."""
    lang = context.user_data.get("lang")
    return lang if lang in LANGUAGES else DEFAULT_LANGUAGE


def _seconds(value):
    """Telegram durations come as timedelta (new style) or plain numbers."""
    return value.total_seconds() if isinstance(value, dtm.timedelta) else value


def parse_seconds(typed: str) -> int | None:
    """Read a part length such as "45", "45s" or "٤٥ ث"; None if unusable."""
    match = _LENGTH.fullmatch(typed.strip().lower())
    if match is None or match[2].strip(" .") not in _SECOND_WORDS:
        return None
    seconds = int(match[1])
    return seconds if MIN_CUSTOM_SECONDS <= seconds <= MAX_CUSTOM_SECONDS else None


def check_upload(file_size: int | None, duration: float | None) -> str | None:
    """Return the message key for what is wrong with a video, or None."""
    if file_size is not None and file_size > MAX_INPUT_BYTES:
        return "too_big"
    if duration is not None and duration > MAX_SOURCE_SECONDS:
        return "too_long"
    return None


def length_keyboard(lang: str) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(button_label(lang, seconds, app), callback_data=f"cut:{seconds}")]
        for seconds, app in PRESETS
    ]
    rows.append([InlineKeyboardButton(tr(lang, "custom_button"), callback_data="cut:custom")])
    return InlineKeyboardMarkup(rows)


def language_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(name, callback_data=f"lang:{code}")
        for code, name in LANGUAGES.items()
    ]
    return InlineKeyboardMarkup([buttons[i:i + 2] for i in range(0, len(buttons), 2)])


# -- Handlers -------------------------------------------------------------------
async def show_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Explain the bot, with the language buttons underneath."""
    await update.effective_message.reply_text(
        tr(language_of(context), "help"), reply_markup=language_keyboard()
    )


async def show_hint(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(tr(language_of(context), "hint"))


async def acknowledge(query, alert: str | None = None) -> None:
    """Stop the spinner on a pressed button, showing `alert` as a pop-up if given.

    A press that waited too long, because the bot was not running, can no longer
    be acknowledged. It is still carried out, and an alert is sent as a message.
    """
    try:
        await query.answer(alert, show_alert=alert is not None)
    except BadRequest as err:
        log.info("A button press could not be acknowledged: %s", err)
        if alert is not None:
            await query.get_bot().send_message(query.from_user.id, alert)


async def on_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    code = query.data.removeprefix("lang:")
    await acknowledge(query)
    if code not in LANGUAGES:  # not one of our buttons
        return
    context.user_data["lang"] = code
    try:
        await query.edit_message_text(tr(code, "help"), reply_markup=language_keyboard())
    except BadRequest as err:
        if "not modified" not in str(err).lower():  # tapping the current language
            raise


async def on_video(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    lang = language_of(context)
    context.user_data.pop("custom_file_id", None)  # a newer video replaces an unanswered one
    media = message.video or message.document
    problem = check_upload(media.file_size, _seconds(getattr(media, "duration", None)))
    if problem:
        await message.reply_text(tr(lang, problem))
        return
    # Replying to the video lets the button handler find it again later
    # without the bot having to remember anything.
    await message.reply_text(
        tr(lang, "ask_length"),
        reply_markup=length_keyboard(lang),
        reply_parameters=ReplyParameters(message_id=message.message_id),
    )


async def on_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    lang = language_of(context)
    source = getattr(query.message, "reply_to_message", None)
    media = source and (source.video or source.document)
    if media is None:
        await acknowledge(query, tr(lang, "gone"))
        return

    choice = query.data.removeprefix("cut:")
    if choice == "custom":
        context.user_data["custom_file_id"] = media.file_id
        await acknowledge(query)
        await query.edit_message_text(tr(lang, "ask_custom"))
        return

    seconds = parse_seconds(choice)
    if seconds is None:  # not one of our buttons
        await acknowledge(query)
        return
    if not start_job(update, context, media.file_id, seconds, query.message):
        await acknowledge(query, tr(lang, "busy"))
        return
    context.user_data.pop("custom_file_id", None)
    await acknowledge(query)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    lang = language_of(context)
    file_id = context.user_data.get("custom_file_id")
    if file_id is None:
        await message.reply_text(tr(lang, "hint"))
        return
    seconds = parse_seconds(message.text)
    if seconds is None:
        await message.reply_text(tr(lang, "bad_custom"))
        return
    if update.effective_user.id in context.bot_data["busy"]:
        await message.reply_text(tr(lang, "busy"))
        return
    del context.user_data["custom_file_id"]
    status = await message.reply_text(tr(lang, "starting"))
    start_job(update, context, file_id, seconds, status)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Could not handle an update", exc_info=context.error)


# -- Cutting jobs ---------------------------------------------------------------
def start_job(update: Update, context: ContextTypes.DEFAULT_TYPE, file_id, limit, status) -> bool:
    """Start cutting in the background; False if this user already has a job."""
    user_id = update.effective_user.id
    state = context.bot_data
    if user_id in state["busy"]:
        return False
    state["busy"].add(user_id)
    job = asyncio.create_task(
        run_job(context.bot, state, user_id, update.effective_chat.id,
                file_id, limit, status, language_of(context))
    )
    state["jobs"].add(job)
    job.add_done_callback(state["jobs"].discard)
    return True


async def cancel_jobs(app: Application) -> None:
    """Stop every running job, so the bot can shut down without waiting for them."""
    jobs = list(app.bot_data["jobs"])
    for job in jobs:
        job.cancel()
    await asyncio.gather(*jobs, return_exceptions=True)


async def run_job(bot, state, user_id, chat_id, file_id, limit, status, lang) -> None:
    async def say(key: str, **values) -> None:
        try:
            await status.edit_text(tr(lang, key, **values))
        except TelegramError as err:  # e.g. the user deleted the status message
            log.info("Could not update the status message: %s", err)

    try:
        if state["slots"].locked():
            await say("queued")
        async with state["slots"]:
            async with asyncio.timeout(JOB_TIMEOUT):
                await process_video(bot, chat_id, file_id, limit, lang, say)
    except CutError as err:
        log.warning("Cutting failed: %s", err)
        await say("failed")
    except asyncio.CancelledError:  # the bot is stopping: ask the user to send it again
        await say("failed")
        raise
    except Exception:
        log.exception("Job failed")
        await say("failed")
    finally:
        state["busy"].discard(user_id)


async def process_video(bot, chat_id, file_id, limit, lang, say) -> None:
    """Download the video, cut it, and send the parts back in order."""
    with tempfile.TemporaryDirectory(prefix=WORKDIR_PREFIX) as folder:
        workdir = Path(folder)
        source = workdir / "source"
        await say("downloading")
        try:
            remote = await bot.get_file(file_id)
        except BadRequest as err:
            if "too big" in str(err).lower():
                await say("too_big")
                return
            raise
        await remote.download_to_drive(source, read_timeout=60)

        info = await probe(source)
        if info.duration > MAX_SOURCE_SECONDS:
            await say("too_long")
            return
        if info.width * info.height > MAX_PIXELS:
            await say("unsupported")
            return
        if info.duration <= limit:
            await say("already_fits", duration=round(info.duration), limit=limit)
            return
        parts = plan_parts(info.duration, limit)
        total = len(parts)
        if total > MAX_PARTS:
            await say("too_many_parts", total=total)
            return

        await say("cutting", percent=0)
        shown_at, shown_percent = time.monotonic(), 0

        async def show_progress(fraction: float) -> None:
            nonlocal shown_at, shown_percent
            percent = min(99, int(fraction * 100))
            if percent != shown_percent and time.monotonic() - shown_at >= PROGRESS_SECONDS:
                shown_at, shown_percent = time.monotonic(), percent
                await say("cutting", percent=percent)

        files = await cut_parts(source, workdir, parts, info, on_progress=show_progress)

        # Check every part before sending any: nothing goes out unless all fit.
        made = []
        for number, path in enumerate(files, 1):
            part = await probe(path)
            if part.duration > limit:
                raise CutError(f"part {number} lasts {part.duration:.2f} s, over the {limit} s limit")
            if path.stat().st_size > MAX_OUTPUT_BYTES:
                raise CutError(f"part {number} is too large to send")
            made.append(part)

        for number, (path, part) in enumerate(zip(files, made), 1):
            await say("sending", number=number, total=total)
            caption = tr(lang, "caption", number=number, total=total)
            await send_part(bot, chat_id, path, part, caption, f"part-{number}-of-{total}.mp4")
            path.unlink()
        await say("done", total=total, limit=limit)


async def send_part(bot, chat_id, path: Path, info: VideoInfo, caption: str, name: str) -> None:
    """Upload one part, waiting once if Telegram asks the bot to slow down."""
    for attempt in (1, 2):
        try:
            with path.open("rb") as video:
                await bot.send_video(
                    chat_id,
                    video,
                    duration=round(info.duration),
                    width=info.width,
                    height=info.height,
                    caption=caption,
                    supports_streaming=True,
                    filename=name,
                    read_timeout=UPLOAD_READ_TIMEOUT,
                )
            return
        except RetryAfter as err:
            if attempt == 2:
                raise
            await asyncio.sleep(_seconds(err.retry_after) + 1)


# -- The bot's profile in Telegram ----------------------------------------------
async def publish_profile(app: Application) -> None:
    """Keep the bot's command menu, description and picture in Telegram current.

    Everyone sees DEFAULT_LANGUAGE, except people whose Telegram app is set to
    one of the bot's other languages, who see their own. A failure is logged
    and never stops the bot from starting.
    """
    for step in (_publish_wording, _publish_picture):
        try:
            await step(app.bot)
        except (TelegramError, OSError) as err:
            log.warning("Could not update the bot's profile: %s", err)


async def _publish_wording(bot) -> None:
    for lang in LANGUAGES:
        code = None if lang == DEFAULT_LANGUAGE else lang  # None: for everyone else
        # Telegram limits how often these may change, so send only what differs.
        commands = [BotCommand(name, tr(lang, f"cmd_{name}")) for name in MENU]
        if list(await bot.get_my_commands(language_code=code)) != commands:
            await bot.set_my_commands(commands, language_code=code)
        description = tr(lang, "description")
        if (await bot.get_my_description(language_code=code)).description != description:
            await bot.set_my_description(description, language_code=code)
        about = tr(lang, "about")
        if (await bot.get_my_short_description(language_code=code)).short_description != about:
            await bot.set_my_short_description(about, language_code=code)


async def _publish_picture(bot) -> None:
    """Give the bot the scissors picture, unless it already has a picture."""
    if (await bot.get_user_profile_photos(bot.id, limit=1)).total_count:
        return
    with PROFILE_PHOTO.open("rb") as picture:
        await bot.set_my_profile_photo(InputProfilePhotoStatic(picture))


# -- Health check ---------------------------------------------------------------
async def start_health_server(app: Application) -> None:
    """Answer GET /health with 200 while the bot runs, for Coolify or Docker.

    Listens on the port in HEALTH_PORT (8080 if unset).
    """

    async def answer(reader, writer) -> None:
        try:
            request = await asyncio.wait_for(reader.readline(), 5)
            parts = request.split()
            if len(parts) < 2 or parts[1].split(b"?")[0] != b"/health":
                status, body = "404 Not Found", b"not found\n"
            elif app.running:
                status, body = "200 OK", b"ok\n"
            else:
                status, body = "503 Service Unavailable", b"not running\n"
            writer.write(
                f"HTTP/1.1 {status}\r\nContent-Type: text/plain\r\n"
                f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body
            )
            await writer.drain()
        except (TimeoutError, ConnectionError):
            pass
        finally:
            writer.close()

    port = int(os.environ.get("HEALTH_PORT", "8080"))
    app.bot_data["health"] = await asyncio.start_server(answer, "0.0.0.0", port)
    log.info("Health check listening on port %s at /health", port)


async def stop_health_server(app: Application) -> None:
    server = app.bot_data.pop("health", None)
    if server is not None:
        server.close()
        await server.wait_closed()


async def on_startup(app: Application) -> None:
    await start_health_server(app)
    await publish_profile(app)


async def on_stop(app: Application) -> None:
    await cancel_jobs(app)
    await stop_health_server(app)


# -- Wiring ---------------------------------------------------------------------
def build_application(token: str, request=None, state_file=None) -> Application:
    """Create the bot.

    `request` swaps the HTTP transport (used by the tests). `state_file` is
    where language choices are saved; without it they last until a restart.
    """
    builder = ApplicationBuilder().token(token).post_init(on_startup).post_stop(on_stop)
    if request is None:
        builder = builder.read_timeout(30).write_timeout(30).media_write_timeout(300)
    else:
        builder = builder.request(request)
    if state_file is not None:
        only_user_data = PersistenceInput(
            bot_data=False, chat_data=False, user_data=True, callback_data=False
        )
        builder = builder.persistence(PicklePersistence(state_file, store_data=only_user_data))
    app = builder.build()

    app.bot_data["busy"] = set()  # ids of users with a job running
    app.bot_data["jobs"] = set()  # the running job tasks
    app.bot_data["slots"] = asyncio.Semaphore(MAX_JOBS)

    private = filters.UpdateType.MESSAGE & filters.ChatType.PRIVATE
    app.add_handler(
        CommandHandler(["start", "help", "language", "lang"], show_help, filters=private)
    )
    app.add_handler(MessageHandler(private & (filters.VIDEO | filters.Document.VIDEO), on_video))
    app.add_handler(CallbackQueryHandler(on_language, pattern=r"^lang:"))
    app.add_handler(CallbackQueryHandler(on_choice, pattern=r"^cut:"))
    app.add_handler(MessageHandler(private & filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(MessageHandler(private, show_hint))  # anything else, unknown commands too
    app.add_error_handler(on_error)
    return app


def main() -> None:
    # Only the .env beside this file: the default search also walks up through
    # parent folders and could pick up some other project's token.
    load_dotenv(Path(__file__).with_name(".env"))
    token = os.environ.get("BOT_TOKEN")
    if not token:
        raise SystemExit(
            "BOT_TOKEN is not set. Copy .env.example to .env and put your @BotFather token in it."
        )
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise SystemExit(f"{tool} is not installed or not on PATH.")

    setup_logging(token)
    sweep_workdirs()
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        build_application(token, state_file=STATE_FILE).run_polling(
            allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY]
        )
    except InvalidToken:
        raise SystemExit(
            "Telegram rejected BOT_TOKEN. Check the token in .env against @BotFather."
        ) from None


if __name__ == "__main__":
    main()
