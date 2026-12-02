"""COSEM data type tests."""

from __future__ import annotations

import datetime
import logging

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


CLOCK_STATUS_FLAGS = (
    "invalid_value",
    "doubtful_value",
    "different_clock_base",
    "invalid_clock_status",
    "daylight_saving_active",
)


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

    assert flags == {name: int(name == flag) for name in CLOCK_STATUS_FLAGS}


def test_clock_status_not_specified_is_none() -> None:
    # Terminated: the clock status octet is read, so nothing is left.
    parsed, _ = construct.Sequence(cosem.DateTime, construct.Terminated).parse(
        date_time_with_clock_status(0xFF)
    )

    assert parsed.clock_status is None
    assert parsed.datetime.second == 40


@pytest.mark.parametrize(
    ("encoded", "part", "value"),
    [
        pytest.param(
            frames.date_time(year=0xFFFF), "year", None, id="year-not-specified"
        ),
        pytest.param(
            frames.date_time(month=0xFF), "month", None, id="month-not-specified"
        ),
        pytest.param(
            frames.date_time(month=0xFD), "month", 0xFD, id="daylight-savings-end"
        ),
        pytest.param(
            frames.date_time(month=0xFE), "month", 0xFE, id="daylight-savings-begin"
        ),
        pytest.param(
            frames.date_time(day=0xFF), "day_of_month", None, id="day-not-specified"
        ),
        pytest.param(
            frames.date_time(day=0xFD), "day_of_month", 0xFD, id="second-last-day"
        ),
        pytest.param(frames.date_time(day=0xFE), "day_of_month", 0xFE, id="last-day"),
        pytest.param(
            frames.date_time(hour=0xFF), "hour", None, id="hour-not-specified"
        ),
        pytest.param(
            frames.date_time(minute=0xFF), "minute", None, id="minute-not-specified"
        ),
        pytest.param(
            frames.date_time(second=0xFF), "second", None, id="second-not-specified"
        ),
    ],
)
def test_date_time_that_is_not_a_point_in_time_has_no_datetime(
    encoded: bytes, part: str, value: int | None
) -> None:
    parsed = cosem.DateTime.parse(encoded)

    assert parsed[part] == value
    assert parsed.datetime is None


def test_date_time_with_day_of_week_not_specified_has_datetime() -> None:
    parsed = cosem.DateTime.parse(frames.date_time(day_of_week=0xFF))

    assert parsed.day_of_week is None
    assert parsed.datetime == datetime.datetime(2026, 11, 29, 18, 15, 30)


@pytest.mark.parametrize(
    "encoded",
    [
        pytest.param(
            frames.date_time(month=1, day=1, hour=0, minute=0, second=0), id="lowest"
        ),
        pytest.param(
            frames.date_time(
                month=12, day=31, hour=23, minute=59, second=59, hundredths=99
            ),
            id="highest",
        ),
        pytest.param(frames.date_time(deviation=-720), id="deviation-lowest"),
        pytest.param(frames.date_time(deviation=720), id="deviation-highest"),
    ],
)
def test_date_time_at_the_limits_has_datetime(encoded: bytes) -> None:
    assert isinstance(cosem.DateTime.parse(encoded).datetime, datetime.datetime)


# Out of the ranges of 4.1.6.1, also together with a part not specified.
OUT_OF_RANGE = [
    pytest.param(frames.date_time(month=0), id="month-0"),
    pytest.param(frames.date_time(month=13), id="month-13"),
    pytest.param(frames.date_time(month=0xFC), id="month-reserved"),
    pytest.param(frames.date_time(day=0), id="day-0"),
    pytest.param(frames.date_time(day=32), id="day-32"),
    pytest.param(frames.date_time(day=0xE0), id="day-reserved-lowest"),
    pytest.param(frames.date_time(day=0xFC), id="day-reserved-highest"),
    pytest.param(frames.date_time(hour=24), id="hour-24"),
    pytest.param(frames.date_time(minute=60), id="minute-60"),
    pytest.param(frames.date_time(second=60), id="second-60"),
    pytest.param(frames.date_time(hundredths=100), id="hundredths-100"),
    pytest.param(frames.date_time(deviation=-721), id="deviation-below"),
    pytest.param(frames.date_time(deviation=721), id="deviation-above"),
    pytest.param(frames.date_time(month=13, hour=0xFF), id="month-13-hour-ns"),
    pytest.param(frames.date_time(day=32, year=0xFFFF), id="day-32-year-ns"),
    pytest.param(frames.date_time(hour=24, second=0xFF), id="hour-24-second-ns"),
]


@pytest.mark.parametrize("encoded", OUT_OF_RANGE)
def test_date_time_out_of_range_has_no_datetime(encoded: bytes) -> None:
    assert cosem.DateTime.parse(encoded).datetime is None


