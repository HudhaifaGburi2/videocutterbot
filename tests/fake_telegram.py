"""An in-memory stand-in for api.telegram.org.

It replaces only the HTTP transport, so the real python-telegram-bot
application, filters and handlers run unchanged, without a network or token.
"""

import asyncio
import contextlib
import json
from pathlib import Path

from telegram import Update
from telegram.request import BaseRequest

from bot import build_application, cancel_jobs

CHAT = {"id": 5, "type": "private"}
BOT_USER = {"id": 999, "is_bot": True, "first_name": "Cutter", "username": "cutter_bot"}
DATE = 1_800_000_000


class FakeTelegram(BaseRequest):
    def __init__(self, files=None):
        self.files = dict(files or {})  # file_id -> Path served by getFile + download
        self.calls = []                 # (api method, parameters) in order
        self.videos = []                # bytes of every uploaded video, in order
        self.failures = {}              # api method -> [(http status, body dict), ...]
        self.timeouts = []              # (api method, timeouts the bot asked for)
        # The bot's profile, each kind keyed by language code ("" = everyone else).
        self.profile = {"commands": {}, "description": {}, "about": {}}
        self.pictures = []              # bytes of every uploaded profile picture, in order
        self.pictures_already_set = 0   # profile pictures the bot had before the test
        self._next_message_id = 100

    # -- BaseRequest interface -------------------------------------------------
    @property
    def read_timeout(self):
        return 5.0

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_request(self, url, method, request_data=None, **_timeouts):
        if "/file/bot" in url:
            file_id = Path(url).stem
            return 200, Path(self.files[file_id]).read_bytes()

        api_method = url.rsplit("/", 1)[-1]
        params = dict(request_data.parameters) if request_data else {}
        self.calls.append((api_method, params))
        self.timeouts.append((api_method, _timeouts))

        queued = self.failures.get(api_method)
        if queued:
            status, body = queued.pop(0)
            return status, json.dumps(body).encode()

        result = getattr(self, f"_{api_method}")(params, request_data)
        return 200, json.dumps({"ok": True, "result": result}).encode()

    # -- Bot API methods the bot uses ------------------------------------------
    def _message(self, params, **extra):
        self._next_message_id += 1
        return {
            "message_id": self._next_message_id,
            "date": DATE,
            "chat": {"id": params.get("chat_id", CHAT["id"]), "type": "private"},
            "from": BOT_USER,
            **extra,
        }

    def _getMe(self, params, _data):
        return BOT_USER

    def _sendMessage(self, params, _data):
        return self._message(params, text=params["text"])

    def _editMessageText(self, params, _data):
        return {
            "message_id": params["message_id"],
            "date": DATE,
            "chat": {"id": params.get("chat_id", CHAT["id"]), "type": "private"},
            "from": BOT_USER,
            "text": params["text"],
        }

    def _answerCallbackQuery(self, params, _data):
        return True

    def _getFile(self, params, _data):
        file_id = params["file_id"]
        return {
            "file_id": file_id,
            "file_unique_id": f"u-{file_id}",
            "file_size": Path(self.files[file_id]).stat().st_size,
            "file_path": f"videos/{file_id}.mp4",
        }

    def _sendVideo(self, params, data):
        for _name, content, _mime in data.multipart_data.values():
            self.videos.append(content if isinstance(content, bytes) else content.read())
        return self._message(
            params,
            video={"file_id": "sent", "file_unique_id": "u-sent", "width": 1, "height": 1,
                   "duration": 1},
        )

    def _getMyCommands(self, params, _data):
        return self.profile["commands"].get(params.get("language_code", ""), [])

    def _setMyCommands(self, params, _data):
        self.profile["commands"][params.get("language_code", "")] = params["commands"]
        return True

    def _getMyDescription(self, params, _data):
        found = self.profile["description"].get(params.get("language_code", ""), "")
        return {"description": found}

    def _setMyDescription(self, params, _data):
        self.profile["description"][params.get("language_code", "")] = params["description"]
        return True

    def _getMyShortDescription(self, params, _data):
        found = self.profile["about"].get(params.get("language_code", ""), "")
        return {"short_description": found}

    def _setMyShortDescription(self, params, _data):
        self.profile["about"][params.get("language_code", "")] = params["short_description"]
        return True

    def _getUserProfilePhotos(self, params, _data):
        count = self.pictures_already_set + len(self.pictures)
        size = {"file_id": "pic", "file_unique_id": "u-pic", "width": 640, "height": 640}
        return {"total_count": count, "photos": [[size]] * min(count, params.get("limit", 100))}

    def _setMyProfilePhoto(self, params, data):
        for _name, content, _mime in data.multipart_data.values():
            self.pictures.append(content if isinstance(content, bytes) else content.read())
        return True

    # -- Conveniences for assertions -------------------------------------------
    def sent(self, api_method):
        return [params for name, params in self.calls if name == api_method]

    def texts(self):
        """Every text the bot showed the user, new messages and edits alike."""
        return [
            params["text"]
            for name, params in self.calls
            if name in ("sendMessage", "editMessageText")
        ]


