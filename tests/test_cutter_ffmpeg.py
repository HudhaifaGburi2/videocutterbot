"""Probe and cut real clips generated with ffmpeg's test sources."""

import asyncio
import shutil
import subprocess

import pytest

from cutter import CutError, VideoInfo, cut_parts, encode_rate, plan_parts, probe, video_kbps_cap
from media import (
    audio_samples_of,
    difference,
    frame_at,
    make_clip,
    remux,
    streams,
    video_seconds_of,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are required",
)


def cut(src, out_dir, limit, **kwargs):
    """Cut `src` into parts for `limit`; returns (files, their probed info)."""

    async def go():
        info = await probe(src)
        files = await cut_parts(src, out_dir, plan_parts(info.duration, limit), info, **kwargs)
        return files, [await probe(f) for f in files]

    return asyncio.run(go())


def cut_whole(src, out_dir, **kwargs):
    """Re-encode `src` as a single part; returns (file, its probed info)."""

    async def go():
        info = await probe(src)
        files = await cut_parts(src, out_dir, [(0.0, info.duration)], info, **kwargs)
        return files[0], await probe(files[0])

    return asyncio.run(go())


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    return tmp_path_factory.mktemp("clips")


@pytest.fixture(scope="module")
def clip(clips):
    """10 seconds, 640x360, 25 fps, with sound."""
    return make_clip(clips / "clip.mp4")


# -- Probing --------------------------------------------------------------------
def test_probe_reports_duration_size_audio_and_frame_rate(clip):
    info = asyncio.run(probe(clip))

    assert info.duration == pytest.approx(10.0, abs=0.2)
    assert (info.width, info.height) == (640, 360)
    assert info.has_audio is True
    assert info.frame_rate == "25/1"


def test_probe_reports_a_video_without_audio(clips):
    silent = make_clip(clips / "silent.mp4", audio=False, seconds=3)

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


def test_a_playlist_disguised_as_a_video_is_refused(clip, tmp_path):
    # Playlists make ffmpeg open other files or URLs; only real containers are allowed.
    playlist = tmp_path / "playlist.mp4"
    playlist.write_text(
        "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:10\n"
        f"#EXTINF:10.0,\n{clip}\n#EXT-X-ENDLIST\n"
    )
    script = tmp_path / "concat.mp4"
    script.write_text(f"ffconcat version 1.0\nfile '{clip}'\n")
    info = VideoInfo(duration=10.0, width=640, height=360, has_audio=True, frame_rate="25/1")

    for disguised in (playlist, script):
        with pytest.raises(CutError):
            asyncio.run(probe(disguised))
        with pytest.raises(CutError):
            asyncio.run(cut_parts(disguised, tmp_path, [(0.0, 10.0)], info))
    assert list(tmp_path.glob("part-*")) == []


# -- Frame rate used for encoding -----------------------------------------------
@pytest.mark.parametrize("source, used", [
    ("25/1", "25/1"), ("30000/1001", "30000/1001"), ("60/1", "60/1"), ("10/1", "10/1"),
    ("1/1", "10"), ("2/3", "10"), ("1/40", "10"),   # slideshows and stills are raised to 10 fps
    ("120/1", "60"), ("1000/1", "60"),               # very fast video is capped at 60 fps
    ("0/0", "30"), ("", "30"), ("N/A", "30"),        # unknown
])
def test_encoding_frame_rate_keeps_normal_rates_and_bounds_the_rest(source, used):
    assert encode_rate(source) == used


# -- Cutting --------------------------------------------------------------------
def test_every_part_fits_the_limit_and_together_they_cover_the_video(clip, tmp_path):
    files, parts = cut(clip, tmp_path, limit=4)  # planned: 3.5 s, 3.5 s, 3.0 s

    assert [f.name for f in files] == ["part-000.mp4", "part-001.mp4", "part-002.mp4"]
    assert all(p.duration <= 4 for p in parts)
    assert [p.duration for p in parts] == [pytest.approx(d, abs=0.1) for d in (3.5, 3.5, 3.0)]
    assert sum(p.duration for p in parts) == pytest.approx(10.0, abs=0.15)


