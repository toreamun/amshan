"""Autodecoder tests."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

import construct
import pytest

import tests.test_aidon
import tests.test_dlde
import tests.test_kaifa
import tests.test_kamstrup
from han import autodecoder
from han.autodecoder import AutoDecoder
from han.dlde import DataReadout
from tests import frames

# Known payloads and the decoder that should decode each.
KNOWN_PAYLOADS: list[list[object]] = [
    ["Kamstrup_frame", tests.test_kamstrup.no_list_1_three_phase],
    [
        "Kamstrup_notification_body",
        bytes.fromhex(tests.test_kamstrup.NOTIFICATION_BODY_NO_LIST_1_THREE_PHASE),
    ],
    ["Kamstrup_frame", tests.test_kamstrup.no_list_2_single_phase],
    [
        "Kamstrup_notification_body",
        bytes.fromhex(tests.test_kamstrup.NOTIFICATION_BODY_NO_LIST_2_SINGLE_PHASE),
    ],
    ["Kamstrup_frame", tests.test_kamstrup.no_list_2_three_phase],
    [
        "Kamstrup_notification_body",
        bytes.fromhex(tests.test_kamstrup.NOTIFICATION_BODY_NO_LIST_2_THREE_PHASE),
    ],
    ["Kamstrup_frame", tests.test_kamstrup.no_list_1_single_phase_real_sample],
    [
        "Kamstrup_notification_body",
        bytes.fromhex(
            tests.test_kamstrup.NOTIFICATION_BODY_NO_LIST_1_SINGLE_PHASE_REAL_SAMPLE
        ),
    ],
    ["Kamstrup_frame", tests.test_kamstrup.no_list_2_single_phase_real_sample],
    [
        "Kamstrup_notification_body",
        bytes.fromhex(
            tests.test_kamstrup.NOTIFICATION_BODY_NO_LIST_2_SINGLE_PHASE_REAL_SAMPLE
        ),
    ],
    ["Aidon_frame", tests.test_aidon.no_list_1],
    [
        "Aidon_notification_body",
        bytes.fromhex(tests.test_aidon.NOTIFICATION_BODY_NO_LIST_1),
    ],
    ["Aidon_frame", tests.test_aidon.no_list_2],
    [
        "Aidon_notification_body",
        bytes.fromhex(tests.test_aidon.NOTIFICATION_BODY_NO_LIST_2),
    ],
    ["Aidon_frame", tests.test_aidon.no_list_3],
    [
        "Aidon_notification_body",
        bytes.fromhex(tests.test_aidon.NOTIFICATION_BODY_NO_LIST_3),
    ],
    ["Aidon_frame", tests.test_aidon.se_list],
    [
        "Aidon_notification_body",
        bytes.fromhex(tests.test_aidon.NOTIFICATION_BODY_SE_LIST),
    ],
    ["Kaifa_frame", tests.test_kaifa.no_list_1],
    [
        "Kaifa_notification_body",
        bytes.fromhex(tests.test_kaifa.NOTIFICATION_BODY_NO_LIST_1),
    ],
    ["Kaifa_frame", tests.test_kaifa.no_list_2],
    [
        "Kaifa_notification_body",
        bytes.fromhex(tests.test_kaifa.NOTIFICATION_BODY_NO_LIST_2),
    ],
    ["Kaifa_frame", tests.test_kaifa.no_list_3],
    [
        "Kaifa_notification_body",
        bytes.fromhex(tests.test_kaifa.NOTIFICATION_BODY_NO_LIST_3),
    ],
    ["Kaifa_frame", tests.test_kaifa.se_list],
    [
        "Kaifa_notification_body",
        bytes.fromhex(tests.test_kaifa.NOTIFICATION_BODY_SE_LIST),
    ],
]


@pytest.mark.parametrize("expected_decoder,llc_pdu", KNOWN_PAYLOADS)
def test_decode_frame(expected_decoder: str, llc_pdu: bytes) -> None:
    """Test AutoDecoder."""
    decoder = autodecoder.AutoDecoder()
    assert decoder.previous_success_decoder is None

    decoded = decoder.decode_message_payload(llc_pdu)
    assert decoder.previous_success_decoder == expected_decoder
    assert isinstance(decoded, dict)

    decoded = decoder.decode_message_payload(bytes([1, 2, 3, 4, 5]))
    assert decoded is None
    assert decoder.previous_success_decoder == expected_decoder


def test_decode_message() -> None:
    """Test AutoDecoder."""
    decoder = autodecoder.AutoDecoder()
    decoded = decoder.decode_message(
        DataReadout(tests.test_dlde.EXAMPLE_DATA_A_LANDISGYR_360)
    )
    assert decoded


@pytest.mark.xfail(reason="trailing bytes after the message are ignored", strict=True)
def test_payload_with_trailing_garbage_is_not_decoded() -> None:
    body = frames.aidon_list(
        frames.aidon_register("1.0.1.7.0.255", frames.double_long_unsigned(42), 0, 27)
    )

    assert AutoDecoder().decode_message_payload(body + b"\xde\xad\xbe\xef") is None


@pytest.mark.xfail(reason="truncated Aidon message is decoded as Kaifa", strict=True)
def test_truncated_aidon_message_is_not_decoded() -> None:
    # list version element only, from a public issue
    fragment = bytes.fromhex("020209060101000281ff0a0b4149444f4e5f5630303031")

    assert AutoDecoder().decode_message_payload(fragment) is None


# Robustness of AutoDecoder and its choice of decoder.

KAIFA_HEADER = (
    frames.LLC
    + bytes.fromhex("0f40000000")  # APDU: tag, LongInvokeIdAndPriority
    + bytes.fromhex("090c07ea0b1c06120f1eff800000")  # APDU: DateTime
)
HEADER_WITHOUT_TIME = frames.LLC + bytes.fromhex("0f40000000") + b"\x00"
KAMSTRUP_HEADER = tests.test_kamstrup.KAMSTRUP_HEADER


def octet_string(text: str) -> bytes:
    """Encode text as a COSEM octet-string, as Kaifa does."""
    data = text.encode("ascii")
    return b"\x09" + bytes([len(data)]) + data


def cosem_date_time(second: int = 30, clock_status: int = 0) -> bytes:
    """Encode a COSEM date-time as octet-string (2026-11-28 18:15, no deviation)."""
    return (
        b"\x09\x0c"
        + bytes.fromhex("07ea0b1c06120f")
        + bytes([second, 0xFF, 0x80, 0x00, clock_status])
    )


def kaifa_list(*elements: bytes) -> bytes:
    """Encode a Kaifa list (structure of values without OBIS codes)."""
    return b"\x02" + bytes([len(elements)]) + b"".join(elements)


def kaifa_list_2_single_phase(current: bytes) -> bytes:
    return kaifa_list(
        octet_string("KFM_001"),
        octet_string("6970631400000001"),
        octet_string("MA304H3E"),
        frames.double_long_unsigned(1234),
        frames.double_long_unsigned(0),
        frames.double_long_unsigned(0),
        frames.double_long_unsigned(56),
        current,
        frames.double_long_unsigned(2301),
    )


KAIFA_LIST_1 = KAIFA_HEADER + kaifa_list(frames.double_long_unsigned(1234))
KAIFA_LIST_2 = KAIFA_HEADER + kaifa_list_2_single_phase(
    frames.double_long_unsigned(5432)
)
# List with OBIS codes and no time in the APDU header, as Kaifa sends in Sweden.
KAIFA_OBIS_LIST = (
    HEADER_WITHOUT_TIME
    + b"\x02\x04"
    + frames.obis("1.0.1.7.0.255")
    + frames.double_long_unsigned(1234)
    + frames.obis("1.0.2.7.0.255")
    + frames.double_long_unsigned(0)
)
KAMSTRUP_LIST = tests.test_kamstrup.no_list_1_three_phase


def test_synthetic_kaifa_lists_are_decoded() -> None:
    assert AutoDecoder().decode_message_payload(KAIFA_LIST_1) == {
        "meter_manufacturer": "Kaifa",
        "meter_datetime": datetime(2026, 11, 28, 18, 15, 30),
        "active_power_import": 1234,
    }
    list_2 = AutoDecoder().decode_message_payload(KAIFA_LIST_2)
    assert list_2 is not None
    assert list_2["meter_manufacturer"] == "Kaifa"
    assert list_2["current_l1"] == 5.432
    assert AutoDecoder().decode_message_payload(KAIFA_OBIS_LIST) == {
        "meter_manufacturer": "Kaifa",
        "active_power_import": 1234,
        "active_power_export": 0,
    }


@pytest.mark.xfail(
    reason="Kamstrup decoder accepts Kaifa lists, and the previous decoder is tried first",
    strict=True,
    raises=AssertionError,
)
@pytest.mark.parametrize(
    "payload", [KAIFA_LIST_1, KAIFA_LIST_2], ids=["list-1", "list-2"]
)
def test_kaifa_list_is_decoded_as_kaifa_after_kamstrup_success(payload: bytes) -> None:
    decoder = AutoDecoder()
    assert decoder.decode_message_payload(KAMSTRUP_LIST) is not None
    assert decoder.previous_success_decoder == "Kamstrup_frame"

    decoded = decoder.decode_message_payload(payload)

    assert decoded is not None
    assert decoded["meter_manufacturer"] == "Kaifa"
    assert decoded["active_power_import"] == 1234
    assert decoder.previous_success_decoder == "Kaifa_frame"


@pytest.mark.xfail(
    reason="an exception from the decoder tried first stops AutoDecoder",
    strict=True,
    raises=AttributeError,
)
def test_kaifa_obis_list_is_decoded_after_kamstrup_success() -> None:
    decoder = AutoDecoder()
    assert decoder.decode_message_payload(KAMSTRUP_LIST) is not None

    decoded = decoder.decode_message_payload(KAIFA_OBIS_LIST)

    assert decoded is not None
    assert decoded["meter_manufacturer"] == "Kaifa"
    assert decoded["active_power_import"] == 1234


def kaifa_list_3_single_phase_with_number_as_time() -> bytes:
    values = [frames.double_long_unsigned(0)] * 11
    return KAIFA_HEADER + kaifa_list(
        octet_string("KFM_001"),
        octet_string("6970631400000001"),
        octet_string("MA304H3E"),
        *values,
    )


def xfail_param(payload: bytes, raises: type[Exception], test_id: str) -> object:
    return pytest.param(
        payload,
        marks=pytest.mark.xfail(
            reason=f"{raises.__name__} from a decoder is not caught by AutoDecoder",
            strict=True,
            raises=raises,
        ),
        id=test_id,
    )


MALFORMED_PAYLOADS = [
    xfail_param(
        KAMSTRUP_HEADER
        + tests.test_kamstrup.kamstrup_body(
            "6841131BN243101040",
            frames.obis("1.1.13.7.0.255") + frames.long_unsigned(99),
        ),
        KeyError,
        "kamstrup-unknown-obis",
    ),
    xfail_param(
        frames.LLC
        + bytes.fromhex("0f40000000")
        + cosem_date_time(second=0xFF)
        + kaifa_list(frames.double_long_unsigned(1234)),
        TypeError,
        "second-not-specified",
    ),
    xfail_param(
        KAIFA_HEADER
        + kaifa_list(
            frames.double_long_unsigned(1234), frames.double_long_unsigned(1234)
        ),
        IndexError,
        "kaifa-unknown-list-length",
    ),
    # The form of two frames in a public capture (smartmeter-obis issue 16).
    xfail_param(
        HEADER_WITHOUT_TIME + kaifa_list(frames.double_long_unsigned(1234)),
        AttributeError,
        "kaifa-no-time-in-apdu",
    ),
    xfail_param(
        KAIFA_HEADER + kaifa_list_2_single_phase(current=b"\x00"),
        TypeError,
        "kaifa-null-data-value",
    ),
    xfail_param(
        kaifa_list_3_single_phase_with_number_as_time(),
        AttributeError,
        "kaifa-number-as-time",
    ),
]


@pytest.mark.parametrize("payload", MALFORMED_PAYLOADS)
def test_malformed_payload_does_not_raise(payload: bytes) -> None:
    decoded = AutoDecoder().decode_message_payload(payload)

    assert decoded is None or isinstance(decoded, dict)


@pytest.mark.xfail(
    reason="OverflowError from the P1 decoder is not caught by AutoDecoder",
    strict=True,
    raises=OverflowError,
)
def test_p1_value_out_of_float_range_does_not_raise() -> None:
    assert AutoDecoder().decode_message_payload(b"1-0:1.7.0(1e999*kW)\r\n") is None


def _accepting_decoders(payload: bytes) -> list[str]:
    """Run each decoder directly. Others may only reject with the expected errors."""
    accepted = []
    for name, decoder in AutoDecoder.payload_decoder_functions:
        try:
            decoder(payload)
        except (construct.ConstructError, ValueError):
            continue
        accepted.append(name)
    return accepted


@pytest.mark.xfail(
    reason="decoders accept lists of other manufacturers or raise other errors",
    strict=True,
)
def test_each_known_payload_is_accepted_by_exactly_one_decoder() -> None:
    payloads = [(str(name), bytes(payload)) for name, payload in KNOWN_PAYLOADS]  # type: ignore[call-overload]
    payloads += [
        ("Kaifa_frame", KAIFA_LIST_1),
        ("Kaifa_frame", KAIFA_LIST_2),
        ("Kaifa_frame", KAIFA_OBIS_LIST),
    ]

    accepted = {payload.hex(): _accepting_decoders(payload) for _, payload in payloads}

    assert accepted == {payload.hex(): [name] for name, payload in payloads}


def _fake_decoder(name: str, accepts: set[bytes]) -> Callable[[bytes], Any]:
    def decode(payload: bytes) -> dict[str, Any]:
        if payload not in accepts:
            raise ValueError(name)
        return {"decoder": name}

    return decode


def _raising_decoder(exception: BaseException) -> Callable[[bytes], Any]:
    def decode(_payload: bytes) -> dict[str, Any]:
        raise exception

    return decode


@pytest.mark.xfail(reason="unexpected errors are not caught and logged", strict=True)
def test_unexpected_error_is_logged_as_warning_once_then_debug(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        AutoDecoder,
        "payload_decoder_functions",
        [("Broken_frame", _raising_decoder(AttributeError("bug")))],
    )
    decoder = AutoDecoder()

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert decoder.decode_message_payload(b"x") is None
        assert decoder.decode_message_payload(b"x") is None

    levels = [r.levelno for r in caplog.records if "Broken_frame" in r.getMessage()]
    assert levels == [logging.WARNING, logging.DEBUG]


@pytest.mark.parametrize("exception", [MemoryError(), RecursionError()])
def test_memory_and_recursion_errors_are_not_caught(
    monkeypatch: pytest.MonkeyPatch, exception: BaseException
) -> None:
    monkeypatch.setattr(
        AutoDecoder,
        "payload_decoder_functions",
        [("Broken_frame", _raising_decoder(exception))],
    )

    with pytest.raises(type(exception)):
        AutoDecoder().decode_message_payload(b"x")


@pytest.mark.xfail(reason="the first decoder that accepts is used", strict=True)
def test_ambiguous_payload_is_decoded_by_the_family_last_known(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        AutoDecoder,
        "payload_decoder_functions",
        [
            ("A_frame", _fake_decoder("A_frame", {b"both"})),
            ("B_frame", _fake_decoder("B_frame", {b"both"})),
            ("B_notification_body", _fake_decoder("B_notification_body", {b"b"})),
        ],
    )
    decoder = AutoDecoder()

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert decoder.decode_message_payload(b"both") == {"decoder": "A_frame"}
        assert decoder.decode_message_payload(b"b") == {
            "decoder": "B_notification_body"
        }
        assert decoder.decode_message_payload(b"both") == {"decoder": "B_frame"}

    ambiguous = [r.levelno for r in caplog.records if "A_frame" in r.getMessage()]
    assert ambiguous == [logging.WARNING, logging.DEBUG]
