"""COSEM data type tests."""

from __future__ import annotations

import datetime

import construct
import pytest

from han import cosem
from tests import frames

# Each integer type at both ends of its range, and -1 for the signed ones.
INTEGERS = [
    ("integer", frames.integer, -(2**7), 2**7 - 1),
    ("unsigned", frames.unsigned, 0, 2**8 - 1),
    ("long", frames.long, -(2**15), 2**15 - 1),
    ("long-unsigned", frames.long_unsigned, 0, 2**16 - 1),
    ("double-long", frames.double_long, -(2**31), 2**31 - 1),
    ("double-long-unsigned", frames.double_long_unsigned, 0, 2**32 - 1),
    ("long64", frames.long64, -(2**63), 2**63 - 1),
    ("long64-unsigned", frames.long64_unsigned, 0, 2**64 - 1),
]


@pytest.mark.parametrize(
    ("encoded", "expected"),
    [
        pytest.param(encode(value), value, id=f"{name}-{value}")
        for name, encode, low, high in INTEGERS
        for value in sorted({low, high, *([-1] if low < 0 else [])})
    ],
)
def test_field_decodes_each_integer_type_over_its_range(
    encoded: bytes, expected: int
) -> None:
    assert cosem.Field.parse(encoded) == expected


@pytest.mark.parametrize(
    ("encoded", "expected"),
    [
        pytest.param(b"\x00", False, id="false"),
        pytest.param(b"\x01", True, id="true"),
        pytest.param(b"\x02", True, id="two"),
        pytest.param(b"\xff", True, id="ff"),
    ],
)
def test_boolean_reads_any_octet_but_zero_as_true(
    encoded: bytes,
    expected: bool,
) -> None:
    assert cosem.Boolean.parse(encoded) is expected


@pytest.mark.parametrize(
    "type_code",
    [3, 4, 19, 22, 23, 24, 25, 255],
    ids=[
        "boolean",
        "bit-string",
        "compact-array",
        "enum",
        "float32",
        "float64",
        "date-time",
        "255",
    ],
)
def test_field_rejects_type_that_is_not_supported(type_code: int) -> None:
    with pytest.raises(construct.ConstructError):
        cosem.Field.parse(bytes([type_code]) + bytes(8))


def test_field_rejects_value_cut_short() -> None:
    with pytest.raises(construct.ConstructError):
        cosem.Field.parse(b"\x14" + bytes(7))


def date_time_with_clock_status(status: int) -> bytes:
    """A COSEM date-time (2019-12-16 07:59:40, no deviation) with the given clock status."""
    return bytes.fromhex("0c07e30c1001073b28ff8000") + bytes([status])


@pytest.mark.parametrize(
    ("status", "flag"),
    [
        pytest.param(0x01, "invalid_value"),
        pytest.param(0x02, "doubtful_value"),
        pytest.param(0x04, "different_clock_base"),
        pytest.param(0x08, "invalid_clock_status"),
        pytest.param(0x80, "daylight_saving_active"),
    ],
)
def test_clock_status_bit_sets_its_flag_alone(status: int, flag: str) -> None:
    clock_status = cosem.DateTime.parse(
        date_time_with_clock_status(status)
    ).clock_status
    flags = {
        name: value for name, value in clock_status.items() if not name.startswith("_")
    }

    assert flags == {name: int(name == flag) for name in flags}


def test_clock_status_not_specified_is_none() -> None:
    parsed = cosem.DateTime.parse(date_time_with_clock_status(0xFF))

    assert parsed.clock_status is None
    assert parsed.datetime.second == 40


def date_time(
    year: int = 2026,
    month: int = 11,
    day: int = 29,
    day_of_week: int = 7,
    hour: int = 18,
    minute: int = 15,
    second: int = 30,
    hundredths: int = 0xFF,
    deviation: int = -0x8000,
) -> bytes:
    """Encode a COSEM date-time (12 octets with the length octet first)."""
    return (
        b"\x0c"
        + year.to_bytes(2, "big")
        + bytes([month, day, day_of_week, hour, minute, second, hundredths])
        + deviation.to_bytes(2, "big", signed=True)
        + b"\x00"
    )


NOT_A_TIME_POINT = pytest.mark.xfail(
    reason="a date-time that is not a point in time makes the parsing fail", strict=True
)