def test_each_part_starts_exactly_where_the_previous_one_ended(clip, tmp_path):
    files, _ = cut(clip, tmp_path, limit=4)

    first_frame = frame_at(files[1], 0)
    match = difference(first_frame, frame_at(clip, 3.52))  # the frame shown at 3.5 s
    assert match < 1
    # Frame-accurate: the frames just before and after match worse.
    assert difference(first_frame, frame_at(clip, 3.48)) > match
    assert difference(first_frame, frame_at(clip, 3.56)) > match


def test_no_sound_is_lost_or_repeated_between_parts(clip, tmp_path):
    files, _ = cut(clip, tmp_path, limit=4)

    one_audio_frame = 1024
    total = sum(audio_samples_of(f) for f in files)
    assert abs(total - audio_samples_of(clip)) <= len(files) * one_audio_frame


def test_picture_and_sound_of_a_part_both_start_at_zero_and_match_in_length(clip, tmp_path):
    files, parts = cut(clip, tmp_path, limit=4)

    for path, part in zip(files, parts):
        assert video_seconds_of(path) == pytest.approx(part.duration, abs=0.06)
        assert streams(path)["video"]["has_b_frames"] == 0  # no reordering delay at the start


def test_parts_are_h264_aac_mp4_that_status_apps_accept(clip, tmp_path):
    path, _ = cut_whole(clip, tmp_path)

    found = streams(path)
    assert found["video"]["codec_name"] == "h264"
    assert found["video"]["pix_fmt"] == "yuv420p"
    assert found["audio"]["codec_name"] == "aac"


def test_landscape_1080p_is_downscaled_to_720p(clips, tmp_path):
    big = make_clip(clips / "landscape.mp4", size="1920x1080", seconds=3)

    _, part = cut_whole(big, tmp_path)

    assert (part.width, part.height) == (1280, 720)


def test_portrait_video_is_downscaled_on_its_short_side(clips, tmp_path):
    portrait = make_clip(clips / "portrait.mp4", size="1080x1920", seconds=3)

    _, part = cut_whole(portrait, tmp_path)

    assert (part.width, part.height) == (720, 1280)


def test_video_already_720p_or_smaller_keeps_its_size(clip, tmp_path):
    _, part = cut_whole(clip, tmp_path)

    assert (part.width, part.height) == (640, 360)


def test_odd_sized_video_is_rounded_to_even_dimensions(clips, tmp_path):
    odd = make_clip(clips / "odd.mp4", size="321x241", seconds=3, pix_fmt="yuv444p")

    _, part = cut_whole(odd, tmp_path)

    assert part.width % 2 == 0 and part.height % 2 == 0
    assert abs(part.width - 321) <= 1 and abs(part.height - 241) <= 1


def test_video_without_audio_is_cut_without_audio(clips, tmp_path):
    silent = make_clip(clips / "silent10.mp4", audio=False)

    _, parts = cut(silent, tmp_path, limit=4)

    assert [p.has_audio for p in parts] == [False, False, False]
    assert [p.duration for p in parts] == [pytest.approx(d, abs=0.1) for d in (3.5, 3.5, 3.0)]


# -- Unusual videos that used to come out too long or broken ---------------------
@pytest.mark.parametrize("rate", ["1", "2/3"])
def test_slideshow_frame_rates_are_cut_as_exactly_as_normal_video(rate, clips, tmp_path):
    slideshow = make_clip(clips / f"slideshow-{rate.replace('/', '_')}.mp4", rate=rate, seconds=12)

    files, parts = cut(slideshow, tmp_path, limit=5)  # planned: 4.5 s, 4.5 s, 3.0 s

    assert all(p.duration <= 5 for p in parts)
    assert [video_seconds_of(f) for f in files] == [
        pytest.approx(d, abs=0.11) for d in (4.5, 4.5, 3.0)
    ]


