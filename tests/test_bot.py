"""The bot's whole conversation, run against a fake Telegram server."""

import asyncio
import logging
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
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
    not_modified,
    query_too_old,
    running_bot,
    text_message,
    too_many_requests,
    video_message,
)
from media import duration_of, make_clip
from messages import LANGUAGES

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are required",
)

MB = 1024 * 1024
CODES = ["ar", "ru", "kk", "ky", "fr", "en"]


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """A 10-second 640x360 clip with sound."""
    return make_clip(tmp_path_factory.mktemp("bot") / "clip.mp4")


def converse(telegram, *updates, state_file=None):
    """Deliver the updates in order, then wait for any cutting job to end."""

    async def scenario():
        async with running_bot(telegram, state_file) as app:
            for update in updates:
                await deliver(app, update)
            await jobs_finished(app)
            return set(app.bot_data["busy"])

    return asyncio.run(scenario())


def said(key, lang="ar", **values):
    """The catalog's wording of a message; Arabic unless a language is given."""
    return bot.tr(lang, key, **values)


def buttons_of(message):
    return [button for row in message["reply_markup"]["inline_keyboard"] for button in row]


def save_videos(telegram, folder):
    paths = []
    for number, content in enumerate(telegram.videos, 1):
        path = folder / f"sent{number}.mp4"
        path.write_bytes(content)
        paths.append(path)
    return paths


# -- Small pure helpers ---------------------------------------------------------
@pytest.mark.parametrize("text, seconds", [
    ("45", 45), (" 45 ", 45), ("45s", 45), ("45 sec", 45), ("5", 5), ("600", 600),
    ("٤٥", 45), ("45 ثانية", 45), ("٤٥ ث", 45), ("45 с", 45), ("45 сек.", 45),
    ("45 секунд", 45), ("45 secondes", 45),
])
def test_part_length_is_read_from_what_the_user_typed(text, seconds):
    assert parse_seconds(text) == seconds


@pytest.mark.parametrize("text", ["", "abc", "4", "601", "-30", "1.5", "45 minutes", "45 мин",
                                  "45 دقيقة", "9" * 30])
def test_unusable_part_length_is_rejected(text):
    assert parse_seconds(text) is None


def test_upload_within_limits_has_no_problem():
    assert check_upload(file_size=19 * MB, duration=14 * 60) is None


def test_upload_of_unknown_size_and_duration_is_allowed_through():
    assert check_upload(file_size=None, duration=None) is None


def test_upload_over_20_mb_is_too_big():
    assert check_upload(file_size=21 * MB, duration=60) == "too_big"


def test_upload_over_15_minutes_is_too_long():
    assert check_upload(file_size=5 * MB, duration=16 * 60) == "too_long"


def test_messages_state_the_bots_real_limits():
    assert "20 MB" in said("too_big", "en")
    assert "15 minutes" in said("too_long", "en")
    assert "between 5 and 600" in said("ask_custom", "en")
    assert "20 MB and 15 minutes" in said("help", "en")


# -- Language -------------------------------------------------------------------
def test_the_bot_starts_in_arabic_and_offers_the_six_languages():
    telegram = FakeTelegram()

    converse(telegram, text_message("/start"))

    welcome = telegram.sent("sendMessage")[0]
    assert welcome["text"] == said("help", "ar")
    assert welcome["text"].startswith("أرسل لي مقطع فيديو")
    assert [b["callback_data"] for b in buttons_of(welcome)] == [f"lang:{code}" for code in CODES]
    assert [b["text"] for b in buttons_of(welcome)] == list(LANGUAGES.values())


@pytest.mark.parametrize("command", ["/help", "/language"])
def test_help_and_language_commands_show_the_same_welcome(command):
    telegram = FakeTelegram()

    converse(telegram, text_message(command))

    welcome = telegram.sent("sendMessage")[0]
    assert welcome["text"] == said("help", "ar")
    assert len(buttons_of(welcome)) == 6


def test_tapping_a_language_rewrites_the_welcome_in_it_and_keeps_the_buttons():
    telegram = FakeTelegram()

    converse(telegram, text_message("/start"), button_press("lang:en"))

    rewritten = telegram.sent("editMessageText")[0]
    assert rewritten["text"].startswith("Send me a video and choose how long each part should be.")
    assert len(buttons_of(rewritten)) == 6