@pytest.mark.parametrize("encoded", OUT_OF_RANGE)
def test_field_reads_a_date_time_out_of_range_without_point_in_time(
    encoded: bytes,
) -> None:
    # Not ASCII, so not text: read as a date-time that is not a point in time.
    value = cosem.Field.parse(b"\x09" + encoded)

    assert value.datetime is None


@pytest.mark.parametrize(
    "encoded",
    [
        pytest.param(frames.date_time(day_of_week=0), id="day-of-week-0"),
        pytest.param(frames.date_time(day_of_week=8), id="day-of-week-8"),
        pytest.param(frames.date_time(day_of_week=0xFE), id="day-of-week-0xfe"),
    ],
)
def test_day_of_week_does_not_matter_for_the_time(encoded: bytes) -> None:
    assert cosem.DateTime.parse(encoded).datetime == datetime.datetime(
        2026, 11, 29, 18, 15, 30
    )


def test_day_of_week_not_matching_the_date_is_not_checked() -> None:
    # 2026-11-29 is a Sunday. Blue Book calls a day of week that does not match the date
    # an error, but the day of week is not needed for the time.
    parsed = cosem.DateTime.parse(frames.date_time(day_of_week=1))

    assert parsed.datetime == datetime.datetime(2026, 11, 29, 18, 15, 30)


@pytest.mark.parametrize(
    "encoded",
    [
        pytest.param(frames.date_time(year=2024, month=2, day=29), id="2024-02-29"),
        pytest.param(frames.date_time(month=11, day=30), id="11-30"),
        pytest.param(frames.date_time(year=1), id="year-1"),
        pytest.param(frames.date_time(year=9999), id="year-9999"),
    ],
)
def test_date_time_at_the_limits_of_the_calendar_has_datetime(encoded: bytes) -> None:
    assert cosem.DateTime.parse(encoded).datetime is not None


@pytest.mark.parametrize(
    "encoded",
    [
        pytest.param(frames.date_time(year=2025, month=2, day=29), id="2025-02-29"),
        pytest.param(frames.date_time(year=2100, month=2, day=29), id="2100-02-29"),
        pytest.param(frames.date_time(month=2, day=30), id="02-30"),
        pytest.param(frames.date_time(month=11, day=31), id="11-31"),
        pytest.param(frames.date_time(year=0), id="year-0"),
        pytest.param(frames.date_time(year=10000), id="year-10000"),
        pytest.param(frames.date_time(year=0xFFFE), id="year-0xfffe"),
    ],
)
def test_date_time_that_python_cannot_hold_has_no_datetime(encoded: bytes) -> None:
    assert cosem.DateTime.parse(encoded).datetime is None


def test_octet_string_of_twelve_characters_is_text() -> None:
    assert cosem.Field.parse(b"\x09\x0cABCDEFGHIJKL") == "ABCDEFGHIJKL"


@pytest.mark.parametrize(
    "status",
    [0x00, 0x02, 0x04, 0x08, 0x80, 0xFE, 0xFF],
    ids=lambda status: f"0x{status:02x}",
)
def test_date_time_with_clock_status_that_is_not_invalid_has_datetime(
    status: int,
) -> None:
    parsed = cosem.DateTime.parse(frames.date_time(clock_status=status))

    assert parsed.datetime == datetime.datetime(2026, 11, 29, 18, 15, 30)


@pytest.mark.parametrize(
    "status",
    [0x01, 0x03, 0x05, 0x09, 0x81, 0x7F],
    ids=lambda status: f"0x{status:02x}",
)
def test_date_time_with_invalid_clock_has_no_datetime(status: int) -> None:
    # As sent by a meter whose clock is not set: 2000-01-01 with "invalid value".
    parsed = cosem.DateTime.parse(
        frames.date_time(year=2000, month=1, day=1, clock_status=status)
    )

    assert parsed.clock_status.invalid_value == 1
    assert parsed.datetime is None


def test_clock_status_one_below_not_specified_has_flags() -> None:
    parsed = cosem.DateTime.parse(frames.date_time(clock_status=0xFE))

    assert parsed.clock_status.daylight_saving_active == 1
    assert parsed.clock_status.invalid_value == 0
    assert parsed.datetime is not None


@pytest.mark.parametrize(
    "value",
    [5, "text", construct.Container(year=2026)],
    ids=["number", "text", "container-without-datetime"],
)
def test_date_time_value_rejects_what_is_not_a_date_time(value: object) -> None:
    with pytest.raises(ValueError, match="Not a COSEM date-time"):
        cosem._date_time_value(value)