def too_many_requests(retry_after=1):
    return 429, {
        "ok": False,
        "error_code": 429,
        "description": f"Too Many Requests: retry after {retry_after}",
        "parameters": {"retry_after": retry_after},
    }


def not_modified():
    return 400, {"ok": False, "error_code": 400,
                 "description": "Bad Request: message is not modified: specified new message "
                                "content and reply markup are exactly the same as a current "
                                "content and reply markup of the message"}


def query_too_old():
    """What Telegram says when a button press waited too long to be acknowledged."""
    return 400, {"ok": False, "error_code": 400,
                 "description": "Bad Request: query is too old and response timeout expired "
                                "or query ID is invalid"}


def file_too_big():
    return 400, {"ok": False, "error_code": 400, "description": "Bad Request: file is too big"}


# -- Incoming updates, as Telegram would deliver them ---------------------------
_update_ids = iter(range(1, 10_000))


def _update(**content):
    return {"update_id": next(_update_ids), **content}


def _person(user):
    return {"id": user, "is_bot": False, "first_name": f"Tester{user}"}


def _chat(user):
    return {"id": user, "type": "private"}


def _incoming(message_id, user=5, **content):
    return {"message_id": message_id, "date": DATE, "chat": _chat(user), "from": _person(user),
            **content}


def video_message(file_id="clip", *, message_id=10, size=1_000_000, duration=10, user=5):
    video = {"file_id": file_id, "file_unique_id": f"u-{file_id}", "width": 640, "height": 360,
             "duration": duration}
    if size is not None:
        video["file_size"] = size
    return _update(message=_incoming(message_id, user, video=video))


def document_message(file_id="clip", *, message_id=10, size=1_000_000, mime_type="video/mp4"):
    document = {"file_id": file_id, "file_unique_id": f"u-{file_id}", "file_name": "clip.mp4",
                "mime_type": mime_type, "file_size": size}
    return _update(message=_incoming(message_id, document=document))


def text_message(text, *, message_id=20, user=5):
    content = {"text": text}
    if text.startswith("/"):
        content["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text)}]
    return _update(message=_incoming(message_id, user, **content))


def button_press(data, *, on=None, keyboard_message_id=11, user=5):
    """The user taps a button under the bot's reply to the update `on`."""
    keyboard_message = {"message_id": keyboard_message_id, "date": DATE, "chat": _chat(user),
                        "from": BOT_USER, "text": "How long should each part be?"}
    if on is not None:
        keyboard_message["reply_to_message"] = on["message"]
    return _update(callback_query={"id": "cb", "from": _person(user), "chat_instance": "ci",
                                   "data": data, "message": keyboard_message})


# -- Running the real application against the fake ------------------------------
@contextlib.asynccontextmanager
async def running_bot(telegram, state_file=None):
    app = build_application("123456:TEST-TOKEN", request=telegram, state_file=state_file)
    await app.initialize()
    await app.start()
    try:
        yield app
    finally:
        await app.stop()
        await cancel_jobs(app)  # what run_polling does after stopping
        await app.shutdown()


async def deliver(app, update):
    await app.process_update(Update.de_json(update, app.bot))


async def jobs_finished(app, timeout=120):
    async with asyncio.timeout(timeout):
        while app.bot_data["busy"]:
            await asyncio.sleep(0.02)