def test_after_choosing_english_the_part_length_buttons_are_english(clip):
    telegram = FakeTelegram()

    converse(telegram, button_press("lang:en"), video_message())

    question = telegram.sent("sendMessage")[0]
    assert question["text"] == "How long should each part be?"
    assert [b["text"] for b in buttons_of(question)] == [
        "30s", "60s – Instagram / Snapchat", "90s – WhatsApp", "120s – Facebook", "Custom length",
    ]


@pytest.mark.parametrize("code", CODES)
def test_progress_and_parts_come_in_the_chosen_language(code, clip):
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, button_press(f"lang:{code}"), video, button_press("cut:5", on=video))

    assert [u["caption"] for u in telegram.sent("sendVideo")] == [
        said("caption", code, number=number, total=3) for number in (1, 2, 3)
    ]
    texts = telegram.texts()
    assert said("ask_length", code) in texts
    assert said("downloading", code) in texts
    assert said("cutting", code, percent=0) in texts
    assert said("sending", code, number=2, total=3) in texts
    assert texts[-1] == said("done", code, total=3, limit=5)


def test_an_unknown_language_button_changes_nothing():
    telegram = FakeTelegram()

    converse(telegram, button_press("lang:de"), text_message("/start"))

    assert telegram.sent("editMessageText") == []
    assert telegram.sent("sendMessage")[0]["text"] == said("help", "ar")


def test_tapping_the_language_already_shown_is_harmless(caplog):
    telegram = FakeTelegram()
    telegram.failures["editMessageText"] = [not_modified()]

    with caplog.at_level(logging.ERROR):
        converse(telegram, button_press("lang:ar"), text_message("/start"))

    assert caplog.records == []
    assert telegram.sent("sendMessage")[0]["text"] == said("help", "ar")


# -- Buttons pressed while the bot was not running ------------------------------
def test_a_language_button_pressed_while_the_bot_was_off_still_changes_the_language(caplog):
    telegram = FakeTelegram()
    telegram.failures["answerCallbackQuery"] = [query_too_old()]

    with caplog.at_level(logging.ERROR):
        converse(telegram, button_press("lang:en"), text_message("hello"))

    assert telegram.texts() == [said("help", "en"), said("hint", "en")]
    assert caplog.records == []


def test_a_length_button_pressed_while_the_bot_was_off_still_cuts_the_video(clip, caplog):
    telegram = FakeTelegram(files={"clip": clip})
    telegram.failures["answerCallbackQuery"] = [query_too_old()]
    video = video_message("clip")

    with caplog.at_level(logging.ERROR):
        converse(telegram, video, button_press("cut:5", on=video))

    assert len(telegram.sent("sendVideo")) == 3
    assert caplog.records == []


def test_a_warning_that_can_no_longer_pop_up_is_sent_as_a_message_instead():
    telegram = FakeTelegram()
    telegram.failures["answerCallbackQuery"] = [query_too_old()]

    converse(telegram, button_press("cut:60"))  # the video above the buttons is gone

    assert telegram.texts() == [said("gone")]
    assert telegram.sent("sendMessage")[0]["chat_id"] == 5


def test_the_default_language_is_set_in_one_place(monkeypatch):
    monkeypatch.setattr(bot, "DEFAULT_LANGUAGE", "fr")
    telegram = FakeTelegram()

    converse(telegram, text_message("/start"))

    assert telegram.sent("sendMessage")[0]["text"] == said("help", "fr")


def test_a_language_choice_survives_a_restart(tmp_path):
    state_file = tmp_path / "state.pickle"
    converse(FakeTelegram(), button_press("lang:ru"), state_file=state_file)
    after_restart = FakeTelegram()

    converse(after_restart, text_message("/start"), state_file=state_file)

    assert after_restart.sent("sendMessage")[0]["text"] == said("help", "ru")


def test_one_users_language_does_not_change_anothers():
    telegram = FakeTelegram()
    stranger = text_message("/start")
    stranger["message"]["from"] = {"id": 77, "is_bot": False, "first_name": "Other"}
    stranger["message"]["chat"] = {"id": 77, "type": "private"}

    converse(telegram, button_press("lang:en"), stranger)

    assert telegram.sent("sendMessage")[0]["text"] == said("help", "ar")


