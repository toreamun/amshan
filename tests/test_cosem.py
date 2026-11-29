"""COSEM data type tests."""

from __future__ import annotations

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


CLOCK_STATUS_BITS_REVERSED = pytest.mark.xfail(
    reason="the clock status bits are read in reverse order", strict=True
)


@pytest.mark.parametrize(
    ("status", "flag"),
    [
        pytest.param(0x01, "invalid_value", marks=CLOCK_STATUS_BITS_REVERSED),
        pytest.param(0x02, "doubtful_value", marks=CLOCK_STATUS_BITS_REVERSED),
        pytest.param(0x04, "different_clock_base", marks=CLOCK_STATUS_BITS_REVERSED),
        pytest.param(0x08, "invalid_clock_status", marks=CLOCK_STATUS_BITS_REVERSED),
        pytest.param(0x80, "daylight_saving_active", marks=CLOCK_STATUS_BITS_REVERSED),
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


@pytest.mark.xfail(
    reason="a clock status of 0xFF is read as all flags set", strict=True
)
def test_clock_status_not_specified_is_none() -> None:
    parsed = cosem.DateTime.parse(date_time_with_clock_status(0xFF))

    assert parsed.clock_status is None
    assert parsed.datetime.second == 40
