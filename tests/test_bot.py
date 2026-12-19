"""The bot's whole conversation, run against a fake Telegram server."""

import asyncio
import shutil
import tempfile
from pathlib import Path

import pytest
from telegram.error import InvalidToken

import bot
from bot import check_upload, parse_seconds
from fake_telegram import (
    FakeTelegram,
    button_press,
    deliver,
    document_message,
    file_too_big,
    jobs_finished,
    running_bot,
    text_message,
    too_many_requests,
    video_message,
)
from media import duration_of, make_clip

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are required",
)

MB = 1024 * 1024


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """A 10-second 640x360 clip with sound."""
    return make_clip(tmp_path_factory.mktemp("bot") / "clip.mp4")


def converse(telegram, *updates):
    """Deliver the updates in order, then wait for any cutting job to end."""

    async def scenario():
        async with running_bot(telegram) as app:
            for update in updates:
                await deliver(app, update)
            await jobs_finished(app)
            return set(app.bot_data["busy"])

    return asyncio.run(scenario())


def save_videos(telegram, folder):
    paths = []
    for number, content in enumerate(telegram.videos, 1):
        path = folder / f"sent{number}.mp4"
        path.write_bytes(content)
        paths.append(path)
    return paths


# -- Small pure helpers ---------------------------------------------------------
@pytest.mark.parametrize("text, seconds", [("45", 45), (" 45 ", 45), ("45s", 45), ("45 sec", 45),
                                           ("5", 5), ("600", 600), ("٤٥", 45)])
def test_part_length_is_read_from_what_the_user_typed(text, seconds):
    assert parse_seconds(text) == seconds


@pytest.mark.parametrize("text", ["", "abc", "4", "601", "-30", "1.5", "45 minutes", "9" * 30])
def test_unusable_part_length_is_rejected(text):
    assert parse_seconds(text) is None


def test_upload_within_limits_has_no_problem():
    assert check_upload(file_size=19 * MB, duration=14 * 60) is None


def test_upload_of_unknown_size_and_duration_is_allowed_through():
    assert check_upload(file_size=None, duration=None) is None


def test_upload_over_20_mb_is_a_problem_naming_the_limit():
    assert "20 MB" in check_upload(file_size=21 * MB, duration=60)


def test_upload_over_15_minutes_is_a_problem_naming_the_limit():
    assert "15 minutes" in check_upload(file_size=5 * MB, duration=16 * 60)


# -- Conversation ---------------------------------------------------------------
def test_start_explains_how_to_use_the_bot():
    telegram = FakeTelegram()

    converse(telegram, text_message("/start"))

    assert "Send me a video" in telegram.texts()[0]


def test_a_video_is_answered_with_the_part_length_buttons():
    telegram = FakeTelegram()

    converse(telegram, video_message(message_id=10))

    reply = telegram.sent("sendMessage")[0]
    buttons = [b for row in reply["reply_markup"]["inline_keyboard"] for b in row]
    assert [b["callback_data"] for b in buttons] == [
        "cut:30", "cut:60", "cut:90", "cut:120", "cut:custom",
    ]
    assert "WhatsApp" in buttons[2]["text"]
    assert reply["reply_parameters"]["message_id"] == 10


def test_a_video_sent_as_a_file_gets_the_buttons_too():
    telegram = FakeTelegram()

    converse(telegram, document_message(mime_type="video/quicktime"))

    assert "reply_markup" in telegram.sent("sendMessage")[0]


def test_a_video_over_20_mb_is_refused_without_buttons():
    telegram = FakeTelegram()

    converse(telegram, video_message(size=21 * MB))

    reply = telegram.sent("sendMessage")[0]
    assert "20 MB" in reply["text"]
    assert "reply_markup" not in reply


def test_a_video_over_15_minutes_is_refused_without_buttons():
    telegram = FakeTelegram()

    converse(telegram, video_message(duration=16 * 60))

    reply = telegram.sent("sendMessage")[0]
    assert "15 minutes" in reply["text"]
    assert "reply_markup" not in reply


def test_choosing_a_length_sends_back_numbered_parts_that_fit_it(clip, tmp_path):
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    uploads = telegram.sent("sendVideo")
    assert [u["caption"] for u in uploads] == ["Part 1/3", "Part 2/3", "Part 3/3"]
    assert all(u["chat_id"] == 5 and u["supports_streaming"] for u in uploads)
    assert all((u["width"], u["height"]) == (640, 360) for u in uploads)
    durations = [duration_of(path) for path in save_videos(telegram, tmp_path)]
    assert all(d <= 5 for d in durations)
    assert sum(durations) == pytest.approx(10.0, abs=0.3)
    assert "Done" in telegram.texts()[-1]


def test_a_video_that_already_fits_is_not_cut(clip):
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:30", on=video))

    assert telegram.sent("sendVideo") == []
    assert "already fits" in telegram.texts()[-1]


def test_custom_length_is_asked_for_then_used(clip):
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(
        telegram,
        video,
        button_press("cut:custom", on=video),
        text_message("soon"),
        text_message("5"),
    )

    texts = telegram.texts()
    assert "seconds" in texts[1]             # asked for the length
    assert "between 5 and 600" in texts[2]   # "soon" was not a length
    assert len(telegram.sent("sendVideo")) == 3


def test_text_with_no_video_waiting_gets_a_hint():
    telegram = FakeTelegram()

    converse(telegram, text_message("hello"))

    assert "Send me a video" in telegram.texts()[0]


def test_button_under_a_deleted_video_asks_to_send_it_again():
    telegram = FakeTelegram()

    converse(telegram, button_press("cut:60", on=None))

    answer = telegram.sent("answerCallbackQuery")[0]
    assert "send it again" in answer["text"] and answer["show_alert"]
    assert telegram.sent("getFile") == []