# -- Conversation (in the default language) -------------------------------------
def test_a_video_is_answered_with_the_part_length_buttons():
    telegram = FakeTelegram()

    converse(telegram, video_message(message_id=10))

    reply = telegram.sent("sendMessage")[0]
    assert reply["text"] == said("ask_length")
    assert [b["callback_data"] for b in buttons_of(reply)] == [
        "cut:30", "cut:60", "cut:90", "cut:120", "cut:custom",
    ]
    assert buttons_of(reply)[2]["text"] == "90 ثانية – واتساب"
    assert buttons_of(reply)[4]["text"] == said("custom_button")
    assert reply["reply_parameters"]["message_id"] == 10


def test_a_video_sent_as_a_file_gets_the_buttons_too():
    telegram = FakeTelegram()

    converse(telegram, document_message(mime_type="video/quicktime"))

    assert "reply_markup" in telegram.sent("sendMessage")[0]


def test_a_video_over_20_mb_is_refused_without_buttons():
    telegram = FakeTelegram()

    converse(telegram, video_message(size=21 * MB))

    reply = telegram.sent("sendMessage")[0]
    assert reply["text"] == said("too_big")
    assert "reply_markup" not in reply


def test_a_video_over_15_minutes_is_refused_without_buttons():
    telegram = FakeTelegram()

    converse(telegram, video_message(duration=16 * 60))

    reply = telegram.sent("sendMessage")[0]
    assert reply["text"] == said("too_long")
    assert "reply_markup" not in reply


def test_choosing_a_length_sends_back_numbered_parts_that_fit_it(clip, tmp_path):
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    uploads = telegram.sent("sendVideo")
    assert [u["caption"] for u in uploads] == ["الجزء 1 من 3", "الجزء 2 من 3", "الجزء 3 من 3"]
    assert all(u["chat_id"] == 5 and u["supports_streaming"] for u in uploads)
    assert all((u["width"], u["height"]) == (640, 360) for u in uploads)
    durations = [duration_of(path) for path in save_videos(telegram, tmp_path)]
    assert all(d <= 5 for d in durations)
    assert sum(durations) == pytest.approx(10.0, abs=0.3)
    assert telegram.texts()[-1] == said("done", total=3, limit=5)


def test_a_video_that_already_fits_is_not_cut(clip):
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:30", on=video))

    assert telegram.sent("sendVideo") == []
    assert telegram.texts()[-1] == said("already_fits", duration=10, limit=30)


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
    assert texts[1] == said("ask_custom")
    assert texts[2] == said("bad_custom")  # "soon" was not a length
    assert len(telegram.sent("sendVideo")) == 3


def test_text_with_no_video_waiting_gets_a_hint():
    telegram = FakeTelegram()

    converse(telegram, text_message("hello"))

    assert telegram.texts()[0] == said("hint")


def test_button_under_a_deleted_video_asks_to_send_it_again():
    telegram = FakeTelegram()

    converse(telegram, button_press("cut:60", on=None))

    answer = telegram.sent("answerCallbackQuery")[0]
    assert answer["text"] == said("gone") and answer["show_alert"]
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
    assert len(alerts) == 1 and alerts[0]["text"] == said("busy")
    assert len(telegram.sent("sendVideo")) == 3  # one job's worth, not two


def test_flood_control_is_waited_out_and_the_part_still_arrives(clip):
    telegram = FakeTelegram(files={"clip": clip})
    telegram.failures["sendVideo"] = [too_many_requests(retry_after=1)]
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    numbers = [u["caption"] for u in telegram.sent("sendVideo")]
    first = said("caption", number=1, total=3)
    assert numbers == [first, first, said("caption", number=2, total=3),
                       said("caption", number=3, total=3)]  # the first try was refused
    assert len(telegram.videos) == 3


def test_a_broken_video_gets_an_apology(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"\x00" * 4096)
    telegram = FakeTelegram(files={"clip": broken})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:60", on=video))  # returns once the user is free

    assert telegram.texts()[-1] == said("failed")
    assert telegram.sent("sendVideo") == []


