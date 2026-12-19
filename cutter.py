"""Probe a video and split it into status-length parts with ffmpeg."""

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

from config import (
    AUDIO_KBPS,
    FFMPEG_TIMEOUT,
    MAX_SHORT_SIDE,
    MAX_VIDEO_KBPS,
    MIN_TAIL_SECONDS,
    SAFETY_MARGIN,
    TARGET_PART_BYTES,
)

Part = tuple[float, float]  # (start, length), both in seconds

# Shrink the shorter side to MAX_SHORT_SIDE (never enlarge) and keep both
# sides even, which H.264 with yuv420p requires.
_SCALE = (
    "scale=w='if(gt(iw,ih),-2,trunc(min({side},iw)/2)*2)'"
    ":h='if(gt(iw,ih),trunc(min({side},ih)/2)*2,-2)'"
).format(side=MAX_SHORT_SIDE)


class CutError(Exception):
    """ffmpeg or ffprobe could not handle the file."""


@dataclass(frozen=True)
class VideoInfo:
    duration: float
    width: int
    height: int
    has_audio: bool


def plan_parts(
    duration: float,
    limit: float,
    margin: float = SAFETY_MARGIN,
    min_tail: float = MIN_TAIL_SECONDS,
) -> list[Part]:
    """Return consecutive (start, length) parts covering `duration`.

    A video that already fits `limit` is one whole part. Otherwise every part
    is `limit - margin` long and the last one keeps the remainder; a remainder
    shorter than `min_tail` is shared equally with the part before it.
    """
    if limit <= margin:
        raise ValueError(f"limit must be longer than {margin} s, got {limit}")
    if duration <= limit:
        return [(0.0, duration)]

    length = limit - margin
    count = int(duration // length)
    tail = duration - count * length
    parts = [(i * length, length) for i in range(count)]

    if tail < 0.001:
        return parts
    if tail < min_tail:
        start, _ = parts.pop()
        half = (length + tail) / 2
        return parts + [(start, half), (start + half, half)]
    return parts + [(count * length, tail)]


def video_kbps_cap(length: float) -> int:
    """Highest video bitrate that keeps a part of `length` seconds sendable."""
    budget = int(TARGET_PART_BYTES * 8 / 1000 / length) - AUDIO_KBPS
    return min(MAX_VIDEO_KBPS, budget)


async def _run(*args: str, timeout: float) -> bytes:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        raise CutError(f"{args[0]} timed out after {timeout} s") from None
    finally:
        if proc.returncode is None:  # timed out or cancelled: don't leave it running
            proc.kill()
            await proc.wait()
    if proc.returncode != 0:
        detail = err.decode(errors="replace").strip()[-500:]
        raise CutError(detail or f"{args[0]} exited with code {proc.returncode}")
    return out


async def probe(path: str | Path) -> VideoInfo:
    """Read duration, frame size and audio presence; CutError if not a video."""
    out = await _run(
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,width,height",
        "-of", "json", str(path),
        timeout=60,
    )
    data = json.loads(out)
    found = data.get("streams", [])
    video = next((s for s in found if s.get("codec_type") == "video"), None)
    if video is None:
        raise CutError("no video stream in this file")
    try:
        duration = float(data["format"]["duration"])
    except (KeyError, ValueError):
        raise CutError("could not read the video's duration") from None
    return VideoInfo(
        duration=duration,
        width=int(video["width"]),
        height=int(video["height"]),
        has_audio=any(s.get("codec_type") == "audio" for s in found),
    )


async def cut_part(
    src: str | Path,
    dst: str | Path,
    start: float,
    length: float,
    *,
    max_video_kbps: int | None = None,
    timeout: float = FFMPEG_TIMEOUT,
) -> None:
    """Write `length` seconds of `src` from `start` to `dst` as H.264/AAC MP4.

    Re-encoding (rather than stream copy) makes the cut frame-accurate: the
    part starts on its own keyframe and is never longer than `length`.
    """
    kbps = max_video_kbps or video_kbps_cap(length)
    await _run(
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(src),
        "-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn",
        "-vf", _SCALE,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-maxrate", f"{kbps}k", "-bufsize", f"{2 * kbps}k",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-ac", "2",
        "-movflags", "+faststart",
        str(dst),
        timeout=timeout,
    )
