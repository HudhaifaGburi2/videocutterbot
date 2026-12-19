"""Test helpers that create and inspect small clips with ffmpeg."""

import json
import subprocess


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def make_clip(path, *, size="640x360", seconds=10, audio=True, pix_fmt="yuv420p", noise=False,
              rate="25", audio_seconds=None):
    """A test-pattern clip; `rate` may be a fraction such as "1/12" (one still frame)."""
    source = f"testsrc2=size={size}:rate={rate}:duration={seconds}"
    if noise:
        source += ",noise=alls=100:allf=t+u"
    cmd = ["-f", "lavfi", "-i", source]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={audio_seconds or seconds}"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", pix_fmt]
    if audio:
        cmd += ["-c:a", "aac"]
    _ffmpeg(*cmd, str(path))
    return path


def remux(source, path):
    """The same streams in another container (chosen by the file extension)."""
    _ffmpeg("-i", str(source), "-c", "copy", str(path))
    return path


def _probe(path, entries, *select):
    out = subprocess.run(
        ["ffprobe", "-v", "error", *select, "-show_entries", entries, "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(out)


def streams(path):
    found = _probe(path, "stream=codec_type,codec_name,pix_fmt,has_b_frames")["streams"]
    return {s["codec_type"]: s for s in found}


def duration_of(path):
    return float(_probe(path, "format=duration")["format"]["duration"])


def video_seconds_of(path):
    """How long the picture itself lasts, whatever the sound does."""
    found = _probe(path, "stream=duration", "-select_streams", "v:0")["streams"]
    return float(found[0]["duration"])


def audio_samples_of(path):
    """Number of mono 44.1 kHz samples the file's sound decodes to."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "44100",
         "-f", "s16le", "-"],
        check=True, capture_output=True,
    ).stdout
    return len(raw) // 2


def frame_at(path, seconds):
    """A tiny grayscale thumbnail of the frame shown at `seconds`."""
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(seconds), "-i", str(path), "-frames:v", "1",
         "-vf", "scale=32:18,format=gray", "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout


def difference(a, b):
    assert len(a) == len(b) > 0
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)
