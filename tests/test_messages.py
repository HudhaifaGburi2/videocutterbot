"""The translation catalog: six languages, all complete and consistent."""

import re
import string

import pytest

from messages import APP_NAMES, LANGUAGES, TEXTS, button_label, text

CODES = ["ar", "ru", "kk", "ky", "fr", "en"]
ARABIC = re.compile(r"[\u0600-\u06FF]")
CYRILLIC = re.compile(r"[\u0400-\u04FF]")
LATIN = re.compile(r"[A-Za-z]")


def placeholders(template):
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_the_six_languages_are_offered_arabic_first():
    assert list(LANGUAGES) == CODES


def test_languages_are_listed_under_their_own_names():
    assert LANGUAGES == {
        "ar": "العربية", "ru": "Русский", "kk": "Қазақша",
        "ky": "Кыргызча", "fr": "Français", "en": "English",
    }


@pytest.mark.parametrize("code", CODES)
def test_every_language_has_every_message(code):
    assert set(TEXTS[code]) == set(TEXTS["en"])
    assert all(template.strip() for template in TEXTS[code].values())


@pytest.mark.parametrize("code", CODES)
def test_every_translation_fills_in_the_same_values_as_english(code):
    for key, template in TEXTS[code].items():
        assert placeholders(template) == placeholders(TEXTS["en"][key]), key


@pytest.mark.parametrize("code, script", [("ar", ARABIC), ("ru", CYRILLIC), ("kk", CYRILLIC),
                                          ("ky", CYRILLIC), ("fr", LATIN), ("en", LATIN)])
def test_every_message_is_written_in_its_languages_script(code, script):
    for key, template in TEXTS[code].items():
        assert script.search(template), key


def test_kazakh_and_kyrgyz_catalogs_are_not_swapped_or_copied_from_russian():
    kazakh, kyrgyz, russian = (" ".join(TEXTS[c].values()) for c in ("kk", "ky", "ru"))

    assert re.search("[әқғұі]", kazakh)          # letters only Kazakh uses
    assert not re.search("[әқғұі]", kyrgyz)
    assert re.search("[өүң]", kyrgyz)             # shared with Kazakh, absent from Russian
    assert not re.search("[әқғұіөүң]", russian)


def test_text_fills_in_values():
    assert text("en", "caption", number=2, total=5) == "Part 2/5"
    assert text("ar", "caption", number=2, total=5) == "الجزء 2 من 5"
    assert text("fr", "sending", number=1, total=3) == "Envoi de la partie 1 sur 3…"
    assert text("en", "cutting", percent=40) == "✂️ Cutting… 40%"
    assert text("ar", "cutting", percent=40) == "✂️ جارٍ التقطيع… 40%"
    assert "MP4" in text("ru", "unsupported")


@pytest.mark.parametrize("code", CODES)
def test_cutting_is_illustrated_with_scissors(code):
    for key in ("cutting", "description", "about"):
        assert TEXTS[code][key].startswith("✂️ "), key


@pytest.mark.parametrize("code", CODES)
def test_profile_wording_fits_telegrams_limits(code):
    assert len(text(code, "description", max_mb=20)) <= 512
    assert len(text(code, "about")) <= 120
    for command in ("start", "help", "language"):
        assert 1 <= len(text(code, f"cmd_{command}")) <= 256


def test_text_ignores_values_a_message_does_not_use():
    assert text("en", "starting", number=1, max_mb=20) == "Starting…"


def test_unknown_language_or_message_is_an_error():
    with pytest.raises(KeyError):
        text("de", "help")
    with pytest.raises(KeyError):
        text("en", "no-such-message")


def test_button_shows_the_length_and_the_app_it_suits():
    assert button_label("en", 90, "WhatsApp") == "90s – WhatsApp"
    assert button_label("fr", 60, "Instagram / Snapchat") == "60 s – Instagram / Snapchat"
    assert button_label("ru", 120, "Facebook") == "120 с – Facebook"


def test_button_without_an_app_shows_only_the_length():
    assert button_label("en", 30, "") == "30s"
    assert button_label("ar", 30, "") == "30 ثانية"


def test_arabic_buttons_name_the_apps_in_arabic():
    assert button_label("ar", 90, "WhatsApp") == "90 ثانية – واتساب"
    assert set(APP_NAMES["ar"]) == {"WhatsApp", "Instagram / Snapchat", "Facebook"}


def test_an_app_without_a_translation_keeps_its_own_name():
    assert button_label("ar", 45, "TikTok") == "45 ثانية – TikTok"


def test_arabic_is_the_default_language():
    from config import DEFAULT_LANGUAGE

    assert DEFAULT_LANGUAGE == "ar"


def test_every_preset_app_has_an_arabic_name():
    from config import PRESETS

    assert {app for _, app in PRESETS if app} == set(APP_NAMES["ar"])
