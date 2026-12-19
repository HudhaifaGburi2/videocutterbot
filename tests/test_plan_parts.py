"""Split maths: a duration and a status limit become (start, length) parts."""

import pytest

from cutter import plan_parts


def test_video_within_limit_is_one_whole_part():
    assert plan_parts(42.0, limit=90) == [(0.0, 42.0)]


def test_video_exactly_at_limit_is_one_whole_part():
    assert plan_parts(90.0, limit=90) == [(0.0, 90.0)]


def test_long_video_is_cut_into_parts_half_a_second_under_the_limit():
    parts = plan_parts(200.0, limit=90)

    assert parts == [
        (0.0, pytest.approx(89.5)),
        (pytest.approx(89.5), pytest.approx(89.5)),
        (pytest.approx(179.0), pytest.approx(21.0)),
    ]


def test_exact_multiple_of_part_length_has_no_empty_last_part():
    parts = plan_parts(179.0, limit=90)

    assert [length for _, length in parts] == [pytest.approx(89.5)] * 2


def test_tail_shorter_than_three_seconds_is_shared_with_the_previous_part():
    # 180 s at a 90 s limit would otherwise end in a useless 1-second clip.
    parts = plan_parts(180.0, limit=90)

    assert [length for _, length in parts] == [
        pytest.approx(89.5),
        pytest.approx(45.25),
        pytest.approx(45.25),
    ]


def test_video_barely_over_the_limit_is_split_in_two_halves():
    parts = plan_parts(90.2, limit=90)

    assert [length for _, length in parts] == [pytest.approx(45.1)] * 2


@pytest.mark.parametrize("limit", [5, 30, 60, 90, 120, 600])
@pytest.mark.parametrize("duration", [5.01, 31.0, 59.9, 90.0, 180.0, 359.7, 900.0])
def test_parts_are_contiguous_cover_the_video_and_respect_the_limit(duration, limit):
    parts = plan_parts(duration, limit=limit)

    position = 0.0
    for start, length in parts:
        assert start == pytest.approx(position)
        assert 0 < length <= limit
        position += length
    assert position == pytest.approx(duration)
    if len(parts) > 1:
        assert all(length <= limit - 0.5 + 1e-9 for _, length in parts)


def test_limit_not_longer_than_the_safety_margin_is_rejected():
    with pytest.raises(ValueError):
        plan_parts(100.0, limit=0.5)