def test_telegram_refusing_the_download_as_too_big_is_explained(clip):
    telegram = FakeTelegram(files={"clip": clip})
    telegram.failures["getFile"] = [file_too_big()]
    video = video_message("clip", size=None)  # Telegram did not say how big it is

    converse(telegram, video, button_press("cut:60", on=video))

    assert telegram.texts()[-1] == said("too_big")
    assert telegram.sent("sendVideo") == []


def test_a_cut_needing_too_many_parts_is_refused(clip, monkeypatch):
    monkeypatch.setattr(bot, "MAX_PARTS", 2)
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    assert telegram.texts()[-1] == said("too_many_parts", total=3)
    assert "2" in telegram.texts()[-1]
    assert telegram.sent("sendVideo") == []


def test_a_downloaded_video_longer_than_the_limit_is_refused(clip, monkeypatch):
    monkeypatch.setattr(bot, "MAX_SOURCE_SECONDS", 8)  # the clip is 10 s
    telegram = FakeTelegram(files={"clip": clip})
    document = document_message("clip")  # a file carries no duration up front

    converse(telegram, document, button_press("cut:5", on=document))

    assert telegram.texts()[-1] == said("too_long")
    assert telegram.sent("sendVideo") == []


def test_a_message_that_is_not_a_video_gets_a_hint():
    telegram = FakeTelegram()
    photo = {"file_id": "p", "file_unique_id": "u-p", "width": 90, "height": 90}

    converse(telegram, {"update_id": 9001, "message": {
        "message_id": 30, "date": 1_800_000_000, "chat": {"id": 5, "type": "private"},
        "from": {"id": 5, "is_bot": False, "first_name": "Tester"}, "photo": [photo]}})

    assert telegram.texts()[0] == said("hint")


def test_a_command_the_bot_does_not_know_gets_a_hint():
    telegram = FakeTelegram()

    converse(telegram, text_message("/cancel"))

    assert telegram.texts()[0] == said("hint")


@pytest.mark.parametrize("make_update", [video_message, lambda: text_message("/start")])
def test_videos_and_commands_in_a_group_are_left_alone(make_update):
    telegram = FakeTelegram()
    update = make_update()
    update["message"]["chat"] = {"id": -100, "type": "supergroup", "title": "Friends"}

    converse(telegram, update)

    assert telegram.calls == [("getMe", {})]


def test_the_percentage_done_is_shown_while_cutting(clip, monkeypatch):
    monkeypatch.setattr(bot, "PROGRESS_SECONDS", 0)  # show every update, not one per few seconds
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    shown = [said("cutting", percent=percent) for percent in range(1, 100)]
    assert any(line in shown for line in telegram.texts())


def test_every_part_is_checked_against_the_limit_before_anything_is_sent(clip, monkeypatch):
    # A plan that breaks the limit must never reach the user as "done".
    monkeypatch.setattr(bot, "plan_parts", lambda duration, limit: [(0.0, 6.0), (6.0, 4.0)])
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    assert telegram.sent("sendVideo") == []
    assert telegram.texts()[-1] == said("failed")


def test_a_video_with_an_enormous_picture_is_refused(clip, monkeypatch):
    monkeypatch.setattr(bot, "MAX_PIXELS", 640 * 360 - 1)  # the clip is 640x360
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    assert telegram.sent("sendVideo") == []
    assert telegram.texts()[-1] == said("unsupported")


def test_a_job_that_takes_too_long_is_stopped_with_an_apology(clip, monkeypatch):
    monkeypatch.setattr(bot, "JOB_TIMEOUT", 0.2)
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    assert telegram.sent("sendVideo") == []
    assert telegram.texts()[-1] == said("failed")


def test_a_newer_video_cancels_a_custom_length_still_waiting_for_an_older_one(clip):
    telegram = FakeTelegram(files={"older": clip, "newer": clip})
    older = video_message("older", message_id=10)
    newer = video_message("newer", message_id=12)

    converse(
        telegram,
        older,
        button_press("cut:custom", on=older),
        newer,
        button_press("cut:5", on=newer, keyboard_message_id=13),
        text_message("6"),  # must not start a job on the older video
    )

    assert [call["file_id"] for call in telegram.sent("getFile")] == ["newer"]
    assert said("hint") in telegram.texts()
    assert len(telegram.sent("sendVideo")) == 3


