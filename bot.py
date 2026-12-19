"""Telegram bot: send a video, pick a part length, get status-sized parts back."""

import asyncio
import datetime as dtm
import logging
import os
import shutil
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyParameters, Update
from telegram.error import BadRequest, InvalidToken, RetryAfter, TelegramError
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import (
    MAX_CUSTOM_SECONDS,
    MAX_INPUT_BYTES,
    MAX_JOBS,
    MAX_OUTPUT_BYTES,
    MAX_PARTS,
    MAX_SOURCE_SECONDS,
    MIN_CUSTOM_SECONDS,
    PRESETS,
)
from cutter import CutError, VideoInfo, cut_part, plan_parts, probe

# python-telegram-bot is moving durations from numbers to timedelta; opt in to
# the new form now so the library does not warn on every video.
os.environ.setdefault("PTB_TIMEDELTA", "1")

log = logging.getLogger("videocutterbot")

MAX_INPUT_MB = MAX_INPUT_BYTES // (1024 * 1024)
MAX_SOURCE_MINUTES = MAX_SOURCE_SECONDS // 60
CUSTOM_RANGE = f"between {MIN_CUSTOM_SECONDS} and {MAX_CUSTOM_SECONDS}"

HELP = (
    "Send me a video and choose how long each part should be.\n"
    "I cut it into parts that fit WhatsApp Status and other stories, "
    "then send them back in order.\n"
    f"Videos can be up to {MAX_INPUT_MB} MB and {MAX_SOURCE_MINUTES} minutes long."
)
HINT = "Send me a video to cut. /help shows how it works."
ASK_LENGTH = "How long should each part be?"
ASK_CUSTOM = f"Send the part length in seconds, {CUSTOM_RANGE}."
BAD_CUSTOM = f"Please send a whole number of seconds {CUSTOM_RANGE}."
TOO_BIG = (
    f"This video is larger than {MAX_INPUT_MB} MB, the most Telegram lets me download. "
    "Please send a smaller or more compressed version."
)
TOO_LONG = f"This video is too long. I can cut videos of up to {MAX_SOURCE_MINUTES} minutes."
GONE = "I can't find that video any more. Please send it again."
BUSY = "I'm still working on your previous video. Please wait until it's done."
QUEUED = "Other videos are ahead of yours. I'll start as soon as one finishes…"
FAILED = "Sorry, I couldn't cut this video. Please send it again, or try a different file."


def _seconds(value):
    """Telegram durations come as timedelta (new style) or plain numbers."""
    return value.total_seconds() if isinstance(value, dtm.timedelta) else value


def parse_seconds(text: str) -> int | None:
    """Read a part length such as "45" or "45s"; None if it is not usable."""
    cleaned = text.strip().lower()
    for suffix in ("seconds", "second", "secs", "sec", "s"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
            break
    if not cleaned.isdecimal():
        return None
    seconds = int(cleaned)
    return seconds if MIN_CUSTOM_SECONDS <= seconds <= MAX_CUSTOM_SECONDS else None


def check_upload(file_size: int | None, duration: float | None) -> str | None:
    """Return what is wrong with an incoming video, or None if it can be cut."""
    if file_size is not None and file_size > MAX_INPUT_BYTES:
        return TOO_BIG
    if duration is not None and duration > MAX_SOURCE_SECONDS:
        return TOO_LONG
    return None


def length_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(label, callback_data=f"cut:{seconds}")]
        for seconds, label in PRESETS
    ]
    rows.append([InlineKeyboardButton("Custom length", callback_data="cut:custom")])
    return InlineKeyboardMarkup(rows)


# -- Handlers -------------------------------------------------------------------
async def show_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP)


async def show_hint(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HINT)


