"""Telegram bot: send a video, pick a part length, get status-sized parts back."""

import asyncio
import datetime as dtm
import logging
import os
import re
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
    PersistenceInput,
    PicklePersistence,
    filters,
)

from config import (
    DEFAULT_LANGUAGE,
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
from messages import LANGUAGES, button_label, text

# python-telegram-bot is moving durations from numbers to timedelta; opt in to
# the new form now so the library does not warn on every video.
os.environ.setdefault("PTB_TIMEDELTA", "1")

log = logging.getLogger("videocutterbot")

# Each user's chosen language is kept here so it survives a restart.
STATE_FILE = Path(__file__).with_name("data") / "state.pickle"

# A typed part length: a whole number, optionally followed by a word for seconds.
_LENGTH = re.compile(r"(\d+)\s*(\D*)")
_SECOND_WORDS = {
    "", "s", "sec", "secs", "second", "seconds", "seconde", "secondes",
    "с", "сек", "секунд", "секунда", "секунды",
    "ث", "ثانية", "ثواني", "ثوان",
}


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


async def on_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    code = query.data.removeprefix("lang:")
    await query.answer()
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
        await query.answer(tr(lang, "gone"), show_alert=True)
        return

    choice = query.data.removeprefix("cut:")
    if choice == "custom":
        context.user_data["custom_file_id"] = media.file_id
        await query.answer()
        await query.edit_message_text(tr(lang, "ask_custom"))
        return

    seconds = parse_seconds(choice)
    if seconds is None:  # not one of our buttons
        await query.answer()
        return
    if not start_job(update, context, media.file_id, seconds, query.message):
        await query.answer(tr(lang, "busy"), show_alert=True)
        return
    await query.answer()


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
    busy = context.bot_data["busy"]
    if user_id in busy:
        return False
    busy.add(user_id)
    context.application.create_task(
        run_job(context.bot, context.bot_data, user_id, update.effective_chat.id,
                file_id, limit, status, language_of(context)),
        update=update,
    )
    return True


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
            await process_video(bot, chat_id, file_id, limit, lang, say)
    except CutError as err:
        log.warning("Cutting failed: %s", err)
        await say("failed")
    except Exception:
        log.exception("Job failed")
        await say("failed")
    finally:
        state["busy"].discard(user_id)


async def process_video(bot, chat_id, file_id, limit, lang, say) -> None:
    """Download the video, cut it, and send the parts back in order."""
    with tempfile.TemporaryDirectory(prefix="videocutter-") as workdir:
        source = Path(workdir) / "source"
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
        if info.duration <= limit:
            await say("already_fits", duration=round(info.duration), limit=limit)
            return
        parts = plan_parts(info.duration, limit)
        total = len(parts)
        if total > MAX_PARTS:
            await say("too_many_parts", total=total)
            return

        for number, (start, length) in enumerate(parts, 1):
            await say("cutting", number=number, total=total)
            part = Path(workdir) / f"part-{number}-of-{total}.mp4"
            await cut_part(source, part, start, length)
            if part.stat().st_size > MAX_OUTPUT_BYTES:
                raise CutError(f"part {number} is too large to send")
            caption = tr(lang, "caption", number=number, total=total)
            await send_part(bot, chat_id, part, await probe(part), caption)
            part.unlink()
        await say("done", total=total, limit=limit)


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
def build_application(token: str, request=None, state_file=None) -> Application:
    """Create the bot.

    `request` swaps the HTTP transport (used by the tests). `state_file` is
    where language choices are saved; without it they last until a restart.
    """
    builder = ApplicationBuilder().token(token)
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
    app.bot_data["slots"] = asyncio.Semaphore(MAX_JOBS)

    private = filters.UpdateType.MESSAGE & filters.ChatType.PRIVATE
    app.add_handler(CommandHandler(["start", "help", "language", "lang"], show_help))
    app.add_handler(MessageHandler(private & (filters.VIDEO | filters.Document.VIDEO), on_video))
    app.add_handler(CallbackQueryHandler(on_language, pattern=r"^lang:"))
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
