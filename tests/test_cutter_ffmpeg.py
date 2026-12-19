"""Probe and cut real clips generated with ffmpeg's test sources."""

import asyncio
import json
import shutil
import subprocess

import pytest

from cutter import CutError, cut_part, plan_parts, probe, video_kbps_cap

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are required",
)


def make_clip(path, *, size="640x360", seconds=10, audio=True, pix_fmt="yuv420p", noise=False):
    source = f"testsrc2=size={size}:rate=25:duration={seconds}"
    if noise:
        source += ",noise=alls=100:allf=t+u"
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", source]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", pix_fmt]
    if audio:
        cmd += ["-c:a", "aac"]
    subprocess.run([*cmd, str(path)], check=True)
    return path


def streams(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,pix_fmt",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout
    return {s["codec_type"]: s for s in json.loads(out)["streams"]}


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


def cut(src, dst, start, length, **kwargs):
    asyncio.run(cut_part(src, dst, start, length, **kwargs))
    return asyncio.run(probe(dst))


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    return tmp_path_factory.mktemp("clips")


@pytest.fixture(scope="module")
def clip_1080p(clips):
    return make_clip(clips / "landscape.mp4", size="1920x1080")


@pytest.fixture(scope="module")
def small_clip(clips):
    return make_clip(clips / "small.mp4")


def test_probe_reports_duration_size_and_audio(clip_1080p):
    info = asyncio.run(probe(clip_1080p))

    assert info.duration == pytest.approx(10.0, abs=0.2)
    assert (info.width, info.height) == (1920, 1080)
    assert info.has_audio is True


def test_probe_reports_a_video_without_audio(clips):
    silent = make_clip(clips / "silent.mp4", audio=False)

    assert asyncio.run(probe(silent)).has_audio is False


def test_probe_rejects_a_file_that_is_not_media(tmp_path):
    fake = tmp_path / "notes.mp4"
    fake.write_text("this is not a video")

    with pytest.raises(CutError):
        asyncio.run(probe(fake))


def test_probe_rejects_a_file_with_no_video_stream(tmp_path):
    audio_only = tmp_path / "tone.m4a"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
         "-i", "sine=frequency=440:duration=2", "-c:a", "aac", str(audio_only)],
        check=True,
    )

    with pytest.raises(CutError, match="no video"):
        asyncio.run(probe(audio_only))


def test_every_part_fits_the_limit_and_together_they_cover_the_video(clip_1080p, tmp_path):
    limit = 4
    parts = plan_parts(10.0, limit=limit)  # 3.5 s, 3.5 s, 3.0 s

    durations = [
        cut(clip_1080p, tmp_path / f"{i}.mp4", start, length).duration
        for i, (start, length) in enumerate(parts)
    ]

    assert len(durations) == 3
    assert all(d <= limit for d in durations)
    assert durations[0] == pytest.approx(3.5, abs=0.1)
    assert sum(durations) == pytest.approx(10.0, abs=0.3)


def test_second_part_starts_where_the_first_one_ended(small_clip, tmp_path):
    out = tmp_path / "second.mp4"

    cut(small_clip, out, 3.5, 3.5)

    first_frame = frame_at(out, 0)
    match = difference(first_frame, frame_at(small_clip, 3.5))
    assert match < 1
    # Frame-accurate: the frames just before and after 3.5 s match worse,
    # and the start of the source does not match at all.
    assert difference(first_frame, frame_at(small_clip, 3.46)) > match
    assert difference(first_frame, frame_at(small_clip, 3.54)) > match
    assert difference(first_frame, frame_at(small_clip, 0)) > 5


def test_parts_are_h264_aac_mp4_that_status_apps_accept(small_clip, tmp_path):
    out = tmp_path / "part.mp4"

    cut(small_clip, out, 0, 2)

    found = streams(out)
    assert found["video"]["codec_name"] == "h264"
    assert found["video"]["pix_fmt"] == "yuv420p"
    assert found["audio"]["codec_name"] == "aac"


def test_landscape_1080p_is_downscaled_to_720p(clip_1080p, tmp_path):
    info = cut(clip_1080p, tmp_path / "part.mp4", 0, 2)

    assert (info.width, info.height) == (1280, 720)


def test_portrait_video_is_downscaled_on_its_short_side(clips, tmp_path):
    portrait = make_clip(clips / "portrait.mp4", size="1080x1920", seconds=3)

    info = cut(portrait, tmp_path / "part.mp4", 0, 2)

    assert (info.width, info.height) == (720, 1280)


def test_video_already_720p_or_smaller_keeps_its_size(small_clip, tmp_path):
    info = cut(small_clip, tmp_path / "part.mp4", 0, 2)

    assert (info.width, info.height) == (640, 360)


def test_odd_sized_video_is_rounded_to_even_dimensions(clips, tmp_path):
    odd = make_clip(clips / "odd.mp4", size="321x241", seconds=3, pix_fmt="yuv444p")

    info = cut(odd, tmp_path / "part.mp4", 0, 2)

    assert info.width % 2 == 0 and info.height % 2 == 0
    assert abs(info.width - 321) <= 1 and abs(info.height - 241) <= 1


def test_video_without_audio_is_cut_without_audio(clips, tmp_path):
    silent = make_clip(clips / "silent2.mp4", audio=False, seconds=3)

    info = cut(silent, tmp_path / "part.mp4", 0, 2)

    assert info.has_audio is False
    assert info.duration == pytest.approx(2.0, abs=0.1)


def test_bitrate_cap_limits_the_size_of_a_hard_to_compress_part(clips, tmp_path):
    noisy = make_clip(clips / "noisy.mp4", size="1280x720", seconds=6, noise=True)
    capped, uncapped = tmp_path / "capped.mp4", tmp_path / "uncapped.mp4"

    cut(noisy, capped, 0, 6, max_video_kbps=300)
    cut(noisy, uncapped, 0, 6, max_video_kbps=20000)

    budget = (300 + 128) * 1000 / 8 * 6  # bytes allowed by the cap over 6 s
    assert capped.stat().st_size <= budget * 1.5
    assert uncapped.stat().st_size > budget * 3


def test_cutting_a_broken_file_raises_cut_error(tmp_path):
    fake = tmp_path / "broken.mp4"
    fake.write_bytes(b"\x00" * 2048)

    with pytest.raises(CutError):
        asyncio.run(cut_part(fake, tmp_path / "out.mp4", 0, 2))


def test_cut_that_runs_past_its_timeout_raises_cut_error(clip_1080p, tmp_path):
    with pytest.raises(CutError, match="timed out"):
        asyncio.run(cut_part(clip_1080p, tmp_path / "out.mp4", 0, 10, timeout=0.01))


def test_short_parts_get_the_full_video_bitrate():
    assert video_kbps_cap(30) == 2500
    assert video_kbps_cap(120) == 2500


def test_longest_custom_part_still_fits_the_telegram_send_limit():
    kbps = video_kbps_cap(600) + 128  # video + audio

    assert kbps * 1000 / 8 * 600 <= 50 * 1024 * 1024
