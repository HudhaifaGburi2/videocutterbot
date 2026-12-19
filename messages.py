"""Everything the bot says, in every language it speaks.

To add a language: add it to LANGUAGES and give TEXTS the same keys as "en".
The values in {braces} are filled in by the bot and must stay as they are.
"""

# Language code -> the language's own name, in the order the buttons appear.
LANGUAGES = {
    "ar": "العربية",
    "ru": "Русский",
    "kk": "Қазақша",
    "ky": "Кыргызча",
    "fr": "Français",
    "en": "English",
}

# App names as written in languages that do not use the Latin spelling.
APP_NAMES = {
    "ar": {
        "WhatsApp": "واتساب",
        "Instagram / Snapchat": "إنستغرام / سناب شات",
        "Facebook": "فيسبوك",
    },
}

TEXTS = {
    "en": {
        "help": (
            "Send me a video and choose how long each part should be.\n"
            "I cut it into parts that fit WhatsApp Status and other stories, "
            "then send them back in order.\n"
            "Videos can be up to {max_mb} MB and {max_minutes} minutes long.\n"
            "Change language: /language"
        ),
        "hint": "Send me a video to cut. /help shows how it works.",
        "ask_length": "How long should each part be?",
        "ask_custom": "Send the part length in seconds, between {min} and {max}.",
        "bad_custom": "Please send a whole number of seconds between {min} and {max}.",
        "too_big": (
            "This video is larger than {max_mb} MB, the most Telegram lets me download. "
            "Please send a smaller or more compressed version."
        ),
        "too_long": "This video is too long. I can cut videos of up to {max_minutes} minutes.",
        "gone": "I can't find that video any more. Please send it again.",
        "busy": "I'm still working on your previous video. Please wait until it's done.",
        "queued": "Other videos are ahead of yours. I'll start as soon as one finishes…",
        "failed": "Sorry, I couldn't cut this video. Please send it again, or try a different file.",
        "starting": "Starting…",
        "downloading": "Downloading…",
        "cutting": "✂️ Cutting… {percent}%",
        "sending": "Sending part {number} of {total}…",
        "unsupported": (
            "I can't work with this kind of video. "
            "Please send an ordinary video file; MP4 works best."
        ),
        "already_fits": (
            "This video is {duration} s long, so it already fits {limit} s. Nothing to cut."
        ),
        "too_many_parts": (
            "That would make {total} parts, and I send at most {max_parts}. "
            "Please choose a longer part length."
        ),
        "done": "Done: {total} parts, each within {limit} s.",
        "caption": "Part {number}/{total}",
        "custom_button": "Custom length",
        "seconds": "{n}s",
        # Telegram's command menu and the bot's profile (see publish_profile).
        "cmd_start": "Start the bot",
        "cmd_help": "How it works",
        "cmd_language": "Change the language",
        "description": (
            "✂️ I cut a video into parts short enough for WhatsApp Status and for Instagram, "
            "Snapchat and Facebook stories.\n\n"
            "Send me a video (up to {max_mb} MB), choose the part length, and I'll send the "
            "parts back in order, ready to post."
        ),
        "about": "✂️ I cut videos into parts for WhatsApp Status and other stories.",
    },
    "ar": {
        "help": (
            "أرسل لي مقطع فيديو واختر مدة كل جزء.\n"
            "سأقسّمه إلى أجزاء تناسب حالة واتساب وغيرها من القصص، ثم أعيدها إليك بالترتيب.\n"
            "الحد الأقصى للفيديو: {max_mb} ميغابايت و{max_minutes} دقيقة.\n"
            "لتغيير اللغة: /language"
        ),
        "hint": "أرسل لي مقطع فيديو لتقطيعه. لمعرفة طريقة الاستخدام: /help",
        "ask_length": "كم تريد أن تكون مدة كل جزء؟",
        "ask_custom": "أرسل مدة الجزء بالثواني، من {min} إلى {max}.",
        "bad_custom": "الرجاء إرسال عدد صحيح من الثواني بين {min} و{max}.",
        "too_big": (
            "حجم هذا الفيديو أكبر من {max_mb} ميغابايت، وهو أقصى ما يسمح لي تيليجرام بتنزيله. "
            "الرجاء إرسال نسخة أصغر أو أكثر ضغطًا."
        ),
        "too_long": "هذا الفيديو طويل جدًا. أستطيع تقطيع مقاطع لا تتجاوز مدتها {max_minutes} دقيقة.",
        "gone": "لم أعد أجد ذلك الفيديو. الرجاء إرساله مرة أخرى.",
        "busy": "ما زلت أعمل على الفيديو السابق. الرجاء الانتظار حتى ينتهي.",
        "queued": "هناك مقاطع أخرى قبل مقطعك. سأبدأ فور انتهاء أحدها…",
        "failed": "عذرًا، لم أتمكن من تقطيع هذا الفيديو. الرجاء إرساله مرة أخرى أو تجربة ملف آخر.",
        "starting": "جارٍ البدء…",
        "downloading": "جارٍ التنزيل…",
        "cutting": "✂️ جارٍ التقطيع… {percent}%",
        "sending": "جارٍ إرسال الجزء {number} من {total}…",
        "unsupported": (
            "لا أستطيع التعامل مع هذا النوع من الفيديو. "
            "الرجاء إرسال ملف فيديو عادي، ويُفضَّل أن يكون بصيغة MP4."
        ),
        "already_fits": (
            "مدة هذا الفيديو {duration} ث، وهي ضمن حد {limit} ث أصلًا. لا حاجة إلى التقطيع."
        ),
        "too_many_parts": (
            "سيكون عدد الأجزاء {total}، وأقصى ما أرسله {max_parts}. "
            "الرجاء اختيار مدة أطول للجزء."
        ),
        "done": "تم: عدد الأجزاء {total}، ومدة كل جزء لا تتجاوز {limit} ث.",
        "caption": "الجزء {number} من {total}",
        "custom_button": "مدة مخصصة",
        "seconds": "{n} ثانية",
        "cmd_start": "تشغيل البوت",
        "cmd_help": "طريقة الاستخدام",
        "cmd_language": "تغيير اللغة",
        "description": (
            "✂️ أقطّع الفيديو إلى أجزاء قصيرة تناسب حالة واتساب وقصص إنستغرام وسناب شات وفيسبوك.\n\n"
            "أرسل لي مقطع فيديو (حتى {max_mb} ميغابايت)، واختر مدة الجزء، "
            "وسأعيد إليك الأجزاء بالترتيب جاهزة للنشر."
        ),
        "about": "✂️ أقطّع الفيديو إلى أجزاء تناسب حالة واتساب وغيرها من القصص.",
    },
    "ru": {
        "help": (
            "Отправьте мне видео и выберите длину каждой части.\n"
            "Я разрежу его на части, подходящие для статуса WhatsApp и других историй, "
            "и пришлю их по порядку.\n"
            "Видео — до {max_mb} МБ и до {max_minutes} минут.\n"
            "Сменить язык: /language"
        ),
        "hint": "Отправьте мне видео, чтобы я его разрезал. Как это работает: /help",
        "ask_length": "Какой длины должна быть каждая часть?",
        "ask_custom": "Отправьте длину части в секундах, от {min} до {max}.",
        "bad_custom": "Пожалуйста, отправьте целое число секунд от {min} до {max}.",
        "too_big": (
            "Это видео больше {max_mb} МБ — это максимум, который Telegram позволяет мне "
            "скачать. Пожалуйста, отправьте файл поменьше или сильнее сжатый."
        ),
        "too_long": "Это видео слишком длинное. Я могу резать видео длиной до {max_minutes} минут.",
        "gone": "Я больше не могу найти это видео. Пожалуйста, отправьте его ещё раз.",
        "busy": "Я ещё работаю над вашим предыдущим видео. Пожалуйста, дождитесь окончания.",
        "queued": "Перед вашим видео есть другие. Начну, как только одно из них будет готово…",
        "failed": (
            "Извините, не удалось разрезать это видео. "
            "Отправьте его ещё раз или попробуйте другой файл."
        ),
        "starting": "Начинаю…",
        "downloading": "Скачиваю…",
        "cutting": "✂️ Режу… {percent}%",
        "sending": "Отправляю часть {number} из {total}…",
        "unsupported": (
            "Я не могу работать с таким видео. "
            "Пожалуйста, отправьте обычный видеофайл, лучше всего MP4."
        ),
        "already_fits": (
            "Это видео длится {duration} с и уже укладывается в {limit} с. Резать не нужно."
        ),
        "too_many_parts": (
            "Получилось бы частей: {total}, а я отправляю не больше {max_parts}. "
            "Пожалуйста, выберите большую длину части."
        ),
        "done": "Готово. Частей: {total}, каждая не длиннее {limit} с.",
        "caption": "Часть {number}/{total}",
        "custom_button": "Своя длина",
        "seconds": "{n} с",
        "cmd_start": "Запустить бота",
        "cmd_help": "Как это работает",
        "cmd_language": "Сменить язык",
        "description": (
            "✂️ Я режу видео на короткие части, которые подходят для статусов WhatsApp "
            "и историй в Instagram, Snapchat и Facebook.\n\n"
            "Отправьте мне видео (до {max_mb} МБ), выберите длину части — "
            "и я пришлю части по порядку, готовые к публикации."
        ),
        "about": "✂️ Режу видео на части для статусов WhatsApp и других историй.",
    },
    "kk": {
        "help": (
            "Маған видео жіберіп, әр бөліктің ұзақтығын таңдаңыз.\n"
            "Мен оны WhatsApp статусына және басқа сториске лайық бөліктерге бөліп, "
            "ретімен қайта жіберемін.\n"
            "Видео {max_mb} МБ-тан үлкен және {max_minutes} минуттан ұзақ болмауы керек.\n"
            "Тілді өзгерту: /language"
        ),
        "hint": "Қию үшін маған видео жіберіңіз. Қалай жұмыс істейтінін білу үшін: /help",
        "ask_length": "Әр бөліктің ұзақтығы қандай болсын?",
        "ask_custom": "Бөліктің ұзақтығын секундпен жіберіңіз: {min} мен {max} аралығында.",
        "bad_custom": "{min} мен {max} аралығындағы бүтін секунд санын жіберіңіз.",
        "too_big": (
            "Бұл видео {max_mb} МБ-тан үлкен, ал Telegram маған одан үлкен файлды жүктеп "
            "алуға рұқсат бермейді. Кішірек немесе көбірек сығылған нұсқасын жіберіңіз."
        ),
        "too_long": (
            "Бұл видео тым ұзақ. Мен ұзақтығы {max_minutes} минутқа дейінгі видеоларды қия аламын."
        ),
        "gone": "Ол видеоны енді таба алмадым. Қайта жіберіңізші.",
        "busy": "Мен әлі алдыңғы видеоңызбен жұмыс істеп жатырмын. Аяқталғанша күте тұрыңыз.",
        "queued": (
            "Сіздің видеоңыздың алдында басқа видеолар бар. Біреуі аяқталған бойда бастаймын…"
        ),
        "failed": (
            "Кешіріңіз, бұл видеоны қию мүмкін болмады. "
            "Оны қайта жіберіңіз немесе басқа файлды қолданып көріңіз."
        ),
        "starting": "Бастап жатырмын…",
        "downloading": "Жүктеп алып жатырмын…",
        "cutting": "✂️ Қиып жатырмын… {percent}%",
        "sending": "Жіберіліп жатыр: {number}/{total} бөлік…",
        "unsupported": (
            "Мұндай видеомен жұмыс істей алмаймын. "
            "Кәдімгі видеофайл жіберіңіз, ең дұрысы — MP4."
        ),
        "already_fits": (
            "Бұл видеоның ұзақтығы {duration} с, ол {limit} с шегіне онсыз да сыяды. "
            "Қиюдың қажеті жоқ."
        ),
        "too_many_parts": (
            "Бұлай {total} бөлік шығады, ал мен ең көбі {max_parts} бөлік жіберемін. "
            "Бөліктің ұзақтығын ұзағырақ етіп таңдаңыз."
        ),
        "done": "Дайын: {total} бөлік, әрқайсысы {limit} с-тан аспайды.",
        "caption": "Бөлік {number}/{total}",
        "custom_button": "Басқа ұзақтық",
        "seconds": "{n} с",
        "cmd_start": "Ботты іске қосу",
        "cmd_help": "Қалай жұмыс істейді",
        "cmd_language": "Тілді өзгерту",
        "description": (
            "✂️ Мен видеоны WhatsApp статусына және Instagram, Snapchat, Facebook "
            "сторисіне сай қысқа бөліктерге қиямын.\n\n"
            "Маған видео жіберіңіз ({max_mb} МБ-қа дейін), бөліктің ұзақтығын таңдаңыз — "
            "бөліктерді ретімен, жариялауға дайын күйде қайтарамын."
        ),
        "about": "✂️ Видеоны WhatsApp статусына және басқа сториске арналған бөліктерге қиямын.",
    },
    "ky": {
        "help": (
            "Мага видео жөнөтүп, ар бир бөлүктүн узактыгын тандаңыз.\n"
            "Мен аны WhatsApp статусуна жана башка сториске ылайыктуу бөлүктөргө бөлүп, "
            "ирети менен кайра жөнөтөм.\n"
            "Видео {max_mb} МБдан чоң жана {max_minutes} мүнөттөн узун болбошу керек.\n"
            "Тилди өзгөртүү: /language"
        ),
        "hint": "Кесүү үчүн мага видео жөнөтүңүз. Кантип иштээрин билүү үчүн: /help",
        "ask_length": "Ар бир бөлүктүн узактыгы канча болсун?",
        "ask_custom": "Бөлүктүн узактыгын секунд менен жөнөтүңүз: {min} менен {max} аралыгында.",
        "bad_custom": "{min} менен {max} аралыгындагы бүтүн секунд санын жөнөтүңүз.",
        "too_big": (
            "Бул видео {max_mb} МБдан чоң, ал эми Telegram мага андан чоң файлды жүктөп "
            "алууга уруксат бербейт. Кичирээк же көбүрөөк кысылган түрүн жөнөтүңүз."
        ),
        "too_long": (
            "Бул видео өтө узун. Мен узактыгы {max_minutes} мүнөткө чейинки видеолорду кесе алам."
        ),
        "gone": "Ал видеону эми таба албай жатам. Кайра жөнөтүңүзчү.",
        "busy": "Мен дагы эле мурунку видеоңуз менен иштеп жатам. Бүткөнчө күтө туруңуз.",
        "queued": "Сиздин видеоңуздун алдында башка видеолор бар. Бири бүтөрү менен баштайм…",
        "failed": (
            "Кечиресиз, бул видеону кесүү мүмкүн болгон жок. "
            "Аны кайра жөнөтүңүз же башка файл менен аракет кылып көрүңүз."
        ),
        "starting": "Баштап жатам…",
        "downloading": "Жүктөп алып жатам…",
        "cutting": "✂️ Кесип жатам… {percent}%",
        "sending": "Жөнөтүлүп жатат: {number}/{total} бөлүк…",
        "unsupported": (
            "Мындай видео менен иштей албайм. "
            "Кадимки видеофайл жөнөтүңүз, эң жакшысы — MP4."
        ),
        "already_fits": (
            "Бул видеонун узактыгы {duration} с, ал {limit} с чегине ансыз деле батат. "
            "Кесүүнүн кереги жок."
        ),
        "too_many_parts": (
            "Мындай учурда {total} бөлүк чыгат, ал эми мен эң көп дегенде {max_parts} бөлүк "
            "жөнөтөм. Бөлүктүн узактыгын көбүрөөк кылып тандаңыз."
        ),
        "done": "Даяр: {total} бөлүк, ар бири {limit} с ашпайт.",
        "caption": "Бөлүк {number}/{total}",
        "custom_button": "Башка узактык",
        "seconds": "{n} с",
        "cmd_start": "Ботту иштетүү",
        "cmd_help": "Кантип иштейт",
        "cmd_language": "Тилди өзгөртүү",
        "description": (
            "✂️ Мен видеону WhatsApp статусуна жана Instagram, Snapchat, Facebook "
            "сторисине ылайыктуу кыска бөлүктөргө кесем.\n\n"
            "Мага видео жөнөтүңүз ({max_mb} МБга чейин), бөлүктүн узундугун тандаңыз — "
            "бөлүктөрдү ирети менен, жарыялоого даяр кылып кайтарам."
        ),
        "about": "✂️ Видеону WhatsApp статусуна жана башка сториске ылайык бөлүктөргө кесем.",
    },
    "fr": {
        "help": (
            "Envoyez-moi une vidéo et choisissez la durée de chaque partie.\n"
            "Je la découpe en parties adaptées au statut WhatsApp et aux autres stories, "
            "puis je vous les renvoie dans l'ordre.\n"
            "Vidéos jusqu'à {max_mb} Mo et {max_minutes} minutes.\n"
            "Changer de langue : /language"
        ),
        "hint": "Envoyez-moi une vidéo à découper. /help explique le fonctionnement.",
        "ask_length": "Quelle durée pour chaque partie ?",
        "ask_custom": "Envoyez la durée d'une partie en secondes, entre {min} et {max}.",
        "bad_custom": "Veuillez envoyer un nombre entier de secondes entre {min} et {max}.",
        "too_big": (
            "Cette vidéo dépasse {max_mb} Mo, le maximum que Telegram me permet de télécharger. "
            "Veuillez envoyer une version plus petite ou plus compressée."
        ),
        "too_long": (
            "Cette vidéo est trop longue. "
            "Je peux découper des vidéos de {max_minutes} minutes au maximum."
        ),
        "gone": "Je ne retrouve plus cette vidéo. Veuillez la renvoyer.",
        "busy": "Je travaille encore sur votre vidéo précédente. Veuillez patienter jusqu'à la fin.",
        "queued": (
            "D'autres vidéos passent avant la vôtre. "
            "Je commence dès que l'une d'elles est terminée…"
        ),
        "failed": (
            "Désolé, je n'ai pas pu découper cette vidéo. "
            "Renvoyez-la ou essayez un autre fichier."
        ),
        "starting": "Démarrage…",
        "downloading": "Téléchargement…",
        "cutting": "✂️ Découpage… {percent} %",
        "sending": "Envoi de la partie {number} sur {total}…",
        "unsupported": (
            "Je ne peux pas traiter ce type de vidéo. "
            "Veuillez envoyer un fichier vidéo ordinaire, de préférence en MP4."
        ),
        "already_fits": (
            "Cette vidéo dure {duration} s et tient déjà dans {limit} s. Rien à découper."
        ),
        "too_many_parts": (
            "Cela ferait {total} parties, et j'en envoie {max_parts} au maximum. "
            "Veuillez choisir une durée plus longue."
        ),
        "done": "Terminé : {total} parties, chacune de {limit} s au maximum.",
        "caption": "Partie {number}/{total}",
        "custom_button": "Durée personnalisée",
        "seconds": "{n} s",
        "cmd_start": "Démarrer le bot",
        "cmd_help": "Mode d'emploi",
        "cmd_language": "Changer de langue",
        "description": (
            "✂️ Je découpe une vidéo en parties assez courtes pour les statuts WhatsApp "
            "et les stories Instagram, Snapchat et Facebook.\n\n"
            "Envoyez-moi une vidéo (jusqu'à {max_mb} Mo), choisissez la durée d'une partie, "
            "et je vous renvoie les parties dans l'ordre, prêtes à publier."
        ),
        "about": "✂️ Je découpe les vidéos en parties pour les statuts WhatsApp et les autres stories.",
    },
}


def text(lang: str, key: str, **values) -> str:
    """The message `key` in language `lang`, with its {values} filled in."""
    return TEXTS[lang][key].format(**values)


def button_label(lang: str, seconds: int, app: str) -> str:
    """A part-length button such as "90s – WhatsApp"."""
    length = text(lang, "seconds", n=seconds)
    if not app:
        return length
    return f"{length} – {APP_NAMES.get(lang, {}).get(app, app)}"