def test_only_two_videos_are_cut_at_once_and_the_third_waits_its_turn(clip, monkeypatch):
    telegram = FakeTelegram(files={"clip": clip})
    running = peak = 0
    real_cut = bot.cut_parts

    async def counted(*args, **kwargs):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        try:
            return await real_cut(*args, **kwargs)
        finally:
            running -= 1

    monkeypatch.setattr(bot, "cut_parts", counted)
    updates = []
    for user in (5, 6, 7):
        video = video_message("clip", user=user)
        updates += [video, button_press("cut:5", on=video, user=user)]

    converse(telegram, *updates)

    assert peak == 2
    assert telegram.texts().count(said("queued")) == 1
    assert Counter(u["chat_id"] for u in telegram.sent("sendVideo")) == {5: 3, 6: 3, 7: 3}


def test_uploads_wait_long_enough_for_telegram_to_accept_a_big_part(clip):
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    waits = [t["read_timeout"] for method, t in telegram.timeouts if method == "sendVideo"]
    assert len(waits) == 3 and all(wait >= 120 for wait in waits)


def test_stopping_the_bot_ends_a_running_job_quickly_and_cleans_up(clip, tmp_path, monkeypatch):
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(workdir))
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    async def scenario():
        async with running_bot(telegram) as app:
            await deliver(app, video)
            await deliver(app, button_press("cut:5", on=video))
            async with asyncio.timeout(30):
                while said("cutting", percent=0) not in telegram.texts():
                    await asyncio.sleep(0.01)
            began = time.monotonic()
            await bot.cancel_jobs(app)
            return time.monotonic() - began, set(app.bot_data["busy"])

    took, still_busy = asyncio.run(scenario())

    assert took < 5
    assert still_busy == set()
    assert telegram.sent("sendVideo") == []
    assert telegram.texts()[-1] == said("failed")  # the user is told to send it again
    assert list(workdir.iterdir()) == []


# -- The bot's profile in Telegram: menu, description, picture ------------------
def publish(telegram):
    """What the bot does to its Telegram profile each time it starts."""

    async def scenario():
        async with running_bot(telegram) as app:
            await bot.publish_profile(app)

    asyncio.run(scenario())


def menu(lang):
    return [{"command": name, "description": said(f"cmd_{name}", lang)}
            for name in ("start", "help", "language")]


def changes(telegram):
    return [name for name, _ in telegram.calls if name.startswith("setMy")]


def test_the_menu_and_description_are_arabic_for_everyone_by_default():
    telegram = FakeTelegram()

    publish(telegram)

    assert telegram.profile["commands"][""] == menu("ar")
    assert telegram.profile["description"][""] == said("description", "ar")
    assert telegram.profile["about"][""] == said("about", "ar")
    assert "ar" not in telegram.profile["commands"]  # Arabic is the default, not an extra


@pytest.mark.parametrize("code", ["ru", "kk", "ky", "fr", "en"])
def test_people_whose_telegram_is_in_another_language_see_their_own_wording(code):
    telegram = FakeTelegram()

    publish(telegram)

    assert telegram.profile["commands"][code] == menu(code)
    assert telegram.profile["description"][code] == said("description", code)
    assert telegram.profile["about"][code] == said("about", code)


def test_a_profile_that_is_already_up_to_date_is_not_sent_again():
    telegram = FakeTelegram()
    publish(telegram)
    telegram.calls.clear()

    publish(telegram)

    assert changes(telegram) == []


def test_only_wording_that_changed_is_sent_again():
    telegram = FakeTelegram()
    publish(telegram)
    telegram.profile["description"]["fr"] = "old wording"
    telegram.calls.clear()

    publish(telegram)

    assert changes(telegram) == ["setMyDescription"]
    assert telegram.profile["description"]["fr"] == said("description", "fr")


def test_a_bot_without_a_picture_gets_the_scissors_picture():
    telegram = FakeTelegram()

    publish(telegram)

    assert telegram.pictures == [bot.PROFILE_PHOTO.read_bytes()]