async def on_video(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    media = message.video or message.document
    problem = check_upload(media.file_size, _seconds(getattr(media, "duration", None)))
    if problem:
        await message.reply_text(problem)
        return
    # Replying to the video lets the button handler find it again later
    # without the bot having to remember anything.
    await message.reply_text(
        ASK_LENGTH,
        reply_markup=length_keyboard(),
        reply_parameters=ReplyParameters(message_id=message.message_id),
    )


async def on_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    source = getattr(query.message, "reply_to_message", None)
    media = source and (source.video or source.document)
    if media is None:
        await query.answer(GONE, show_alert=True)
        return

    choice = query.data.removeprefix("cut:")
    if choice == "custom":
        context.user_data["custom_file_id"] = media.file_id
        await query.answer()
        await query.edit_message_text(ASK_CUSTOM)
        return

    seconds = parse_seconds(choice)
    if seconds is None:  # not one of our buttons
        await query.answer()
        return
    if not start_job(update, context, media.file_id, seconds, query.message):
        await query.answer(BUSY, show_alert=True)
        return
    await query.answer()


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    file_id = context.user_data.get("custom_file_id")
    if file_id is None:
        await message.reply_text(HINT)
        return
    seconds = parse_seconds(message.text)
    if seconds is None:
        await message.reply_text(BAD_CUSTOM)
        return
    if update.effective_user.id in context.bot_data["busy"]:
        await message.reply_text(BUSY)
        return
    del context.user_data["custom_file_id"]
    status = await message.reply_text("Starting…")
    start_job(update, context, file_id, seconds, status)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Could not handle an update", exc_info=context.error)


# -- Cutting jobs ---------------------------------------------------------------
def start_job(update: Update, context: ContextTypes.DEFAULT_TYPE, file_id, limit, status) -> bool:
    """Start cutting in the background; False if this user already has a job."""
    user_id = update.effective_user.id
    busy = context.bot_data["busy"]
    if user_id in busy:
        return False
    busy.add(user_id)
    context.application.create_task(
        run_job(context.bot, context.bot_data, user_id, update.effective_chat.id,
                file_id, limit, status),
        update=update,
    )
    return True


async def run_job(bot, state, user_id, chat_id, file_id, limit, status) -> None:
    async def say(text: str) -> None:
        try:
            await status.edit_text(text)
        except TelegramError as err:  # e.g. the user deleted the status message
            log.info("Could not update the status message: %s", err)

    try:
        if state["slots"].locked():
            await say(QUEUED)
        async with state["slots"]:
            await process_video(bot, chat_id, file_id, limit, say)
    except CutError as err:
        log.warning("Cutting failed: %s", err)
        await say(FAILED)
    except Exception:
        log.exception("Job failed")
        await say(FAILED)
    finally:
        state["busy"].discard(user_id)


async def process_video(bot, chat_id, file_id, limit, say) -> None:
    """Download the video, cut it, and send the parts back in order."""
    with tempfile.TemporaryDirectory(prefix="videocutter-") as workdir:
        source = Path(workdir) / "source"
        await say("Downloading…")
        try:
            remote = await bot.get_file(file_id)
        except BadRequest as err:
            if "too big" in str(err).lower():
                await say(TOO_BIG)
                return
            raise
        await remote.download_to_drive(source, read_timeout=60)

        info = await probe(source)
        if info.duration > MAX_SOURCE_SECONDS:
            await say(TOO_LONG)
            return
        if info.duration <= limit:
            await say(
                f"This video is {info.duration:.0f} seconds long, so it already fits "
                f"{limit} seconds. Nothing to cut."
            )
            return
        parts = plan_parts(info.duration, limit)
        total = len(parts)
        if total > MAX_PARTS:
            await say(
                f"That would make {total} parts, and I send at most {MAX_PARTS}. "
                "Please choose a longer part length."
            )
            return

        for number, (start, length) in enumerate(parts, 1):
            await say(f"Cutting part {number} of {total}…")
            part = Path(workdir) / f"part-{number}-of-{total}.mp4"
            await cut_part(source, part, start, length)
            if part.stat().st_size > MAX_OUTPUT_BYTES:
                raise CutError(f"part {number} is too large to send")
            await send_part(bot, chat_id, part, await probe(part), f"Part {number}/{total}")
            part.unlink()
        await say(f"Done: {total} parts, each within {limit} seconds.")


async def send_part(bot, chat_id, path: Path, info: VideoInfo, caption: str) -> None:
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
                    filename=path.name,
                )
            return
        except RetryAfter as err:
            if attempt == 2:
                raise
            await asyncio.sleep(_seconds(err.retry_after) + 1)


# -- Wiring ---------------------------------------------------------------------
def build_application(token: str, request=None) -> Application:
    """Create the bot. `request` swaps the HTTP transport (used by the tests)."""
    builder = ApplicationBuilder().token(token)
    if request is None:
        builder = builder.read_timeout(30).write_timeout(30).media_write_timeout(300)
    else:
        builder = builder.request(request)
    app = builder.build()

    app.bot_data["busy"] = set()  # ids of users with a job running
    app.bot_data["slots"] = asyncio.Semaphore(MAX_JOBS)

    private = filters.UpdateType.MESSAGE & filters.ChatType.PRIVATE
    app.add_handler(CommandHandler(["start", "help"], show_help))
    app.add_handler(MessageHandler(private & (filters.VIDEO | filters.Document.VIDEO), on_video))
    app.add_handler(CallbackQueryHandler(on_choice, pattern=r"^cut:"))
    app.add_handler(MessageHandler(private & filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(MessageHandler(private & ~filters.COMMAND, show_hint))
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

    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
    )
    # httpx logs every request URL at INFO, and those URLs contain the bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        build_application(token).run_polling(
            allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY]
        )
    except InvalidToken:
        raise SystemExit(
            "Telegram rejected BOT_TOKEN. Check the token in .env against @BotFather."
        ) from None


if __name__ == "__main__":
    main()
