"""Autodecoder tests."""

from __future__ import annotations

import contextlib
import gc
import importlib.util
import logging
import sys
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any, NoReturn

import construct
import pytest

import tests.test_aidon
import tests.test_dlde
import tests.test_kaifa
import tests.test_kamstrup
from han import aidon, autodecoder, kaifa, kamstrup, protection
from han.autodecoder import AutoDecoder
from han.common import DlmsMessage
from han.dlde import DataReadout
from han.hdlc import HdlcFrameReader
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


def test_payload_with_trailing_garbage_is_not_decoded() -> None:
    body = frames.aidon_list(
        frames.aidon_register("1.0.1.7.0.255", frames.double_long_unsigned(42), 0, 27)
    )

    assert AutoDecoder().decode_message_payload(body + b"\xde\xad\xbe\xef") is None


def test_truncated_aidon_message_is_not_decoded() -> None:
    # list version element only, from a public issue
    fragment = bytes.fromhex("020209060101000281ff0a0b4149444f4e5f5630303031")

    assert AutoDecoder().decode_message_payload(fragment) is None


# Robustness of AutoDecoder and its choice of decoder.

KAMSTRUP_HEADER = tests.test_kamstrup.KAMSTRUP_HEADER


def cosem_date_time(second: int = 30, clock_status: int = 0) -> bytes:
    """Encode a COSEM date-time as octet-string (2026-11-28 18:15, no deviation)."""
    return b"\x09" + frames.date_time(
        day=28, day_of_week=6, second=second, clock_status=clock_status
    )


def kaifa_message(*elements: bytes) -> bytes:
    """A Kaifa list (structure of values without OBIS codes) with a time stamp."""
    return frames.data_notification(frames.structure(*elements), cosem_date_time())


# List version, meter id and meter type, first in Kaifa lists 2 and 3.
KAIFA_LIST_START = (
    frames.octet_string("KFM_001"),
    frames.octet_string("6970631400000001"),
    frames.octet_string("MA304H3E"),
)


def kaifa_list_2_single_phase(current: bytes) -> bytes:
    return kaifa_message(
        *KAIFA_LIST_START,
        frames.double_long_unsigned(1234),
        frames.double_long_unsigned(0),
        frames.double_long_unsigned(0),
        frames.double_long_unsigned(56),
        current,
        frames.double_long_unsigned(2301),
    )


KAIFA_LIST_1 = kaifa_message(frames.double_long_unsigned(1234))
KAIFA_LIST_2 = kaifa_list_2_single_phase(frames.double_long_unsigned(5432))
# List with OBIS codes and no time in the APDU header, as Kaifa sends in Sweden.
KAIFA_OBIS_LIST = frames.data_notification(
    b"\x02\x04"
    + frames.obis("1.0.1.7.0.255")
    + frames.double_long_unsigned(1234)
    + frames.obis("1.0.2.7.0.255")
    + frames.double_long_unsigned(0)
)
KAMSTRUP_LIST = tests.test_kamstrup.no_list_1_three_phase
# Seen in a Swedish Kaifa MA304T4 frame: the energy totals of list 3 as long64-unsigned.
KAIFA_LIST_3_WITH_64_BIT_ENERGY = kaifa_message(
    *KAIFA_LIST_START,
    *[frames.double_long_unsigned(i) for i in range(10)],
    cosem_date_time(),
    *[frames.long64_unsigned(2**40 + i) for i in range(4)],
)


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