@pytest.mark.parametrize(
    ("encoded", "part", "value"),
    [
        pytest.param(date_time(year=0xFFFF), "year", None, id="year-not-specified"),
        pytest.param(date_time(month=0xFF), "month", None, id="month-not-specified"),
        pytest.param(date_time(month=0xFD), "month", 0xFD, id="daylight-savings-end"),
        pytest.param(date_time(month=0xFE), "month", 0xFE, id="daylight-savings-begin"),
        pytest.param(date_time(day=0xFF), "day_of_month", None, id="day-not-specified"),
        pytest.param(date_time(day=0xFD), "day_of_month", 0xFD, id="second-last-day"),
        pytest.param(date_time(day=0xFE), "day_of_month", 0xFE, id="last-day"),
        pytest.param(date_time(hour=0xFF), "hour", None, id="hour-not-specified"),
        pytest.param(date_time(minute=0xFF), "minute", None, id="minute-not-specified"),
        pytest.param(date_time(second=0xFF), "second", None, id="second-not-specified"),
    ],
)
@NOT_A_TIME_POINT
def test_date_time_that_is_not_a_point_in_time_has_no_datetime(
    encoded: bytes, part: str, value: int | None
) -> None:
    parsed = cosem.DateTime.parse(encoded)

    assert parsed[part] == value
    assert parsed.datetime is None


def test_date_time_with_day_of_week_not_specified_has_datetime() -> None:
    parsed = cosem.DateTime.parse(date_time(day_of_week=0xFF))

    assert parsed.datetime == datetime.datetime(2026, 11, 29, 18, 15, 30)


@pytest.mark.parametrize(
    "encoded",
    [
        pytest.param(
            date_time(month=1, day=1, hour=0, minute=0, second=0), id="lowest"
        ),
        pytest.param(
            date_time(month=12, day=31, hour=23, minute=59, second=59, hundredths=99),
            id="highest",
        ),
        pytest.param(date_time(deviation=-720), id="deviation-lowest"),
        pytest.param(date_time(deviation=720), id="deviation-highest"),
    ],
)
def test_date_time_at_the_limits_has_datetime(encoded: bytes) -> None:
    assert isinstance(cosem.DateTime.parse(encoded).datetime, datetime.datetime)


OUT_OF_RANGE_IS_ACCEPTED = pytest.mark.xfail(
    raises=pytest.fail.Exception,
    reason="a value out of range is not checked by the date-time itself",
    strict=True,
)


@pytest.mark.parametrize(
    "encoded",
    [
        pytest.param(date_time(month=0), id="month-0"),
        pytest.param(date_time(month=13), id="month-13"),
        pytest.param(date_time(month=0xFC), id="month-reserved"),
        pytest.param(date_time(day=0), id="day-0"),
        pytest.param(date_time(day=32), id="day-32"),
        pytest.param(date_time(day=0xE0), id="day-reserved"),
        pytest.param(
            date_time(day_of_week=0), id="day-of-week-0", marks=OUT_OF_RANGE_IS_ACCEPTED
        ),
        pytest.param(
            date_time(day_of_week=8), id="day-of-week-8", marks=OUT_OF_RANGE_IS_ACCEPTED
        ),
        pytest.param(date_time(hour=24), id="hour-24"),
        pytest.param(date_time(minute=60), id="minute-60"),
        pytest.param(date_time(second=60), id="second-60"),
        pytest.param(date_time(hundredths=100), id="hundredths-100"),
        pytest.param(
            date_time(deviation=-721),
            id="deviation-below",
            marks=OUT_OF_RANGE_IS_ACCEPTED,
        ),
        pytest.param(
            date_time(deviation=721),
            id="deviation-above",
            marks=OUT_OF_RANGE_IS_ACCEPTED,
        ),
    ],
)
def test_date_time_out_of_range_is_rejected(encoded: bytes) -> None:
    with pytest.raises((construct.ConstructError, ValueError)):
        cosem.DateTime.parse(encoded)


def test_date_that_does_not_exist_is_rejected() -> None:
    with pytest.raises((construct.ConstructError, ValueError)):
        cosem.DateTime.parse(date_time(month=2, day=30))


def test_octet_string_of_twelve_characters_is_text() -> None:
    assert cosem.Field.parse(b"\x09\x0cABCDEFGHIJKL") == "ABCDEFGHIJKL"