def test_a_single_still_picture_with_sound_is_cut_into_parts_that_all_show_it(clips, tmp_path):
    still = make_clip(clips / "still.mp4", rate="1/12", seconds=12)  # one frame, 12 s of sound

    files, parts = cut(still, tmp_path, limit=5)

    assert [video_seconds_of(f) for f in files] == [
        pytest.approx(d, abs=0.11) for d in (4.5, 4.5, 3.0)
    ]
    assert all(p.has_audio and p.duration <= 5 for p in parts)
    assert difference(frame_at(files[2], 1), frame_at(still, 0)) < 3  # still the same picture


def test_sound_that_outlasts_the_picture_keeps_the_last_frame_on_screen(clips, tmp_path):
    lopsided = make_clip(clips / "lopsided.mp4", seconds=4, audio_seconds=12)

    files, parts = cut(lopsided, tmp_path, limit=5)

    assert len(files) == 3
    assert [video_seconds_of(f) for f in files] == [
        pytest.approx(d, abs=0.11) for d in (4.5, 4.5, 3.0)
    ]
    assert all(p.has_audio for p in parts)


@pytest.mark.parametrize("extension", ["ts", "avi", "flv", "mkv"])
def test_other_containers_are_cut_as_exactly_as_mp4(extension, clip, clips, tmp_path):
    other = remux(clip, clips / f"clip.{extension}")

    files, parts = cut(other, tmp_path, limit=4)

    assert all(p.duration <= 4 for p in parts)
    assert [p.duration for p in parts] == [pytest.approx(d, abs=0.12) for d in (3.5, 3.5, 3.0)]
    # Other containers time the same frames up to two frames differently from
    # MP4, so part 2 must open on exactly one of the frames around 3.5 s.
    first_frame = frame_at(files[1], 0)
    nearby = [difference(first_frame, frame_at(clip, t)) for t in (3.44, 3.48, 3.52, 3.56)]
    assert min(nearby) < 1
    assert difference(first_frame, frame_at(clip, 3.2)) > 1
    assert difference(first_frame, frame_at(clip, 3.8)) > 1


# -- Size, failure, progress -----------------------------------------------------
def test_bitrate_cap_limits_the_size_of_a_hard_to_compress_part(clips, tmp_path):
    noisy = make_clip(clips / "noisy.mp4", size="1280x720", seconds=6, noise=True)
    (tmp_path / "capped").mkdir()
    (tmp_path / "uncapped").mkdir()

    capped, _ = cut_whole(noisy, tmp_path / "capped", max_video_kbps=300)
    uncapped, _ = cut_whole(noisy, tmp_path / "uncapped", max_video_kbps=20000)

    budget = (300 + 128) * 1000 / 8 * 6  # bytes allowed by the cap over 6 s
    assert capped.stat().st_size <= budget * 1.5
    assert uncapped.stat().st_size > budget * 3


def test_cutting_a_broken_file_raises_cut_error(tmp_path):
    fake = tmp_path / "broken.mp4"
    fake.write_bytes(b"\x00" * 2048)
    info = VideoInfo(duration=10.0, width=640, height=360, has_audio=True, frame_rate="25/1")

    with pytest.raises(CutError):
        asyncio.run(cut_parts(fake, tmp_path, [(0.0, 10.0)], info))


def test_cut_that_runs_past_its_timeout_raises_cut_error(clip, tmp_path):
    info = asyncio.run(probe(clip))

    with pytest.raises(CutError, match="timed out"):
        asyncio.run(cut_parts(clip, tmp_path, [(0.0, 10.0)], info, timeout=0.01))


def test_progress_is_reported_as_a_rising_fraction_up_to_the_end(clip, tmp_path):
    seen = []

    async def remember(fraction):
        seen.append(fraction)

    cut(clip, tmp_path, limit=4, on_progress=remember)

    assert seen, "no progress was reported"
    assert all(0 <= fraction <= 1 for fraction in seen)
    assert seen == sorted(seen)
    assert seen[-1] > 0.9


def test_short_parts_get_the_full_video_bitrate():
    assert video_kbps_cap(30) == 2500
    assert video_kbps_cap(120) == 2500


def test_longest_custom_part_still_fits_the_telegram_send_limit():
    kbps = video_kbps_cap(600) + 128  # video + audio

    assert kbps * 1000 / 8 * 600 <= 50 * 1024 * 1024
