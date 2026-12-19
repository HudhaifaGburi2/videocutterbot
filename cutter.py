"""Probe a video and split it into status-length parts with ffmpeg."""

import asyncio
import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from config import (
    ALLOWED_FORMATS,
    AUDIO_KBPS,
    FFMPEG_TIMEOUT,
    MAX_FPS,
    MAX_SHORT_SIDE,
    MAX_VIDEO_KBPS,
    MIN_FPS,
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

# Uploads come from strangers. Only read the one local file, and only as a
# real container: playlist formats would make ffmpeg open other files or URLs.
_INPUT_GUARD = ("-protocol_whitelist", "file", "-format_whitelist", ALLOWED_FORMATS)


class CutError(Exception):
    """ffmpeg or ffprobe could not handle the file."""


@dataclass(frozen=True)
class VideoInfo:
    duration: float
    width: int
    height: int
    has_audio: bool
    frame_rate: str = ""  # average frames per second as ffprobe writes it, e.g. "30000/1001"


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


def encode_rate(frame_rate: str) -> str:
    """The constant frame rate to encode at, given the source's average rate.

    Normal rates are kept. Slideshows and still pictures are raised to MIN_FPS
    so a cut can land within a tenth of a second, and extreme rates are capped.
    """
    try:
        rate = Fraction(frame_rate)
    except (ValueError, ZeroDivisionError):
        return "30"
    if rate <= 0:
        return "30"
    if rate < MIN_FPS:
        return str(MIN_FPS)
    if rate > MAX_FPS:
        return str(MAX_FPS)
    return frame_rate


async def _run(*args: str, timeout: float, on_line=None) -> bytes:
    """Run a command and return its stdout; CutError if it fails or runs too long.

    With `on_line`, stdout is handed over line by line as it arrives instead.
    """
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    async def finish() -> tuple[bytes, bytes]:
        if on_line is None:
            return await proc.communicate()
        errors = asyncio.ensure_future(proc.stderr.read())
        try:
            async for line in proc.stdout:
                await on_line(line.decode(errors="replace").strip())
            err = await errors
            await proc.wait()
            return b"", err
        finally:
            errors.cancel()

    try:
        out, err = await asyncio.wait_for(finish(), timeout)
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
    """Read duration, frame size, frame rate and audio presence.

    Raises CutError if the file is not a video in an allowed container.
    """
    out = await _run(
        "ffprobe", "-v", "error", *_INPUT_GUARD,
        "-show_entries",
        "format=duration:stream=codec_type,width,height,avg_frame_rate"
        ":stream_disposition=attached_pic",
        "-of", "json", str(path),
        timeout=60,
    )
    data = json.loads(out)
    found = data.get("streams", [])
    video = next(
        (s for s in found
         if s.get("codec_type") == "video"
         and not s.get("disposition", {}).get("attached_pic")),  # skip cover art
        None,
    )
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
        frame_rate=video.get("avg_frame_rate", ""),
    )


async def cut_parts(
    src: str | Path,
    out_dir: str | Path,
    parts: list[Part],
    info: VideoInfo,
    *,
    on_progress=None,
    max_video_kbps: int | None = None,
    timeout: float = FFMPEG_TIMEOUT,
) -> list[Path]:
    """Encode `src` once and split it into `parts`; returns the files in order.

    The video is decoded from the start in a single pass, with no seeking, so
    the cuts are frame-exact in any container:

    - a keyframe is forced at the start of every part and the output is split
      exactly there;
    - the picture is given a constant frame rate of at least MIN_FPS and its
      last frame is held until the sound ends, so slideshows, still pictures
      and videos whose sound outlasts the picture are cut like any other;
    - B-frames are off, so every part starts at zero with picture and sound
      together and no sound is lost between parts.

    `on_progress` is awaited with the finished fraction (0 to 1) as it grows.
    """
    total = parts[-1][0] + parts[-1][1]
    cuts = ",".join(f"{start:.3f}" for start, _ in parts[1:])
    rate = encode_rate(info.frame_rate)
    half_a_frame = float(1 / (2 * Fraction(rate)))
    kbps = max_video_kbps or video_kbps_cap(max(length for _, length in parts))
    if cuts:
        keyframes = ["-force_key_frames", cuts]
        split_at = ["-segment_times", cuts, "-segment_time_delta", f"{half_a_frame:.4f}"]
    else:  # a single part: never split
        keyframes = []
        split_at = ["-segment_time", f"{total + 60:.3f}"]

    async def report(line: str) -> None:
        name, _, value = line.partition("=")
        if on_progress is not None and name == "out_time_us" and value.isdigit():
            await on_progress(min(1.0, int(value) / 1_000_000 / total))

    await _run(
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-nostats", "-progress", "pipe:1",
        *_INPUT_GUARD, "-i", str(src),
        "-map", "0:V:0", "-map", "0:a:0?", "-sn", "-dn",
        "-vf", f"fps={rate},tpad=stop=-1:stop_mode=clone,{_SCALE}",
        "-t", f"{total:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-bf", "0",
        "-maxrate", f"{kbps}k", "-bufsize", f"{2 * kbps}k",
        "-pix_fmt", "yuv420p",
        *keyframes,
        "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-ac", "2",
        # Hand picture and sound to the splitter strictly in time order.
        "-max_interleave_delta", "0",
        "-f", "segment", *split_at, "-reset_timestamps", "1",
        "-segment_format", "mp4", "-segment_format_options", "movflags=+faststart",
        str(Path(out_dir) / "part-%03d.mp4"),
        timeout=timeout,
        on_line=report,
    )

    files = sorted(Path(out_dir).glob("part-*.mp4"))
    if len(files) != len(parts):
        raise CutError(f"expected {len(parts)} parts but ffmpeg wrote {len(files)}")
    return files
