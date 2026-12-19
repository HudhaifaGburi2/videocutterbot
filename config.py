"""Presets and limits. Change the numbers here, nowhere else."""

# The language every user starts in, until they tap another one.
# One of the codes in messages.LANGUAGES: ar, ru, kk, ky, fr, en.
DEFAULT_LANGUAGE = "ar"

# Buttons offered for every video: (part length in seconds, app it suits).
# Status limits change now and then; check the app's trim screen if unsure.
PRESETS = [
    (30, ""),
    (60, "Instagram / Snapchat"),
    (90, "WhatsApp"),
    (120, "Facebook"),
]

# Range accepted when the user types a custom part length.
MIN_CUSTOM_SECONDS = 5
MAX_CUSTOM_SECONDS = 600

# Telegram's cloud Bot API lets a bot download 20 MB and upload 50 MB per file.
MAX_INPUT_BYTES = 20 * 1024 * 1024
MAX_OUTPUT_BYTES = 50 * 1024 * 1024

MAX_SOURCE_SECONDS = 15 * 60  # longest video accepted
MAX_PIXELS = 3840 * 2160      # largest picture accepted (4K)
MAX_PARTS = 50                # most parts sent back for one video
MAX_JOBS = 2                  # videos cut at the same time, across all users
JOB_TIMEOUT = 45 * 60         # seconds one video may take from download to last part
PROGRESS_SECONDS = 5          # least time between two "Cutting… 40%" updates
UPLOAD_READ_TIMEOUT = 120     # seconds to wait for Telegram to accept an uploaded part

# Each part is this much shorter than the chosen limit, so container rounding
# (audio frame padding, timestamp precision) can never push it over.
SAFETY_MARGIN = 0.5

# A last part shorter than this is shared equally with the part before it,
# so nobody is sent a one-second clip.
MIN_TAIL_SECONDS = 3.0

# Parts are downscaled so their shorter side is at most this many pixels.
MAX_SHORT_SIDE = 720

# Parts are encoded at the source's own frame rate, kept within these bounds.
MIN_FPS = 10
MAX_FPS = 60

# Containers ffmpeg may open (MP4/MOV/3GP, MKV/WebM, AVI, TS, FLV, WMV, MPG,
# OGV). Playlist formats are left out on purpose: they open other files.
ALLOWED_FORMATS = "mov,matroska,webm,avi,mpegts,flv,asf,mpeg,ogg"

# Encoding budget: a part must stay under Telegram's 50 MB send limit.
MAX_VIDEO_KBPS = 2500
AUDIO_KBPS = 128
TARGET_PART_BYTES = 45 * 1024 * 1024

# Seconds ffmpeg may spend on one video before it is killed.
FFMPEG_TIMEOUT = 30 * 60
