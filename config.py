"""Presets and limits. Change the numbers here, nowhere else."""

# Each part is this much shorter than the chosen limit, so container rounding
# (audio frame padding, timestamp precision) can never push it over.
SAFETY_MARGIN = 0.5

# A last part shorter than this is shared equally with the part before it,
# so nobody is sent a one-second clip.
MIN_TAIL_SECONDS = 3.0

# Parts are downscaled so their shorter side is at most this many pixels.
MAX_SHORT_SIDE = 720

# Encoding budget: a part must stay under Telegram's 50 MB send limit.
MAX_VIDEO_KBPS = 2500
AUDIO_KBPS = 128
TARGET_PART_BYTES = 45 * 1024 * 1024

# Seconds ffmpeg may spend on one part before it is killed.
FFMPEG_TIMEOUT = 600