@pytest.mark.parametrize(
    "payload",
    [KAIFA_LIST_1, KAIFA_LIST_2, KAIFA_OBIS_LIST],
    ids=["list-1", "list-2", "obis-list"],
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


def kaifa_list_3_single_phase_with_number_as_time() -> bytes:
    values = [frames.double_long_unsigned(0)] * 11
    return kaifa_message(*KAIFA_LIST_START, *values)


MALFORMED_PAYLOADS = [
    pytest.param(
        kaifa_message(
            frames.double_long_unsigned(1234), frames.double_long_unsigned(1234)
        ),
        id="kaifa-unknown-list-length",
    ),
    pytest.param(
        kaifa_list_3_single_phase_with_number_as_time(),
        id="kaifa-number-as-time",
    ),
    pytest.param(
        KAMSTRUP_HEADER
        + tests.test_kamstrup.kamstrup_body(
            "6841131BN243101040",
            frames.obis("0.0.1.0.0.255") + frames.double_long_unsigned(5),
        ),
        id="kamstrup-number-as-time",
    ),
]


@pytest.mark.parametrize("payload", MALFORMED_PAYLOADS)
def test_malformed_payload_does_not_raise(payload: bytes) -> None:
    assert AutoDecoder().decode_message_payload(payload) is None


@pytest.mark.parametrize("payload", MALFORMED_PAYLOADS)
def test_decoders_reject_malformed_payload_with_expected_errors(payload: bytes) -> None:
    # A fix that makes a decoder accept one of these must move it out of this list.
    assert _accepting_decoders(payload) == []


def test_p1_value_out_of_float_range_is_rejected_without_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert AutoDecoder().decode_message_payload(b"1-0:1.7.0(1e999*kW)\r\n") is None

    assert _warnings(caplog) == []


def _accepting_decoders(payload: bytes) -> list[str]:
    """Run each decoder directly. Others may only reject with the expected errors."""
    accepted = []
    for name, decoder in AutoDecoder._decoders:
        try:
            decoder(payload)
        except (construct.ConstructError, ValueError):
            continue
        accepted.append(name)
    return accepted


def test_each_known_payload_is_accepted_by_exactly_one_decoder() -> None:
    payloads = [(str(name), bytes(payload)) for name, payload in KNOWN_PAYLOADS]  # type: ignore[call-overload]
    payloads += [
        ("Kaifa_frame", KAIFA_LIST_1),
        ("Kaifa_frame", KAIFA_LIST_2),
        ("Kaifa_frame", KAIFA_OBIS_LIST),
        ("Kaifa_frame", KAIFA_LIST_3_WITH_64_BIT_ENERGY),
        ("Kaifa_frame", kaifa_message(frames.double_long(-1))),
        ("Kaifa_frame", kaifa_message(frames.long64_unsigned(1))),
        (
            "Kamstrup_frame",
            KAMSTRUP_HEADER
            + tests.test_kamstrup.kamstrup_body(
                "6841131BN243101040",
                frames.obis("1.1.99.7.0.255") + frames.double_long_unsigned(99),
            ),
        ),
        (
            "Aidon_frame",
            frames.data_notification(
                frames.aidon_list(
                    frames.aidon_register(
                        "1.0.1.7.0.255", frames.long64(-(2**63)), 0, 27
                    )
                )
            ),
        ),
    ]

    accepted = {payload.hex(): _accepting_decoders(payload) for _, payload in payloads}

    assert accepted == {payload.hex(): [name] for name, payload in payloads}


def _fake_decoder(name: str, accepts: set[bytes]) -> tuple[str, Callable[[bytes], Any]]:
    """A decoder named name that decodes only the given payloads."""

    def decode(payload: bytes) -> dict[str, Any]:
        if payload not in accepts:
            raise ValueError(name)
        return {"decoder": name}

    return name, decode


def _raising_decoder(exception: BaseException) -> Callable[[bytes], Any]:
    def decode(_payload: bytes) -> dict[str, Any]:
        raise exception

    return decode


def test_unexpected_error_is_logged_as_warning_once_then_debug(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        AutoDecoder,
        "_decoders",
        [("Broken_frame", _raising_decoder(AttributeError("bug")))],
    )
    decoder = AutoDecoder()

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert decoder.decode_message_payload(b"x") is None
        assert decoder.decode_message_payload(b"x") is None

    levels = [r.levelno for r in caplog.records if "Unexpected" in r.getMessage()]
    assert levels == [logging.WARNING, logging.DEBUG]


@pytest.mark.parametrize("exception", [MemoryError(), RecursionError()])
def test_memory_and_recursion_errors_are_not_caught(
    monkeypatch: pytest.MonkeyPatch, exception: BaseException
) -> None:
    monkeypatch.setattr(
        AutoDecoder,
        "_decoders",
        [("Broken_frame", _raising_decoder(exception))],
    )

    with pytest.raises(type(exception)):
        AutoDecoder().decode_message_payload(b"x")


def test_ambiguous_payload_is_decoded_by_the_family_last_known(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        AutoDecoder,
        "_decoders",
        [
            _fake_decoder("A_frame", {b"both"}),
            _fake_decoder("B_frame", {b"both"}),
            _fake_decoder("B_notification_body", {b"b"}),
        ],
    )
    decoder = AutoDecoder()

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert decoder.decode_message_payload(b"both") == {"decoder": "A_frame"}
        assert decoder.decode_message_payload(b"b") == {
            "decoder": "B_notification_body"
        }
        assert decoder.decode_message_payload(b"both") == {"decoder": "B_frame"}
        assert decoder.decode_message_payload(b"both") == {"decoder": "B_frame"}

    ambiguous = [r.levelno for r in caplog.records if "A_frame" in r.getMessage()]
    assert ambiguous == [logging.WARNING, logging.WARNING, logging.DEBUG]


# What each decoder accepts and rejects, called directly.

AIDON_LIST = tests.test_aidon.no_list_1
KAMSTRUP_BODY = bytes.fromhex(
    tests.test_kamstrup.NOTIFICATION_BODY_NO_LIST_1_THREE_PHASE
)
EXTRA_ELEMENT = frames.obis("1.1.1.7.0.255") + frames.double_long_unsigned(5)

TRAILING_CASES = [
    pytest.param(decoder, message, extra, id=f"{name}-{extra_id}")
    for name, decoder, message in [
        ("aidon", aidon.decode_frame_content, AIDON_LIST),
        ("kaifa-values", kaifa.decode_frame_content, KAIFA_LIST_2),
        ("kaifa-obis", kaifa.decode_frame_content, KAIFA_OBIS_LIST),
        ("kamstrup", kamstrup.decode_frame_content, KAMSTRUP_LIST),
        ("kamstrup-body", kamstrup.decode_notification_body, KAMSTRUP_BODY),
    ]
    for extra_id, extra in [
        ("null", b"\x00"),
        ("one", b"\x01"),
        ("element", EXTRA_ELEMENT),
    ]
]


@pytest.mark.parametrize("decoder,message,extra", TRAILING_CASES)
def test_decoder_rejects_bytes_after_the_list(
    decoder: Callable[[bytes], Any], message: bytes, extra: bytes
) -> None:
    assert decoder(message)

    with pytest.raises((construct.ConstructError, ValueError)):
        decoder(message + extra)


def kaifa_values(count: int) -> list[bytes]:
    return [frames.double_long_unsigned(i) for i in range(count)]


def test_kaifa_list_3_single_phase_is_decoded() -> None:
    decoded = kaifa.decode_frame_content(
        kaifa_message(
            *KAIFA_LIST_START,
            *kaifa_values(4),
            frames.double_long_unsigned(5432),  # current L1
            frames.double_long_unsigned(2301),  # voltage L1
            cosem_date_time(),
            *kaifa_values(4),
        )
    )

    assert decoded["list_ver_id"] == "KFM_001"
    assert decoded["current_l1"] == 5.432
    assert decoded["voltage_l1"] == 230.1
    assert decoded["meter_datetime"] == datetime(2026, 11, 28, 18, 15, 30)
    assert decoded["reactive_power_export_total"] == 3


def test_kaifa_list_3_with_64_bit_energy_is_decoded() -> None:
    decoded = kaifa.decode_frame_content(KAIFA_LIST_3_WITH_64_BIT_ENERGY)

    assert decoded["active_power_import_total"] == 2**40
    assert decoded["reactive_power_export_total"] == 2**40 + 3


@pytest.mark.parametrize(
    ("decoder", "message", "field"),
    [
        pytest.param(
            kaifa.decode_frame_content,
            frames.data_notification(
                frames.structure(frames.double_long_unsigned(1234)),
                frames.date_time(second=0xFF),
            ),
            "active_power_import",
            id="kaifa-header",
        ),
        pytest.param(
            kamstrup.decode_frame_content,
            frames.data_notification(
                tests.test_kamstrup.kamstrup_body(
                    "6841131BN243101040",
                    frames.obis("1.1.1.7.0.255") + frames.double_long_unsigned(1234),
                ),
                frames.date_time(hour=0xFF),
            ),
            "active_power_import",
            id="kamstrup-header",
        ),
        pytest.param(
            aidon.decode_frame_content,
            frames.data_notification(
                frames.aidon_list(
                    frames.aidon_register(
                        "1.0.1.7.0.255", frames.double_long_unsigned(1234), 0, 27
                    ),
                    b"\x02\x02"
                    + frames.obis("0.0.1.0.0.255")
                    + b"\x09"
                    + frames.date_time(minute=0xFF),
                )
            ),
            "active_power_import",
            id="aidon-clock",
        ),
    ],
)
def test_message_with_time_that_is_not_a_point_in_time_is_decoded_without_it(
    decoder: Callable[[bytes], Any], message: bytes, field: str
) -> None:
    decoded = decoder(message)

    assert decoded[field] == 1234
    assert "meter_datetime" not in decoded


@pytest.mark.parametrize(
    ("decoder", "message"),
    [
        pytest.param(
            kaifa.decode_frame_content,
            # The form of two frames in a public capture (smartmeter-obis issue 16).
            frames.data_notification(
                frames.structure(frames.double_long_unsigned(1234))
            ),
            id="kaifa",
        ),
        pytest.param(
            kamstrup.decode_frame_content,
            frames.data_notification(
                tests.test_kamstrup.kamstrup_body(
                    "6841131BN243101040",
                    frames.obis("1.1.1.7.0.255") + frames.double_long_unsigned(1234),
                ),
                b"\x00",
            ),
            id="kamstrup",
        ),
    ],
)
def test_message_with_no_time_in_the_header_is_decoded_without_it(
    decoder: Callable[[bytes], Any], message: bytes
) -> None:
    decoded = decoder(message)

    assert decoded["active_power_import"] == 1234
    assert "meter_datetime" not in decoded


@pytest.mark.parametrize(
    "message",
    [
        kaifa_list_2_single_phase(current=b"\x00"),
        frames.data_notification(
            b"\x02\x04"
            + frames.obis("1.0.31.7.0.255")
            + b"\x00"
            + frames.obis("1.0.1.7.0.255")
            + frames.double_long_unsigned(1234)
        ),
    ],
    ids=["value-list", "obis-list"],
)
def test_kaifa_null_data_value_is_left_out(message: bytes) -> None:
    decoded = kaifa.decode_frame_content(message)

    assert "current_l1" not in decoded
    assert decoded["active_power_import"] == 1234


@pytest.mark.parametrize("length", [2, 8, 10, 12, 15, 17, 19])
def test_kaifa_list_of_unknown_length_is_rejected(length: int) -> None:
    message = kaifa_message(frames.octet_string("KFM_001"), *kaifa_values(length - 1))

    with pytest.raises(ValueError, match=f"Not a known Kaifa list of {length} "):
        kaifa.decode_frame_content(message)


def kamstrup_with_list_version(version: bytes) -> bytes:
    return KAMSTRUP_LIST.replace(b"Kamstrup_V0001", version)


def kaifa_list_2_with_list_version(version: str) -> bytes:
    return kaifa_message(
        frames.octet_string(version), *KAIFA_LIST_START[1:], *kaifa_values(6)
    )


def kaifa_obis_list_with_list_version(version: bytes) -> bytes:
    return frames.data_notification(
        b"\x02\x04"
        + frames.obis("1.1.0.2.129.255")
        + version
        + frames.obis("1.0.1.7.0.255")
        + frames.double_long_unsigned(1234)
    )


@pytest.mark.parametrize(
    "decoder,message,version",
    [
        (
            kamstrup.decode_frame_content,
            kamstrup_with_list_version(b"Kamstrup_V0002"),
            "Kamstrup_V0002",
        ),
        (
            kaifa.decode_frame_content,
            kaifa_list_2_with_list_version("KFM_002"),
            "KFM_002",
        ),
        (
            kaifa.decode_frame_content,
            kaifa_obis_list_with_list_version(frames.octet_string("KFM_002")),
            "KFM_002",
        ),
    ],
    ids=["kamstrup", "kaifa-values", "kaifa-obis"],
)
def test_new_list_version_of_the_manufacturer_is_accepted(
    decoder: Callable[[bytes], Any], message: bytes, version: str
) -> None:
    assert decoder(message)["list_ver_id"] == version


@pytest.mark.parametrize(
    "decoder,message",
    [
        (kamstrup.decode_frame_content, kamstrup_with_list_version(b"Kamstrup_X0001")),
        (kamstrup.decode_frame_content, kamstrup_with_list_version(b"kamstrup_V0001")),
        (kaifa.decode_frame_content, kaifa_list_2_with_list_version("KFX_001")),
        (kaifa.decode_frame_content, kaifa_list_2_with_list_version("kfm_001")),
        (
            kaifa.decode_frame_content,
            kaifa_obis_list_with_list_version(frames.octet_string("AIDON_V0001")),
        ),
        (
            kaifa.decode_frame_content,
            kaifa_obis_list_with_list_version(frames.double_long_unsigned(1)),
        ),
    ],
    ids=[
        "kamstrup-other-letter",
        "kamstrup-lower-case",
        "kaifa-values-other-letter",
        "kaifa-values-lower-case",
        "kaifa-obis-aidon",
        "kaifa-obis-number",
    ],
)
def test_other_list_version_is_rejected(
    decoder: Callable[[bytes], Any], message: bytes
) -> None:
    with pytest.raises((construct.ConstructError, ValueError)):
        decoder(message)


def test_kaifa_list_1_must_be_a_number() -> None:
    assert kaifa.decode_frame_content(kaifa_message(frames.long_unsigned(5)))

    with pytest.raises(ValueError, match="must be a number"):
        kaifa.decode_frame_content(kaifa_message(frames.octet_string("KFM_001")))


def test_kaifa_list_1_takes_a_negative_number() -> None:
    decoded = kaifa.decode_frame_content(kaifa_message(frames.double_long(-1)))

    assert decoded["active_power_import"] == -1


@pytest.mark.parametrize(
    "message",
    [
        kaifa_message(frames.boolean(True)),
        kaifa_list_2_single_phase(current=frames.boolean(True)),
        frames.data_notification(
            b"\x02\x02" + frames.obis("1.0.31.7.0.255") + frames.boolean(True)
        ),
    ],
    ids=["list-1", "value-list", "obis-list"],
)
def test_kaifa_boolean_value_is_rejected(message: bytes) -> None:
    with pytest.raises(construct.ConstructError):
        kaifa.decode_frame_content(message)


@pytest.mark.parametrize(
    "message",
    [
        kaifa_list_2_single_phase(current=frames.double_long(-1234)),
        frames.data_notification(
            b"\x02\x02" + frames.obis("1.0.31.7.0.255") + frames.double_long(-1234)
        ),
    ],
    ids=["value-list", "obis-list"],
)
def test_kaifa_negative_value_is_scaled(message: bytes) -> None:
    assert kaifa.decode_frame_content(message)["current_l1"] == -1.234


def test_kaifa_obis_list_rejects_meter_time_that_is_not_a_date_time() -> None:
    message = frames.data_notification(
        b"\x02\x02" + frames.obis("0.0.1.0.0.255") + frames.double_long_unsigned(5)
    )

    with pytest.raises(ValueError, match="Not a COSEM date-time"):
        kaifa.decode_frame_content(message)


def test_kamstrup_list_version_with_obis_code_is_rejected() -> None:
    message = KAMSTRUP_HEADER + (
        b"\x02\x04"
        + frames.obis("1.1.0.2.129.255")
        + frames.visible_string("Kamstrup_V0001")
        + EXTRA_ELEMENT
    )

    with pytest.raises(construct.ConstructError):
        kamstrup.decode_frame_content(message)


def test_kamstrup_value_without_obis_code_after_the_list_version_is_rejected() -> None:
    message = KAMSTRUP_HEADER + frames.structure(
        frames.visible_string("Kamstrup_V0001"), frames.long_unsigned(5)
    )

    with pytest.raises(construct.ConstructError):
        kamstrup.decode_frame_content(message)


@pytest.mark.parametrize(
    "decoder,body,error",
    [
        (aidon.decode_frame_content, b"\x01\x00", construct.ConstructError),
        (kaifa.decode_frame_content, b"\x02\x00", ValueError),
        (kamstrup.decode_frame_content, b"\x02\x00", construct.ConstructError),
    ],
    ids=["aidon", "kaifa", "kamstrup"],
)
def test_empty_list_is_rejected(
    decoder: Callable[[bytes], Any], body: bytes, error: type[Exception]
) -> None:
    with pytest.raises(error):
        decoder(frames.data_notification(body, cosem_date_time()))


def test_p1_readout_message_is_decoded_with_its_identification() -> None:
    decoder = AutoDecoder()

    decoded = decoder.decode_message(
        DataReadout(tests.test_dlde.EXAMPLE_DATA_A_LANDISGYR_360)
    )

    assert decoded is not None
    assert decoder.previous_success_decoder == "P1"
    assert decoded["meter_manufacturer_id"] == "LGF"
    assert decoded["meter_type_id"] == "E360"  # after the baud rate character


# How AutoDecoder decides and logs.


def _use_decoders(
    monkeypatch: pytest.MonkeyPatch, *decoders: tuple[str, Callable[[bytes], Any]]
) -> AutoDecoder:
    monkeypatch.setattr(AutoDecoder, "_decoders", list(decoders))
    return AutoDecoder()


def test_ambiguous_message_does_not_change_the_known_family(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decoder = _use_decoders(
        monkeypatch,
        _fake_decoder("B_frame", {b"bc", b"ab"}),
        _fake_decoder("A_frame", {b"a", b"ab"}),
        _fake_decoder("C_frame", {b"bc"}),
    )

    assert decoder.decode_message_payload(b"a") == {"decoder": "A_frame"}
    # A is not among those that accept, so the first that does is used.
    assert decoder.decode_message_payload(b"bc") == {"decoder": "B_frame"}
    assert decoder.previous_success_decoder == "B_frame"
    # A is still the known family, though B comes first.
    assert decoder.decode_message_payload(b"ab") == {"decoder": "A_frame"}
    assert decoder.previous_success_decoder == "A_frame"


def test_ambiguous_message_in_one_family_uses_the_first_decoder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decoder = _use_decoders(
        monkeypatch,
        _fake_decoder("A_frame", {b"a"}),
        _fake_decoder("B_frame", {b"aa"}),
        _fake_decoder("A_notification_body", {b"aa"}),
        _fake_decoder("A_other", {b"aa"}),
    )

    assert decoder.decode_message_payload(b"a") == {"decoder": "A_frame"}
    assert decoder.decode_message_payload(b"aa") == {"decoder": "A_notification_body"}


def test_message_not_decoded_keeps_the_state(monkeypatch: pytest.MonkeyPatch) -> None:
    decoder = _use_decoders(
        monkeypatch,
        _fake_decoder("A_frame", {b"a", b"ab"}),
        _fake_decoder("B_frame", {b"ab"}),
    )

    assert decoder.decode_message_payload(b"a") == {"decoder": "A_frame"}
    assert decoder.decode_message_payload(b"x") is None
    assert decoder.previous_success_decoder == "A_frame"
    assert decoder.decode_message_payload(b"ab") == {"decoder": "A_frame"}


def _messages(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno == level and r.name == "han.autodecoder"
    ]


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return _messages(caplog, logging.WARNING)


def test_unexpected_error_is_logged_with_traceback_per_decoder_and_type(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    errors = iter([AttributeError("bug"), AttributeError("bug"), KeyError("bug")])

    def decode(_payload: bytes) -> dict[str, Any]:
        raise next(errors)

    decoder = _use_decoders(monkeypatch, ("Broken_frame", decode))

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(3):
            decoder.decode_message_payload(b"x")

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert all(r.exc_info is not None for r in warnings)


def test_each_autodecoder_warns_on_its_own(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _use_decoders(monkeypatch, ("Broken_frame", _raising_decoder(TypeError("bug"))))

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        AutoDecoder().decode_message_payload(b"x")
        AutoDecoder().decode_message_payload(b"x")

    assert len(_warnings(caplog)) == 2


def test_ambiguity_warning_names_the_decoder_used(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    decoder = _use_decoders(
        monkeypatch,
        _fake_decoder("A_frame", {b"ab", b"abc"}),
        _fake_decoder("B_frame", {b"ab", b"abc"}),
        _fake_decoder("C_frame", {b"abc"}),
    )

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        decoder.decode_message_payload(b"ab")
        decoder.decode_message_payload(b"abc")

    warnings = _warnings(caplog)
    assert len(warnings) == 2
    assert warnings[0].endswith("using A_frame")


def test_ambiguous_message_warns_when_the_decoder_used_changes(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    decoder = _use_decoders(
        monkeypatch,
        _fake_decoder("A_frame", {b"ab"}),
        _fake_decoder("B_frame", {b"ab", b"b"}),
    )

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        decoder.decode_message_payload(b"ab")
        decoder.decode_message_payload(b"b")
        assert decoder.decode_message_payload(b"ab") == {"decoder": "B_frame"}

    assert [w.split()[-1] for w in _warnings(caplog)] == ["A_frame", "B_frame"]


def test_message_no_decoder_accepts_is_logged_at_debug_level(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert AutoDecoder().decode_message_payload(b"\x01\x02\x03") is None

    (record,) = caplog.records
    assert record.levelno == logging.DEBUG
    assert "3 bytes" in record.getMessage()
    assert "Aidon_frame" in record.getMessage()


def _cyclic_garbage(action: Callable[[], object]) -> int:
    gc.collect()
    gc.disable()
    try:
        action()
        return gc.collect()
    finally:
        gc.enable()


def test_rejected_message_leaves_no_more_cyclic_garbage_than_the_decoders() -> None:
    payload = b"\x01\x02\x03\x04\x05"

    def run_decoders() -> None:
        for _, decoder in AutoDecoder._decoders:
            with contextlib.suppress(construct.ConstructError, ValueError):
                decoder(payload)

    decoders = _cyclic_garbage(run_decoders)
    autodecoder = _cyclic_garbage(lambda: AutoDecoder().decode_message_payload(payload))

    assert autodecoder <= decoders


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="construct.Select in the Kaifa decoder takes the error as a rejection",
)
def test_unexpected_error_inside_the_kaifa_decoder_is_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # A programming error inside the Kaifa structures: the type of the list body is
    # computed while parsing, inside construct.Select.
    monkeypatch.setattr(kaifa, "KaifaBodyType", None)

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        AutoDecoder().decode_message_payload(KAIFA_LIST_1)

    assert any("Kaifa_frame" in w for w in _warnings(caplog))


def test_empty_message_is_logged_at_debug_level(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert AutoDecoder().decode_message(DlmsMessage(b"")) is None

    (record,) = caplog.records
    assert record.levelno == logging.DEBUG


class _MessageWithBrokenPayload(DlmsMessage):
    @property
    def payload(self) -> bytes | None:
        raise AttributeError("bug")


def test_error_reading_the_payload_is_logged_and_not_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert AutoDecoder().decode_message(_MessageWithBrokenPayload(b"x")) is None

    (record,) = caplog.records
    assert record.levelno == logging.WARNING
    assert record.exc_info is not None


# The meter time: out of range, where it comes from, and what is rejected.


def kaifa_list_3(clock: bytes, *, header: bytes = b"\x00") -> bytes:
    """A Kaifa list 3, three phases, with the given clock in the list and header."""
    return frames.data_notification(
        frames.structure(
            *KAIFA_LIST_START,
            *[frames.double_long_unsigned(1234)] * 10,
            clock,
            *[frames.double_long_unsigned(5)] * 4,
        ),
        header,
    )


def kamstrup_list_2(clock: bytes, *, header: bytes = b"\x00") -> bytes:
    """A Kamstrup list with power and the given clock (0.1.1.0.0.255) and header."""
    return frames.data_notification(
        tests.test_kamstrup.kamstrup_body(
            "6841131BN243101040",
            frames.obis("1.1.1.7.0.255") + frames.double_long_unsigned(1234),
            frames.obis("0.1.1.0.0.255") + clock,
        ),
        header,
    )


def aidon_with_clock(clock: bytes) -> bytes:
    return frames.data_notification(
        frames.aidon_list(
            frames.aidon_register(
                "1.0.1.7.0.255", frames.double_long_unsigned(1234), 0, 27
            ),
            b"\x02\x02" + frames.obis("0.0.1.0.0.255") + clock,
        )
    )


def _meter_hour(decoded: dict[str, Any]) -> int | None:
    time = decoded.get("meter_datetime")
    assert time is None or isinstance(time, datetime)
    return time.hour if time else None


HEADER_TIME = frames.date_time(hour=10)
LIST_TIME = frames.date_time(hour=11)
TIME_NOT_SPECIFIED = frames.date_time(hour=0xFF)


@pytest.mark.parametrize(
    ("decoder", "message", "hour"),
    [
        pytest.param(
            kaifa.decode_frame_content,
            frames.data_notification(
                frames.structure(frames.double_long_unsigned(1234)),
                frames.date_time(deviation=721),
            ),
            None,
            id="kaifa-header",
        ),
        pytest.param(
            kamstrup.decode_frame_content,
            kamstrup_list_2(b"\x09" + LIST_TIME, header=frames.date_time(hour=24)),
            11,
            id="kamstrup-header",
        ),
        pytest.param(
            aidon.decode_frame_content,
            aidon_with_clock(b"\x09" + frames.date_time(minute=60)),
            None,
            id="aidon-clock",
        ),
    ],
)
def test_message_with_time_out_of_range_is_decoded_without_it(
    decoder: Callable[[bytes], Any], message: bytes, hour: int | None
) -> None:
    decoded = decoder(message)

    assert decoded["active_power_import"] == 1234
    assert _meter_hour(decoded) == hour


@pytest.mark.parametrize(
    "clock",
    [
        frames.date_time(minute=60),
        frames.date_time(deviation=721),
        frames.date_time(year=0),
        frames.date_time(year=10000),
    ],
    ids=["minute-60", "deviation-721", "year-0", "year-10000"],
)
@pytest.mark.parametrize("obis_list", [False, True], ids=["value-list", "obis-list"])
def test_kaifa_clock_out_of_range_is_left_out(clock: bytes, obis_list: bool) -> None:
    if obis_list:
        message = frames.data_notification(
            b"\x02\x04"
            + frames.obis("0.0.1.0.0.255")
            + b"\x09"
            + clock
            + frames.obis("1.0.1.7.0.255")
            + frames.double_long_unsigned(1234)
        )
        hour = None
    else:
        message = kaifa_list_3(b"\x09" + clock, header=HEADER_TIME)
        hour = 10  # the time in the header

    decoded = kaifa.decode_frame_content(message)

    assert decoded["active_power_import"] == 1234
    assert _meter_hour(decoded) == hour


@pytest.mark.parametrize(
    ("decoder", "message", "reason"),
    [
        pytest.param(
            kaifa.decode_frame_content,
            frames.data_notification(
                frames.structure(frames.double_long_unsigned(1234)),
                frames.date_time(year=2000, month=1, day=1, clock_status=0x01),
            ),
            "clock status says invalid",
            id="kaifa-invalid",
        ),
        pytest.param(
            kamstrup.decode_frame_content,
            kamstrup_list_2(b"\x00", header=frames.date_time(hour=24)),
            "out of range",
            id="kamstrup-out-of-range",
        ),
    ],
)
def test_time_in_the_header_that_is_left_out_is_logged(
    caplog: pytest.LogCaptureFixture,
    decoder: Callable[[bytes], Any],
    message: bytes,
    reason: str,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.cosem"):
        decoded = decoder(message)

    assert "meter_datetime" not in decoded
    (record,) = caplog.records
    assert reason in record.getMessage()


@pytest.mark.parametrize(
    ("decoder", "message"),
    [
        pytest.param(
            kamstrup.decode_frame_content,
            kamstrup_list_2(b"\x09" + frames.date_time(clock_status=0x01)),
            id="kamstrup-clock-invalid",
        ),
        pytest.param(
            kaifa.decode_frame_content,
            kaifa_list_3(
                b"\x09" + TIME_NOT_SPECIFIED,
                header=frames.date_time(clock_status=0x01),
            ),
            id="kaifa-header-invalid",
        ),
    ],
)
def test_invalid_time_is_not_used_when_there_is_no_other(
    decoder: Callable[[bytes], Any], message: bytes
) -> None:
    assert "meter_datetime" not in decoder(message)


def test_kaifa_clock_with_day_of_week_0_is_decoded() -> None:
    decoded = kaifa.decode_frame_content(
        kaifa_list_3(b"\x09" + frames.date_time(day_of_week=0))
    )

    assert decoded["meter_datetime"] == datetime(2026, 11, 29, 18, 15, 30)


@pytest.mark.parametrize(
    ("header", "clock", "hour"),
    [
        pytest.param(HEADER_TIME, b"\x09" + LIST_TIME, 10, id="both"),
        pytest.param(TIME_NOT_SPECIFIED, b"\x09" + LIST_TIME, 11, id="header-ns"),
        pytest.param(b"\x00", b"\x09" + LIST_TIME, 11, id="header-null"),
        pytest.param(HEADER_TIME, b"\x09" + TIME_NOT_SPECIFIED, 10, id="clock-ns"),
        pytest.param(
            frames.date_time(hour=10, clock_status=0x01),
            b"\x09" + LIST_TIME,
            11,
            id="header-invalid",
        ),
        pytest.param(b"\x00", b"\x09" + TIME_NOT_SPECIFIED, None, id="none"),
    ],
)
def test_kamstrup_time_in_the_header_replaces_the_clock(
    header: bytes, clock: bytes, hour: int | None
) -> None:
    decoded = kamstrup.decode_frame_content(kamstrup_list_2(clock, header=header))

    assert _meter_hour(decoded) == hour


@pytest.mark.parametrize(
    ("header", "clock", "hour"),
    [
        pytest.param(HEADER_TIME, b"\x09" + LIST_TIME, 11, id="both"),
        pytest.param(TIME_NOT_SPECIFIED, b"\x09" + LIST_TIME, 11, id="header-ns"),
        pytest.param(HEADER_TIME, b"\x09" + TIME_NOT_SPECIFIED, 10, id="clock-ns"),
        pytest.param(HEADER_TIME, b"\x00", 10, id="clock-null"),
        pytest.param(
            HEADER_TIME,
            b"\x09" + frames.date_time(hour=11, clock_status=0x01),
            10,
            id="clock-invalid",
        ),
        pytest.param(b"\x00", b"\x09" + TIME_NOT_SPECIFIED, None, id="none"),
    ],
)
def test_kaifa_clock_in_the_list_replaces_the_time_in_the_header(
    header: bytes, clock: bytes, hour: int | None
) -> None:
    decoded = kaifa.decode_frame_content(kaifa_list_3(clock, header=header))

    assert _meter_hour(decoded) == hour


@pytest.mark.parametrize(
    "clock",
    [
        pytest.param(b"\x09" + TIME_NOT_SPECIFIED, id="not-specified"),
        pytest.param(b"\x00", id="null-data"),
    ],
)
def test_kaifa_obis_list_clock_without_time_is_left_out(clock: bytes) -> None:
    decoded = kaifa.decode_frame_content(
        frames.data_notification(
            b"\x02\x04"
            + frames.obis("0.0.1.0.0.255")
            + clock
            + frames.obis("1.0.1.7.0.255")
            + frames.double_long_unsigned(1234)
        )
    )

    assert "meter_datetime" not in decoded
    assert decoded["active_power_import"] == 1234


@pytest.mark.parametrize(
    ("decoder", "message"),
    [
        pytest.param(
            kaifa.decode_frame_content,
            frames.data_notification(
                b"\x02\x02" + frames.obis("0.0.1.0.0.255") + frames.visible_string("x")
            ),
            id="kaifa-obis-text",
        ),
        pytest.param(
            aidon.decode_frame_content,
            aidon_with_clock(frames.visible_string("2026-11-29")),
            id="aidon-text",
        ),
        pytest.param(
            kaifa.decode_frame_content,
            kaifa_list_3(frames.double_long_unsigned(5)),
            id="kaifa-value-list-number",
        ),
        pytest.param(
            kaifa.decode_frame_content,
            kaifa_list_3(frames.visible_string("2026-11-29")),
            id="kaifa-value-list-text",
        ),
        pytest.param(
            kamstrup.decode_frame_content,
            kamstrup_list_2(frames.double_long_unsigned(5)),
            id="kamstrup-number",
        ),
    ],
)
def test_clock_that_is_text_is_rejected(
    decoder: Callable[[bytes], Any], message: bytes
) -> None:
    with pytest.raises(ValueError, match="Not a COSEM date-time"):
        decoder(message)


def test_aidon_clock_with_null_data_is_rejected() -> None:
    # Aidon leaves out objects a meter does not have; null-data is not expected.
    with pytest.raises(construct.ConstructError):
        aidon.decode_frame_content(aidon_with_clock(b"\x00"))


@pytest.mark.parametrize(
    ("currents", "left_out"),
    [
        pytest.param([b"\x00", b"\x00", b"\x00"], 3, id="three"),
        pytest.param(
            [frames.double_long_unsigned(1), b"\x00", b"\x00"], 2, id="two-last"
        ),
    ],
)
def test_kaifa_adjacent_null_data_values_are_left_out(
    currents: list[bytes], left_out: int
) -> None:
    decoded = kaifa.decode_frame_content(
        kaifa_message(
            *KAIFA_LIST_START,
            *[frames.double_long_unsigned(1234)] * 4,
            *currents,
            *[frames.long_unsigned(2300)] * 3,
        )
    )

    currents_left = [f"current_l{n}" for n in (1, 2, 3) if f"current_l{n}" in decoded]
    assert len(currents_left) == 3 - left_out
    assert decoded["active_power_import"] == 1234


@pytest.mark.parametrize("place", range(1, 13))
def test_kaifa_date_time_in_a_place_of_list_2_is_rejected(place: int) -> None:
    values = [
        *KAIFA_LIST_START,
        *[frames.double_long_unsigned(1234)] * 10,
    ]
    values[place] = cosem_date_time()

    with pytest.raises(ValueError, match="date-time"):
        kaifa.decode_frame_content(kaifa_message(*values))


@pytest.mark.parametrize("place", range(14, 18))
def test_kaifa_date_time_in_a_place_of_list_3_after_the_clock_is_rejected(
    place: int,
) -> None:
    values = [
        *KAIFA_LIST_START,
        *[frames.double_long_unsigned(1234)] * 10,
        cosem_date_time(),
        *[frames.double_long_unsigned(5)] * 4,
    ]
    values[place] = cosem_date_time()

    with pytest.raises(ValueError, match="date-time"):
        kaifa.decode_frame_content(kaifa_message(*values))


@pytest.mark.parametrize(
    ("place", "value"),
    [
        (7, frames.visible_string("x")),
        (10, frames.octet_string("ABCDEFGHIJKL")),
    ],
    ids=["current-l1-text", "voltage-l1-twelve-characters"],
)
def test_kaifa_text_in_a_scaled_place_is_rejected(place: int, value: bytes) -> None:
    values = [
        *KAIFA_LIST_START,
        *[frames.double_long_unsigned(1234)] * 10,
    ]
    values[place] = value

    with pytest.raises(ValueError, match="not a number"):
        kaifa.decode_frame_content(kaifa_message(*values))


def test_kaifa_list_1_with_null_data_is_rejected() -> None:
    with pytest.raises(ValueError, match="must be a number"):
        kaifa.decode_frame_content(kaifa_message(b"\x00"))


@pytest.mark.parametrize(
    "error",
    [ValueError("broken"), construct.ConstructError("broken")],
    ids=["value-error", "construct-error"],
)
def test_error_reading_the_payload_is_a_warning_whatever_its_type(
    caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    # No message class in the library raises these for invalid data, so they are
    # programming errors in a message class like any other.
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert AutoDecoder().decode_message(_MessageRaising(b"x", error)) is None

    assert [r.levelno for r in caplog.records] == [logging.WARNING]


def test_payload_error_is_a_warning_once_then_debug(
    caplog: pytest.LogCaptureFixture,
) -> None:
    decoder = AutoDecoder()
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        decoder.decode_message(_MessageWithBrokenPayload(b"x"))
        decoder.decode_message(_MessageWithBrokenPayload(b"x"))

    assert [r.levelno for r in caplog.records] == [logging.WARNING, logging.DEBUG]


class _MessageRaising(DlmsMessage):
    def __init__(self, binary: bytes, error: BaseException) -> None:
        super().__init__(binary)
        self._error = error

    @property
    def payload(self) -> bytes | None:
        raise self._error


@pytest.mark.parametrize("error", [MemoryError(), RecursionError()])
def test_memory_and_recursion_errors_reading_the_payload_are_raised(
    error: BaseException,
) -> None:
    with pytest.raises(type(error)):
        AutoDecoder().decode_message(_MessageRaising(b"x", error))


def test_kaifa_header_with_invalid_clock_gives_no_meter_time() -> None:
    decoded = kaifa.decode_frame_content(
        frames.data_notification(
            frames.structure(frames.double_long_unsigned(1234)),
            frames.date_time(year=2000, month=1, day=1, clock_status=0x03),
        )
    )

    assert decoded["active_power_import"] == 1234
    assert "meter_datetime" not in decoded


ENCRYPTED_PAYLOADS = [
    pytest.param(frames.LLC + frames.general_glo_ciphering(), id="LLC E6 E7 00"),
    pytest.param(b"\xe6\xe6\x00" + frames.general_glo_ciphering(), id="LLC E6 E6 00"),
    pytest.param(frames.general_glo_ciphering(), id="APDU without LLC"),
]
NOT_DECODED = b"\x01\x02\x03"


@pytest.mark.parametrize("payload", ENCRYPTED_PAYLOADS)
def test_encrypted_message_is_logged_as_info_once_then_debug(
    payload: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    decoder = AutoDecoder()
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert decoder.decode_message_payload(payload) is None
        assert decoder.decode_message_payload(payload) is None

    encrypted = [r.levelno for r in caplog.records if "encrypted" in r.getMessage()]
    assert encrypted == [logging.INFO, logging.DEBUG]
    assert decoder.previous_success_decoder is None


def test_warning_after_ten_messages_in_a_row_not_decoded(
    caplog: pytest.LogCaptureFixture,
) -> None:
    decoder = AutoDecoder()
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(9):
            decoder.decode_message_payload(NOT_DECODED)
        assert _warnings(caplog) == []
        decoder.decode_message_payload(NOT_DECODED)
        (warning,) = _warnings(caplog)
        for _ in range(20):
            decoder.decode_message_payload(NOT_DECODED)

    assert "10 messages in a row" in warning
    assert len(_warnings(caplog)) == 1


def test_no_warning_when_a_message_is_decoded_within_ten(
    caplog: pytest.LogCaptureFixture,
) -> None:
    decoder = AutoDecoder()
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(3):
            for _ in range(9):
                decoder.decode_message_payload(NOT_DECODED)
            assert decoder.decode_message_payload(KAMSTRUP_LIST)

    assert _warnings(caplog) == []
    assert _messages(caplog, logging.INFO) == []


def test_info_when_messages_are_decoded_again_after_the_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    decoder = AutoDecoder()
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(12):
            decoder.decode_message_payload(NOT_DECODED)
        assert decoder.decode_message_payload(KAMSTRUP_LIST)
        assert decoder.decode_message_payload(KAMSTRUP_LIST)
        for _ in range(10):
            decoder.decode_message_payload(NOT_DECODED)

    (again,) = [m for m in _messages(caplog, logging.INFO) if "again" in m]
    assert "12" in again
    assert len(_warnings(caplog)) == 2


@pytest.mark.parametrize("payload", ENCRYPTED_PAYLOADS)
def test_warning_says_the_messages_are_encrypted(
    payload: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    decoder = AutoDecoder()
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(10):
            decoder.decode_message_payload(payload)

    (warning,) = _warnings(caplog)
    assert "encrypted" in warning


def test_empty_messages_and_unreadable_payloads_count_as_not_decoded(
    caplog: pytest.LogCaptureFixture,
) -> None:
    decoder = AutoDecoder()
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(5):
            decoder.decode_message(DlmsMessage(b""))
        for _ in range(5):
            decoder.decode_message(_MessageRaising(b"x", KeyError("x")))

    assert any("10 messages in a row" in w for w in _warnings(caplog))


def test_each_autodecoder_counts_on_its_own(caplog: pytest.LogCaptureFixture) -> None:
    first, second = AutoDecoder(), AutoDecoder()
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(5):
            first.decode_message_payload(NOT_DECODED)
            second.decode_message_payload(NOT_DECODED)
        assert _warnings(caplog) == []
        for _ in range(5):
            first.decode_message_payload(NOT_DECODED)

    assert len(_warnings(caplog)) == 1


def test_encrypted_message_is_not_given_to_the_decoders(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    given: list[bytes] = []

    def decode(payload: bytes) -> dict[str, Any]:
        given.append(payload)
        return {"decoded": True}

    decoder = _use_decoders(monkeypatch, ("Any_frame", decode))
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for llc in (b"", b"\xe6\xe6\x00", b"\xe6\xe7\x00"):
            payload = llc + frames.general_glo_ciphering()
            assert decoder.decode_message_payload(payload) is None

    assert given == []
    assert not any("No decoder accepted" in r.getMessage() for r in caplog.records)


def test_encrypted_message_keeps_the_state(monkeypatch: pytest.MonkeyPatch) -> None:
    # B first, so that only the known family A can make A decode the ambiguous "ab".
    decoder = _use_decoders(
        monkeypatch,
        _fake_decoder("B_frame", {b"ab"}),
        _fake_decoder("A_frame", {b"a", b"ab"}),
    )

    assert decoder.decode_message_payload(b"a") == {"decoder": "A_frame"}
    assert decoder.decode_message_payload(frames.general_glo_ciphering()) is None
    assert decoder.previous_success_decoder == "A_frame"
    assert decoder.decode_message_payload(b"ab") == {"decoder": "A_frame"}


def test_encrypted_hdlc_frame_is_recognised(caplog: pytest.LogCaptureFixture) -> None:
    (frame,) = HdlcFrameReader(use_octet_stuffing=False).read(
        frames.hdlc_frame(frames.LLC + frames.general_glo_ciphering())
    )

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert AutoDecoder().decode_message(frame) is None

    (info,) = _messages(caplog, logging.INFO)
    assert "encrypted" in info


def test_each_autodecoder_logs_encrypted_messages_on_its_own(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for decoder in (AutoDecoder(), AutoDecoder()):
            decoder.decode_message_payload(frames.general_glo_ciphering())

    assert len(_messages(caplog, logging.INFO)) == 2


def test_ambiguous_message_counts_as_decoded(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    decoder = _use_decoders(
        monkeypatch,
        _fake_decoder("A_frame", {b"ab"}),
        _fake_decoder("B_frame", {b"ab"}),
    )
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(9):
            decoder.decode_message_payload(NOT_DECODED)
        assert decoder.decode_message_payload(b"ab")
        for _ in range(9):
            decoder.decode_message_payload(NOT_DECODED)

    assert not any("in a row" in w for w in _warnings(caplog))


def test_info_when_decoded_again_after_exactly_ten(
    caplog: pytest.LogCaptureFixture,
) -> None:
    decoder = AutoDecoder()
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(10):
            decoder.decode_message_payload(NOT_DECODED)
        assert decoder.decode_message_payload(KAMSTRUP_LIST)

    (again,) = _messages(caplog, logging.INFO)
    assert "after 10 " in again


def test_unexpected_errors_in_the_decoders_count_as_not_decoded(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    decoder = _use_decoders(
        monkeypatch, ("Broken_frame", _raising_decoder(AttributeError("bug")))
    )
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(10):
            decoder.decode_message_payload(b"x")

    assert any("10 messages in a row" in w for w in _warnings(caplog))


@pytest.mark.parametrize(
    ("first", "last", "encrypted"),
    [
        pytest.param(frames.general_glo_ciphering(), NOT_DECODED, 9, id="last not"),
        pytest.param(NOT_DECODED, frames.general_glo_ciphering(), 1, id="last"),
    ],
)
def test_warning_tells_how_many_in_the_run_were_encrypted(
    first: bytes, last: bytes, encrypted: int, caplog: pytest.LogCaptureFixture
) -> None:
    decoder = AutoDecoder()
    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        for _ in range(9):
            decoder.decode_message_payload(first)
        decoder.decode_message_payload(last)

    (warning,) = _warnings(caplog)
    assert f"{encrypted} of them encrypted" in warning


@pytest.mark.parametrize(
    "owner", [AutoDecoder, AutoDecoder()], ids=["class", "instance"]
)
def test_payload_decoder_functions_is_deprecated(owner: Any) -> None:
    with pytest.warns(DeprecationWarning, match="payload_decoder_functions") as record:
        decoders = owner.payload_decoder_functions

    assert decoders is AutoDecoder._decoders  # changing it still changes decoding
    assert record[0].filename == __file__  # points at the caller


@pytest.fixture
def restore_payload_decoder_functions() -> Iterator[None]:
    """Put the deprecated attribute back after a test that sets it as a user would.

    monkeypatch would read the attribute first, and so warn.
    """
    descriptor = vars(AutoDecoder)["payload_decoder_functions"]
    yield
    setattr(AutoDecoder, "payload_decoder_functions", descriptor)  # noqa: B010


@pytest.mark.usefixtures("restore_payload_decoder_functions")
@pytest.mark.filterwarnings("error::DeprecationWarning")
def test_a_decoder_list_set_on_the_class_is_still_used() -> None:
    AutoDecoder.payload_decoder_functions = [_fake_decoder("Only_frame", {b"x"})]
    decoder = AutoDecoder()

    assert decoder.decode_message_payload(b"x") is not None
    assert decoder.previous_success_decoder == "Only_frame"


def test_a_decoder_list_set_by_a_subclass_is_used() -> None:
    class OnlyDecoder(AutoDecoder):
        payload_decoder_functions = [_fake_decoder("Only_frame", {b"x"})]  # noqa: RUF012

    assert OnlyDecoder().decode_message_payload(b"x") is not None
    assert AutoDecoder().decode_message_payload(b"x") is None  # the base is unchanged


def test_reading_the_decoder_list_through_a_subclass_is_deprecated_too() -> None:
    class PlainDecoder(AutoDecoder):
        _decoders = [_fake_decoder("Plain_frame", {b"x"})]  # noqa: RUF012

    with pytest.warns(DeprecationWarning, match="payload_decoder_functions"):
        decoders = PlainDecoder.payload_decoder_functions

    assert decoders is PlainDecoder._decoders


needs_cryptography = pytest.mark.skipif(
    not importlib.util.find_spec("cryptography"),
    reason="cryptography (amshan[crypto]) is not installed",
)


def _keys(
    encryption_key: bytes = frames.ENCRYPTION_KEY,
    authentication_key: bytes | None = frames.AUTHENTICATION_KEY,
) -> Any:
    from han.protection import SecurityKeys  # noqa: PLC0415

    return SecurityKeys(encryption_key, authentication_key=authentication_key)


@needs_cryptography
@pytest.mark.parametrize(
    "llc",
    [
        pytest.param(frames.LLC, id="LLC E6 E7 00"),
        pytest.param(b"\xe6\xe6\x00", id="LLC E6 E6 00"),
        pytest.param(b"", id="APDU without LLC"),
    ],
)
@pytest.mark.parametrize("security_control", [0x30, 0x20, 0x10])
def test_encrypted_message_is_decoded_with_the_keys(
    llc: bytes, security_control: int
) -> None:
    expected = AutoDecoder().decode_message_payload(KAMSTRUP_LIST)
    assert expected is not None
    payload = llc + frames.ciphered(
        KAMSTRUP_LIST[3:], security_control=security_control
    )

    # A message only encrypted is refused with an authentication key
    authentication_key = frames.AUTHENTICATION_KEY if security_control & 0x10 else None
    decoder = AutoDecoder(security_keys=_keys(authentication_key=authentication_key))

    assert decoder.decode_message_payload(payload) == expected
    assert decoder.previous_success_decoder == "Kamstrup_frame"


@needs_cryptography
def test_encrypted_apdu_with_an_llc_header_inside_is_decoded() -> None:
    payload = frames.LLC + frames.ciphered(KAMSTRUP_LIST)

    decoded = AutoDecoder(security_keys=_keys()).decode_message_payload(payload)

    assert decoded == AutoDecoder().decode_message_payload(KAMSTRUP_LIST)


@needs_cryptography
def test_encrypted_apdu_with_a_system_title_of_no_octets_is_decoded() -> None:
    # As the encrypted P1 readouts of Stoen have it, but an APDU, which the decoders
    # read after an LLC header
    payload = frames.LLC + frames.ciphered(KAMSTRUP_LIST[3:], system_title=b"")

    decoded = AutoDecoder(security_keys=_keys()).decode_message_payload(payload)

    assert decoded == AutoDecoder().decode_message_payload(KAMSTRUP_LIST)


@needs_cryptography
def test_message_that_is_not_encrypted_is_decoded_also_with_keys() -> None:
    decoder = AutoDecoder(security_keys=_keys())

    assert decoder.decode_message_payload(KAMSTRUP_LIST) == (
        AutoDecoder().decode_message_payload(KAMSTRUP_LIST)
    )


@needs_cryptography
def test_encrypted_message_is_decoded_as_a_message_too() -> None:
    """decode_message reads the payload of the frame, which has the LLC header."""
    (frame,) = HdlcFrameReader(use_octet_stuffing=False).read(
        frames.hdlc_frame(frames.LLC + frames.ciphered(KAMSTRUP_LIST[3:]))
    )

    decoded = AutoDecoder(security_keys=_keys()).decode_message(frame)

    assert decoded == AutoDecoder().decode_message_payload(KAMSTRUP_LIST)


@needs_cryptography
def test_wrong_key_is_logged_as_warning_once_then_debug(
    caplog: pytest.LogCaptureFixture,
) -> None:
    payload = frames.LLC + frames.ciphered(KAMSTRUP_LIST[3:])
    decoder = AutoDecoder(security_keys=_keys(authentication_key=bytes(16)))

    with caplog.at_level(logging.DEBUG, logger="han.autodecoder"):
        assert decoder.decode_message_payload(payload) is None
        assert decoder.decode_message_payload(payload) is None

    levels = [r.levelno for r in caplog.records if "key" in r.getMessage()]
    assert levels == [logging.WARNING, logging.DEBUG]
    assert decoder.previous_success_decoder is None


@needs_cryptography
def test_message_that_cannot_be_decrypted_is_not_given_to_the_decoders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    given: list[bytes] = []
    monkeypatch.setattr(AutoDecoder, "_decoders", [("Fake", given.append)])
    payload = frames.LLC + frames.ciphered(KAMSTRUP_LIST[3:])

    AutoDecoder(security_keys=_keys(encryption_key=bytes(16))).decode_message_payload(
        payload
    )

    assert given == []


@needs_cryptography
def test_keys_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    wrong = AutoDecoder(security_keys=_keys(authentication_key=bytes(range(32, 48))))
    payload = frames.LLC + frames.ciphered(KAMSTRUP_LIST[3:])

    with caplog.at_level(logging.DEBUG, logger="han"):
        wrong.decode_message_payload(payload)

    for key in (frames.ENCRYPTION_KEY, bytes(range(32, 48))):
        assert key.hex() not in caplog.text.lower()
        assert repr(key) not in caplog.text
        assert str(list(key)) not in caplog.text


def test_keys_without_cryptography_tell_which_extra_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "cryptography", None)
    monkeypatch.setitem(sys.modules, "cryptography.hazmat.primitives.ciphers", None)

    with pytest.raises(ModuleNotFoundError, match=r"amshan\[crypto\]"):
        AutoDecoder(security_keys=protection.SecurityKeys(frames.ENCRYPTION_KEY))


@needs_cryptography
def test_apdu_without_llc_is_not_taken_for_one_with_llc() -> None:
    """The second octet of this system title is 0xDB, as the APDU after an LLC header."""
    payload = frames.ciphered(
        KAMSTRUP_LIST[3:], system_title=b"K\xdbM\x00\x00\x00\x00\x01"
    )

    decoded = AutoDecoder(security_keys=_keys()).decode_message_payload(payload)

    assert decoded == AutoDecoder().decode_message_payload(KAMSTRUP_LIST)


@needs_cryptography
def test_warning_keeps_no_error_with_the_keys_in_its_traceback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A handler that shows the locals of a traceback would show the keys."""
    payload = frames.LLC + frames.ciphered(KAMSTRUP_LIST[3:])
    decoder = AutoDecoder(security_keys=_keys(authentication_key=bytes(16)))

    with caplog.at_level(logging.WARNING, logger="han.autodecoder"):
        decoder.decode_message_payload(payload)

    (record,) = caplog.records
    assert all(isinstance(arg, str) for arg in record.args or ())
    assert record.exc_info is None


@needs_cryptography
def test_wrong_encryption_key_without_the_authentication_key_is_told(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The content cannot be verified, so a wrong key gives noise that no decoder
    accepts: the log says the key may be wrong, and counts the messages as encrypted."""
    payload = frames.LLC + frames.ciphered(KAMSTRUP_LIST[3:], security_control=0x20)
    decoder = AutoDecoder(
        security_keys=_keys(encryption_key=bytes(16), authentication_key=None)
    )

    with caplog.at_level(logging.WARNING, logger="han.autodecoder"):
        for _ in range(10):
            assert decoder.decode_message_payload(payload) is None

    told, run = _warnings(caplog)
    assert "encryption key may be wrong" in told
    assert "10 of them encrypted" in run
    levels = [r.levelno for r in caplog.records if "key may be wrong" in r.getMessage()]
    assert levels == [logging.WARNING]


@needs_cryptography
def test_message_only_authenticated_and_not_decoded_does_not_blame_the_key(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Without the authentication key it is not verified, but the encryption key was
    not used: no decoder knows the list."""
    payload = frames.LLC + frames.ciphered(b"\x0f unknown list", security_control=0x10)
    decoder = AutoDecoder(security_keys=_keys(authentication_key=None))

    with caplog.at_level(logging.WARNING, logger="han.autodecoder"):
        assert decoder.decode_message_payload(payload) is None

    assert "key" not in caplog.text


@needs_cryptography
def test_content_verified_and_not_decoded_does_not_blame_the_key(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With the tag checked, the keys are right: no decoder knows the list."""
    payload = frames.LLC + frames.ciphered(b"\x0f unknown list")
    decoder = AutoDecoder(security_keys=_keys())

    with caplog.at_level(logging.WARNING, logger="han.autodecoder"):
        assert decoder.decode_message_payload(payload) is None

    assert "key" not in caplog.text


@needs_cryptography
def test_each_kind_of_error_is_warned_once(caplog: pytest.LogCaptureFixture) -> None:
    wrong_key = frames.LLC + frames.ciphered(
        KAMSTRUP_LIST[3:], authentication_key=bytes(16)
    )
    ciphered = frames.LLC + frames.ciphered(KAMSTRUP_LIST[3:])
    decoder = AutoDecoder(security_keys=_keys())

    with caplog.at_level(logging.WARNING, logger="han.autodecoder"):
        for payload in (wrong_key, wrong_key, ciphered[:-1], ciphered[:-2]):
            decoder.decode_message_payload(payload)

    first, second = _warnings(caplog)
    assert "keys" in first
    assert "malformed" in second


@needs_cryptography
@pytest.mark.parametrize("error", [MemoryError, RuntimeError])
def test_other_errors_than_protection_errors_are_raised(
    error: type[Exception], monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(*_: object) -> NoReturn:
        raise error

    monkeypatch.setattr(protection, "unprotect", failing)
    payload = frames.LLC + frames.ciphered(KAMSTRUP_LIST[3:])

    with pytest.raises(error):
        AutoDecoder(security_keys=_keys()).decode_message_payload(payload)


@needs_cryptography
def test_authentication_key_for_a_meter_that_does_not_authenticate_is_told(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """No key is shown to be wrong: the authentication key is to be left out."""
    payload = frames.LLC + frames.ciphered(KAMSTRUP_LIST[3:], security_control=0x20)

    with caplog.at_level(logging.WARNING, logger="han.autodecoder"):
        AutoDecoder(security_keys=_keys()).decode_message_payload(payload)

    (warning,) = _warnings(caplog)
    assert "leave it out" in warning
    assert "Check the keys" not in warning


def _with_security_control(apdu: bytes, security_control: int) -> bytes:
    """Return the general-glo-ciphering APDU with another security control octet."""
    length = apdu[10]
    position = 11 + (length & 0x7F if length & 0x80 else 0)
    return apdu[:position] + bytes([security_control]) + apdu[position + 1 :]


@needs_cryptography
@pytest.mark.parametrize("llc", [frames.LLC, b""])
def test_encrypted_p1_telegram_is_decoded(llc: bytes) -> None:
    """Luxembourg meters send their P1 telegram encrypted as general-glo-ciphering."""
    telegram = b"/Lux5\\253663629_D\r\n\r\n1-0:1.7.0(0001.234*kW)\r\n!"
    payload = llc + frames.ciphered(telegram)

    decoded = AutoDecoder(security_keys=_keys()).decode_message_payload(payload)

    assert decoded is not None
    assert decoded["active_power_import"] == 1234


def _not_decrypted(kind: str) -> bytes:
    """Return a payload that cannot be decrypted, for the reason named."""
    ciphered = frames.ciphered(KAMSTRUP_LIST[3:])
    if kind == "wrong key":
        ciphered = frames.ciphered(KAMSTRUP_LIST[3:], authentication_key=bytes(16))
    elif kind == "suite 2":
        ciphered = _with_security_control(ciphered, 0x32)
    elif kind == "cut short":
        ciphered = ciphered[:-1]
    return frames.LLC + ciphered


@needs_cryptography
@pytest.mark.parametrize(
    ("kind", "says", "does_not_say"),
    [
        ("wrong key", "keys", "not read"),
        ("suite 2", "not read", "keys"),
        ("cut short", "malformed", "keys"),
    ],
)
def test_message_not_decrypted_is_logged_with_why(
    kind: str, says: str, does_not_say: str, caplog: pytest.LogCaptureFixture
) -> None:
    payload = _not_decrypted(kind)
    decoder = AutoDecoder(security_keys=_keys())

    with caplog.at_level(logging.WARNING, logger="han.autodecoder"):
        assert decoder.decode_message_payload(payload) is None

    (warning,) = _warnings(caplog)
    assert says in warning.lower()
    assert does_not_say not in warning.lower()


def test_warning_after_messages_not_decrypted_does_not_say_han_cannot_read_them(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Without keys han could read them: the warning says only they are encrypted."""
    payload = frames.LLC + frames.general_glo_ciphering()
    decoder = AutoDecoder()

    with caplog.at_level(logging.WARNING, logger="han.autodecoder"):
        for _ in range(10):
            decoder.decode_message_payload(payload)

    (warning,) = _warnings(caplog)
    assert "10 of them encrypted" in warning
    assert "does not read" not in warning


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
def test_protected_payload_is_told_apart(payload: bytes, expected: bool) -> None:
    """Also without cryptography, as without keys."""
    assert protection.is_protected(payload) is expected


def test_protection_is_described_without_cryptography(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """As in setup, before any key is given, where cryptography may be missing."""
    monkeypatch.setitem(sys.modules, "cryptography", None)
    monkeypatch.setitem(sys.modules, "cryptography.hazmat.primitives.ciphers", None)

    info = protection.describe_protection(frames.LLC + frames.general_glo_ciphering())

    assert info is not None
    assert info.authenticated
    assert info.encrypted