@pytest.mark.parametrize(
    ("clock_status", "message"),
    [(0x01, "clock status says invalid")],
    ids=["invalid"],
)
def test_date_time_value_logs_why_at_debug_level(
    caplog: pytest.LogCaptureFixture, clock_status: int, message: str
) -> None:
    parsed = cosem.DateTime.parse(frames.date_time(clock_status=clock_status))

    with caplog.at_level(logging.DEBUG, logger="han.cosem"):
        cosem._date_time_value(parsed)

    (record,) = caplog.records
    assert record.levelno == logging.DEBUG
    assert message in record.getMessage()


def test_field_reads_null_data_as_one_octet() -> None:
    two = construct.Struct("a" / cosem.Field, "b" / cosem.Field)

    assert two.parse(b"\x00\x00") == construct.Container(a=None, b=None)
    assert two.parse(b"\x00\x06\x00\x00\x00\x05") == construct.Container(a=None, b=5)


@pytest.mark.parametrize("year", [1, 9999])
def test_field_reads_date_time_at_the_limits_of_the_year(year: int) -> None:
    value = cosem.Field.parse(b"\x09" + frames.date_time(year=year))

    assert value.datetime.year == year


@pytest.mark.parametrize("year", [0, 10000])
def test_field_reads_ascii_octet_string_with_impossible_year_as_text(year: int) -> None:
    # Every octet below 0x80 (hundredths 0, deviation 0), so it can be text.
    encoded = frames.date_time(
        year=year, day_of_week=1, hundredths=0, deviation=0, clock_status=0
    )

    assert isinstance(cosem.Field.parse(b"\x09" + encoded), str)


def test_field_reads_octet_string_with_impossible_year_as_text() -> None:
    # Twelve ASCII octets (with control characters) that are in range except the year.
    encoded = bytes.fromhex("0c414201020603040506000000")

    assert isinstance(cosem.Field.parse(b"\x09" + encoded), str)


@pytest.mark.parametrize(
    "encoded",
    [
        pytest.param(frames.date_time(minute=60), id="minute-60"),
        pytest.param(frames.date_time(year=0), id="year-0"),
        pytest.param(frames.date_time(year=10000), id="year-10000"),
    ],
)
def test_field_reads_date_time_that_is_not_text_without_point_in_time(
    encoded: bytes,
) -> None:
    value = cosem.Field.parse(b"\x09" + encoded)

    assert value.datetime is None


def test_field_reads_date_time_with_year_not_specified_without_point_in_time() -> None:
    value = cosem.Field.parse(b"\x09" + frames.date_time(year=0xFFFF))

    assert value.year is None
    assert value.datetime is None


def test_date_time_value_logs_a_doubtful_time_at_debug_level(
    caplog: pytest.LogCaptureFixture,
) -> None:
    parsed = cosem.DateTime.parse(frames.date_time(clock_status=0x02))

    with caplog.at_level(logging.DEBUG, logger="han.cosem"):
        time = cosem._date_time_value(parsed)

    assert time == datetime.datetime(2026, 11, 29, 18, 15, 30)
    (record,) = caplog.records
    assert record.levelno == logging.DEBUG
    assert "is doubtful" in record.getMessage()


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (b"\xdb\x08", True),
        (b"\xe6\xe7\x00\xdb\x08", True),
        (b"\xe6\xe6\x00\xdb\x08", True),
        (b"\x0f\x40\x00\x00\x00", False),
        (b"\xe6\xe7\x00\x0f\x40", False),
        (b"\xe6\xe7\x01\xdb\x08", False),
        (b"\x00\x00\x00\xdb\x08", False),
        (b"\xdb", True),
        (b"\xe6\xe7\x00", False),
        (b"\xe6\xe6\x00", False),
        (b"\xe7\xe6\x00\xdb\x08", False),
        (b"\x0f\x40\x00\x00\x00\xdb", False),
        (b"", False),
    ],
)
def test_is_general_glo_ciphering(payload: bytes, expected: bool) -> None:
    assert cosem._is_general_glo_ciphering(payload) is expected


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("OctedStringText", "OctetStringText"),
        ("ObisCodeOctedStringField", "ObisCodeOctetStringField"),
        ("OctedStringTextField", "OctetStringTextField"),
    ],
)
def test_misspelled_names_are_deprecated(old: str, new: str) -> None:
    with pytest.warns(DeprecationWarning, match=rf"han\.cosem\.{old}.*amshan 3\.0"):
        value = getattr(cosem, old)

    assert value is getattr(cosem, new)


def test_an_unknown_name_in_cosem_is_still_an_error() -> None:
    with pytest.raises(AttributeError, match="no attribute 'Typo'"):
        cosem.Typo  # type: ignore[attr-defined] # noqa: B018