def test_a_forged_button_value_starts_nothing(clip):
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:999999", on=video), button_press("cut:x", on=video))

    assert telegram.sent("getFile") == []
    assert telegram.sent("sendVideo") == []


def test_a_second_request_while_cutting_is_turned_away(clip):
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video), button_press("cut:5", on=video))

    alerts = [a for a in telegram.sent("answerCallbackQuery") if a.get("text")]
    assert len(alerts) == 1 and "still working" in alerts[0]["text"]
    assert len(telegram.sent("sendVideo")) == 3  # one job's worth, not two


def test_flood_control_is_waited_out_and_the_part_still_arrives(clip):
    telegram = FakeTelegram(files={"clip": clip})
    telegram.failures["sendVideo"] = [too_many_requests(retry_after=1)]
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    captions = [u["caption"] for u in telegram.sent("sendVideo")]
    assert captions == ["Part 1/3", "Part 1/3", "Part 2/3", "Part 3/3"]  # first try was refused
    assert len(telegram.videos) == 3


def test_a_broken_video_gets_an_apology_and_frees_the_user(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"\x00" * 4096)
    telegram = FakeTelegram(files={"clip": broken})
    video = video_message("clip")

    still_busy = converse(telegram, video, button_press("cut:60", on=video))

    assert "Sorry" in telegram.texts()[-1]
    assert telegram.sent("sendVideo") == []
    assert still_busy == set()


def test_telegram_refusing_the_download_as_too_big_is_explained(clip):
    telegram = FakeTelegram(files={"clip": clip})
    telegram.failures["getFile"] = [file_too_big()]
    video = video_message("clip", size=None)  # Telegram did not say how big it is

    converse(telegram, video, button_press("cut:60", on=video))

    assert "20 MB" in telegram.texts()[-1]
    assert telegram.sent("sendVideo") == []


def test_a_cut_needing_too_many_parts_is_refused(clip, monkeypatch):
    monkeypatch.setattr(bot, "MAX_PARTS", 2)
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    assert "longer part length" in telegram.texts()[-1]
    assert telegram.sent("sendVideo") == []


def test_a_downloaded_video_longer_than_15_minutes_is_refused(clip, monkeypatch):
    monkeypatch.setattr(bot, "MAX_SOURCE_SECONDS", 8)  # the clip is 10 s
    telegram = FakeTelegram(files={"clip": clip})
    document = document_message("clip")  # a file carries no duration up front

    converse(telegram, document, button_press("cut:5", on=document))

    assert "too long" in telegram.texts()[-1]
    assert telegram.sent("sendVideo") == []


def test_a_message_that_is_not_a_video_gets_a_hint():
    telegram = FakeTelegram()
    photo = {"file_id": "p", "file_unique_id": "u-p", "width": 90, "height": 90}

    converse(telegram, {"update_id": 9001, "message": {
        "message_id": 30, "date": 1_800_000_000, "chat": {"id": 5, "type": "private"},
        "from": {"id": 5, "is_bot": False, "first_name": "Tester"}, "photo": [photo]}})

    assert "Send me a video" in telegram.texts()[0]


def test_a_video_posted_in_a_group_is_left_alone():
    telegram = FakeTelegram()
    update = video_message()
    update["message"]["chat"] = {"id": -100, "type": "supergroup", "title": "Friends"}

    converse(telegram, update)

    assert telegram.calls == [("getMe", {})]


# -- Startup --------------------------------------------------------------------
def refuse_to_start(*_args, **_kwargs):
    raise AssertionError("the bot must not start")


def test_starting_without_a_token_exits_with_instructions(monkeypatch):
    monkeypatch.setattr(bot, "load_dotenv", lambda *args: None)
    monkeypatch.setattr(bot, "build_application", refuse_to_start)
    monkeypatch.delenv("BOT_TOKEN", raising=False)

    with pytest.raises(SystemExit, match="BOT_TOKEN"):
        bot.main()


def test_only_the_env_file_next_to_the_bot_is_read(monkeypatch):
    read = []
    monkeypatch.setattr(bot, "load_dotenv", lambda *args: read.append(args))
    monkeypatch.setattr(bot, "build_application", refuse_to_start)
    monkeypatch.delenv("BOT_TOKEN", raising=False)

    with pytest.raises(SystemExit):
        bot.main()

    assert read == [(Path(bot.__file__).with_name(".env"),)]


def test_starting_without_ffmpeg_exits_naming_the_missing_tool(monkeypatch):
    monkeypatch.setattr(bot, "load_dotenv", lambda *args: None)
    monkeypatch.setattr(bot, "build_application", refuse_to_start)
    monkeypatch.setenv("BOT_TOKEN", "123456:TEST-TOKEN")
    monkeypatch.setattr(bot.shutil, "which", lambda tool: None)

    with pytest.raises(SystemExit, match="ffmpeg"):
        bot.main()


def test_a_token_telegram_rejects_exits_with_a_clear_message(monkeypatch):
    class RejectedByTelegram:
        def run_polling(self, **_kwargs):
            raise InvalidToken("The token was rejected by the server.")

    monkeypatch.setattr(bot, "load_dotenv", lambda *args: None)
    monkeypatch.setattr(bot, "build_application", lambda token: RejectedByTelegram())
    monkeypatch.setenv("BOT_TOKEN", "123456:WRONG-TOKEN")

    with pytest.raises(SystemExit, match="Telegram rejected BOT_TOKEN"):
        bot.main()


def test_working_files_are_deleted_when_the_job_ends(clip, tmp_path, monkeypatch):
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(workdir))
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    assert len(telegram.videos) == 3
    assert list(workdir.iterdir()) == []