def test_the_scissors_picture_is_a_square_jpeg():
    found = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height",
         "-of", "csv=p=0", str(bot.PROFILE_PHOTO)],
        check=True, capture_output=True, text=True,
    ).stdout.strip()

    assert found == "mjpeg,640,640"


def test_a_picture_the_bot_already_has_is_left_alone():
    telegram = FakeTelegram()
    telegram.pictures_already_set = 1

    publish(telegram)

    assert telegram.pictures == []


def test_the_bot_still_starts_when_telegram_refuses_a_profile_change(caplog):
    telegram = FakeTelegram()
    telegram.failures["getMyCommands"] = [too_many_requests()]

    with caplog.at_level(logging.WARNING, logger="videocutterbot"):
        publish(telegram)  # must not raise

    assert "profile" in caplog.text
    assert len(telegram.pictures) == 1  # the picture does not wait for the wording


def test_the_bot_still_starts_when_the_picture_file_is_missing(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(bot, "PROFILE_PHOTO", tmp_path / "missing.jpg")
    telegram = FakeTelegram()

    with caplog.at_level(logging.WARNING, logger="videocutterbot"):
        publish(telegram)  # must not raise

    assert telegram.pictures == []
    assert telegram.profile["commands"][""] == menu("ar")


def test_the_profile_is_published_each_time_the_bot_starts(monkeypatch):
    published = []

    async def remember(app):
        published.append(app)

    monkeypatch.setattr(bot, "publish_profile", remember)
    monkeypatch.setenv("HEALTH_PORT", "0")
    app = bot.build_application("123456:TEST-TOKEN", request=FakeTelegram())

    async def scenario():
        await app.post_init(app)
        await app.post_stop(app)

    asyncio.run(scenario())

    assert published == [app]


# -- Health check for hosting platforms (Coolify, Docker) ------------------------
async def get(port, path):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
    await writer.drain()
    answer = await reader.read()
    writer.close()
    return answer.split(b"\r\n", 1)[0].decode(), answer.rsplit(b"\r\n\r\n", 1)[-1]


def port_of(app):
    return app.bot_data["health"].sockets[0].getsockname()[1]


def test_health_endpoint_answers_ok_while_the_bot_runs(monkeypatch):
    monkeypatch.setenv("HEALTH_PORT", "0")

    async def scenario():
        async with running_bot(FakeTelegram()) as app:
            await bot.start_health_server(app)
            try:
                return await get(port_of(app), "/health"), await get(port_of(app), "/other")
            finally:
                await bot.stop_health_server(app)

    healthy, other = asyncio.run(scenario())

    assert healthy == ("HTTP/1.1 200 OK", b"ok\n")
    assert other[0] == "HTTP/1.1 404 Not Found"


def test_health_endpoint_reports_a_bot_that_is_not_running(monkeypatch):
    monkeypatch.setenv("HEALTH_PORT", "0")
    app = bot.build_application("123456:TEST-TOKEN", request=FakeTelegram())

    async def scenario():
        await bot.start_health_server(app)
        try:
            return await get(port_of(app), "/health")
        finally:
            await bot.stop_health_server(app)

    assert asyncio.run(scenario())[0] == "HTTP/1.1 503 Service Unavailable"


def test_stopping_the_bot_closes_the_health_endpoint(monkeypatch):
    monkeypatch.setenv("HEALTH_PORT", "0")
    app = bot.build_application("123456:TEST-TOKEN", request=FakeTelegram())

    async def scenario():
        await bot.start_health_server(app)
        port = port_of(app)
        await app.post_stop(app)
        with pytest.raises(OSError):
            await asyncio.open_connection("127.0.0.1", port)

    asyncio.run(scenario())


def test_working_folders_left_by_a_crash_are_removed_at_startup(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    leftover = tmp_path / "videocutter-abc123"
    leftover.mkdir()
    (leftover / "source").write_bytes(b"x" * 10)
    unrelated = tmp_path / "something-else"
    unrelated.mkdir()

    bot.sweep_workdirs()

    assert not leftover.exists()
    assert unrelated.exists()


def test_the_bot_token_never_reaches_the_log():
    token = "123456:SECRET-TOKEN"
    formatter = bot.RedactingFormatter("%(levelname)s %(message)s", token)
    try:
        raise InvalidToken(f"The token `{token}` was rejected by the server.")
    except InvalidToken:
        record = logging.LogRecord(
            "telegram.ext", logging.ERROR, __file__, 1, "request to bot%s failed", (token,),
            sys.exc_info(),
        )

    line = formatter.format(record)

    assert token not in line
    assert "request to bot" in line and "was rejected by the server" in line


def test_working_files_are_deleted_when_the_job_ends(clip, tmp_path, monkeypatch):
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(workdir))
    telegram = FakeTelegram(files={"clip": clip})
    video = video_message("clip")

    converse(telegram, video, button_press("cut:5", on=video))

    assert len(telegram.videos) == 3
    assert list(workdir.iterdir()) == []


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


def test_a_token_telegram_rejects_exits_with_a_clear_message(monkeypatch, tmp_path):
    class RejectedByTelegram:
        def run_polling(self, **_kwargs):
            raise InvalidToken("The token was rejected by the server.")

    monkeypatch.setattr(bot, "load_dotenv", lambda *args: None)
    monkeypatch.setattr(bot, "setup_logging", lambda token: None)
    monkeypatch.setattr(bot, "sweep_workdirs", lambda: None)
    monkeypatch.setattr(bot, "STATE_FILE", tmp_path / "data" / "state.pickle")
    monkeypatch.setattr(bot, "build_application", lambda token, **_kwargs: RejectedByTelegram())
    monkeypatch.setenv("BOT_TOKEN", "123456:WRONG-TOKEN")

    with pytest.raises(SystemExit, match="Telegram rejected BOT_TOKEN"):
        bot.main()


def test_starting_hides_the_token_from_logs_and_clears_old_working_folders(monkeypatch, tmp_path):
    prepared = []

    class Running:
        def run_polling(self, **_kwargs):
            prepared.append("polling")

    monkeypatch.setattr(bot, "load_dotenv", lambda *args: None)
    monkeypatch.setattr(bot, "setup_logging", lambda token: prepared.append(("logging", token)))
    monkeypatch.setattr(bot, "sweep_workdirs", lambda: prepared.append("sweep"))
    monkeypatch.setattr(bot, "STATE_FILE", tmp_path / "data" / "state.pickle")
    monkeypatch.setattr(bot, "build_application", lambda token, **_kwargs: Running())
    monkeypatch.setenv("BOT_TOKEN", "123456:TEST-TOKEN")

    bot.main()

    assert prepared == [("logging", "123456:TEST-TOKEN"), "sweep", "polling"]


def test_logging_setup_installs_the_token_hiding_formatter():
    root = logging.getLogger()
    before = list(root.handlers)
    level = root.level
    try:
        bot.setup_logging("123456:SECRET-TOKEN")
        added = [handler for handler in root.handlers if handler not in before]
        assert len(added) == 1
        assert isinstance(added[0].formatter, bot.RedactingFormatter)
        assert logging.getLogger("httpx").level == logging.WARNING  # its URLs hold the token
    finally:
        for handler in root.handlers[:]:
            if handler not in before:
                root.removeHandler(handler)
        root.setLevel(level)


def test_starting_keeps_language_choices_in_a_file_whose_folder_it_creates(monkeypatch, tmp_path):
    started = {}

    class Running:
        def run_polling(self, **_kwargs):
            started["polling"] = True

    def build(token, **kwargs):
        started.update(kwargs)
        return Running()

    monkeypatch.setattr(bot, "load_dotenv", lambda *args: None)
    monkeypatch.setattr(bot, "setup_logging", lambda token: None)
    monkeypatch.setattr(bot, "sweep_workdirs", lambda: None)
    monkeypatch.setattr(bot, "STATE_FILE", tmp_path / "data" / "state.pickle")
    monkeypatch.setattr(bot, "build_application", build)
    monkeypatch.setenv("BOT_TOKEN", "123456:TEST-TOKEN")

    bot.main()

    assert started == {"state_file": tmp_path / "data" / "state.pickle", "polling": True}
    assert (tmp_path / "data").is_dir()
