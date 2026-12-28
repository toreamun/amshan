"""Tests for encrypted P1 readouts, as Elgama and Kaifa meters of Stoen send them."""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable
from datetime import datetime

import pytest

from han import dlde, protection
from han.autodecoder import AutoDecoder
from han.dlde import DataReadout, ModeDReader

from . import frames

pytest.importorskip("cryptography")

# The lines of a GAMA 350 at Stoen, with made-up meter id and values
IDENT = "EGM5G35"
LINES = [
    "0-0:1.0.0(260115120000W)",
    "1-0:1.8.0(001234.567*kWh)",
    "1-0:1.8.1(000234.567*kWh)",
    "1-0:1.8.2(001000.000*kWh)",
    "1-0:1.8.3(000000.000*kWh)",
    "1-0:1.8.4(000000.000*kWh)",
    "1-0:2.8.0(000012.345*kWh)",
    "1-0:2.8.1(000012.345*kWh)",
    "1-0:2.8.2(000000.000*kWh)",
    "1-0:2.8.3(000000.000*kWh)",
    "1-0:2.8.4(000000.000*kWh)",
    "1-0:1.7.0(01.234*kW)",
    "1-0:2.7.0(00.000*kW)",
    "0-0:96.13.0()",
    "0-0:96.1.0(3130303030303031)",
    "0-0:17.0.0(00000)",
    "0-0:94.98.31(00000)",
    "0-0:94.98.33(3)",
]
# Made-up, and chosen so that the ciphertext has a line feed, "!" and "/"
ENCRYPTION_KEY = bytes.fromhex("00112233445566778899aabbccddee00")
KEYS = protection.SecurityKeys(
    ENCRYPTION_KEY, authentication_key=frames.AUTHENTICATION_KEY
)
OTHER_KEY = bytes.fromhex("ffeeddccbbaa99887766554433221100")


def _readout(invocation_counter: int = 0) -> bytes:
    return frames.p1_protected_readout(
        IDENT,
        LINES,
        encryption_key=ENCRYPTION_KEY,
        invocation_counter=invocation_counter,
    )


def _content_start(raw: bytes) -> int:
    return raw.index(b"\r\n\r\n") + 4


def _cipher_part(raw: bytes) -> bytes:
    return raw[_content_start(raw) : raw.rindex(b"!")]


def _with_end_line(raw: bytes) -> bytes:
    """Return the readout up to and including "!" with a new X-25 end line."""
    body = raw[: raw.rindex(b"!") + 1]
    crc = frames.crc16_x25(body)
    return body + f"{crc & 0xFF:02X}{crc >> 8:02X}\r\n".encode("ascii")


def _with_length_one_short(raw: bytes) -> bytes:
    # The A-XDR length (0x82 and 2 octets) after 0x00, one less than it is
    position = _content_start(raw) + 2
    length = int.from_bytes(raw[position : position + 2], "big")
    return raw[:position] + (length - 1).to_bytes(2, "big") + raw[position + 2 :]


def test_cipher_part_may_have_an_end_line_character_first_in_a_line() -> None:
    # The invocation counter 0A 21 2F 0A is sent as is: a line feed, "!", "/" and a
    # line feed
    raw = _readout(invocation_counter=0x0A212F0A)

    (readout,) = ModeDReader().read(raw)

    assert b"\n!/\n" in _cipher_part(raw)
    assert readout.as_bytes == raw
    assert readout.is_valid
    assert readout.is_protected


def test_cipher_part_has_the_characters_that_end_and_start_lines_and_readouts() -> None:
    # Else the reader tests below would not show that the reader goes by the length
    cipher = _cipher_part(_readout())

    assert b"\n" in cipher
    assert b"!" in cipher
    assert b"/" in cipher


def test_encrypted_readout_is_valid_and_protected() -> None:
    readout = DataReadout(_readout())

    assert readout.is_valid, readout._invalid_reason()
    assert readout.is_protected
    assert readout.identification_line.manufacturer_id == "EGM"


def test_payload_of_encrypted_readout_is_its_general_glo_ciphering_apdu() -> None:
    raw = _readout()

    payload = DataReadout(raw).payload

    assert payload == b"\xdb" + _cipher_part(raw)
    described = protection.describe_protection(payload)
    assert described is not None
    assert described.system_title == b""
    assert described.manufacturer_id is None
    assert described.invocation_counter == 0
    assert described.authenticated
    assert described.encrypted
    assert described.supported


def test_protection_of_encrypted_readout_names_manufacturer_from_ident() -> None:
    # The system title is empty, so the identification line tells the manufacturer
    readout = DataReadout(_readout())

    described = readout.describe_protection()

    from_payload = protection.describe_protection(readout.payload)
    assert from_payload is not None
    assert from_payload.manufacturer_id is None
    assert described == dataclasses.replace(from_payload, manufacturer_id="EGM")


def test_protection_of_encrypted_readout_without_a_readable_first_line() -> None:
    # Letters are needed for the manufacturer; the CRC is not looked at
    raw = _readout().replace(f"/{IDENT}".encode(), b"/1235G35", 1)

    described = DataReadout(raw).describe_protection()

    assert described is not None
    assert described.manufacturer_id is None


def test_protection_of_encrypted_readout_with_a_first_line_not_ascii() -> None:
    raw = _readout().replace(f"/{IDENT}".encode(), b"/EGM5G\xe95", 1)

    described = DataReadout(raw).describe_protection()

    assert described is not None
    assert described.manufacturer_id is None


def test_plain_readout_whose_data_looks_like_an_apdu_has_no_protection() -> None:
    # Not encrypted content (no empty line and system title of no octets), so the
    # data is not read as an APDU, whatever its first octets
    raw = f"/{IDENT}\r\n".encode() + b"\xdb\x08SYSTITLE\x07\x20\0\0\0\x01\r\n!0000\r\n"
    readout = DataReadout(raw)
    assert not readout.is_protected
    # The data lines, CR LF included, are an APDU han.protection describes
    assert protection.describe_protection(readout.payload) is not None

    assert readout.describe_protection() is None


def test_plain_readout_has_no_protection_to_describe() -> None:
    assert (
        DataReadout(frames.p1_readout_x25(IDENT, LINES)).describe_protection() is None
    )


def test_protection_of_content_too_short_for_its_tag_is_malformed() -> None:
    # Authenticated and encrypted (0x30), with a body of 3 octets: the tag needs 12
    raw = _with_end_line(f"/{IDENT}\r\n\r\n".encode() + b"\x00\x08\x30\0\0\0\x01abc!")
    readout = DataReadout(raw)
    assert readout.is_protected

    with pytest.raises(protection.MalformedProtectionError, match="tag"):
        readout.describe_protection()


def test_content_whose_length_misses_the_end_line_has_no_protection() -> None:
    # Read as text, as the constructor says, and not as encrypted content
    readout = DataReadout(_with_length_one_short(_readout()))

    assert not readout.is_protected
    assert readout.describe_protection() is None


def test_payload_of_encrypted_readout_is_unprotected_to_its_data_lines() -> None:
    unprotected = protection.unprotect(DataReadout(_readout()).payload, KEYS)

    assert unprotected.verified
    assert unprotected.content == "".join(f"{line}\r\n" for line in LINES).encode()


def test_plain_readout_is_not_protected() -> None:
    readout = DataReadout(frames.p1_readout_x25(IDENT, LINES))

    assert readout.is_valid
    assert not readout.is_protected


def _with_wrong_checksum(raw: bytes) -> bytes:
    return raw[: raw.rindex(b"!") + 1] + b"0000\r\n"


def _with_a_changed_cipher_octet(raw: bytes) -> bytes:
    changed = bytearray(raw)
    changed[_content_start(raw) + 20] ^= 0x01
    return bytes(changed)


@pytest.mark.parametrize("damage", [_with_wrong_checksum, _with_a_changed_cipher_octet])
def test_damaged_encrypted_readout_is_not_valid(
    damage: Callable[[bytes], bytes],
) -> None:
    assert not DataReadout(damage(_readout())).is_valid


def test_readout_whose_length_does_not_end_at_the_end_line_is_read_as_text() -> None:
    # Not valid, as text is not ASCII, but a readout: a damaged one, as before
    readout = DataReadout(_with_length_one_short(_readout()))

    assert not readout.is_protected
    assert not readout.is_valid


EXPECTED = {
    "meter_datetime": datetime(2026, 1, 15, 12, 0),
    "active_power_import_total": 1234567,
    "active_power_export_total": 12345,
    "active_power_import": 1234,
    "active_power_export": 0,
    "meter_id": "3130303030303031",
    "meter_manufacturer_id": "EGM",
    "meter_type_id": "G35",
}


@pytest.mark.parametrize(
    "keys",
    [
        pytest.param(KEYS, id="both-keys"),
        pytest.param(protection.SecurityKeys(ENCRYPTION_KEY), id="encryption-key-only"),
    ],
)
def test_encrypted_readout_is_decoded_with_the_keys(
    keys: protection.SecurityKeys,
) -> None:
    decoded = AutoDecoder(security_keys=keys).decode_message(DataReadout(_readout()))

    assert decoded is not None
    assert {key: decoded[key] for key in EXPECTED} == EXPECTED


def test_encrypted_readout_is_not_decoded_without_keys(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        decoded = AutoDecoder().decode_message(DataReadout(_readout()))

    assert decoded is None
    assert "no keys" in caplog.text


@pytest.mark.parametrize(
    ("keys", "logged"),
    [
        pytest.param(
            protection.SecurityKeys(ENCRYPTION_KEY, authentication_key=OTHER_KEY),
            "Check the keys",
            id="wrong-authentication-key",
        ),
        pytest.param(
            protection.SecurityKeys(OTHER_KEY),
            "encryption key may be wrong",
            id="wrong-encryption-key-only",
        ),
    ],
)
def test_encrypted_readout_is_not_decoded_with_a_wrong_key(
    keys: protection.SecurityKeys, logged: str, caplog: pytest.LogCaptureFixture
) -> None:
    decoded = AutoDecoder(security_keys=keys).decode_message(DataReadout(_readout()))

    assert decoded is None
    assert logged in caplog.text


def test_reader_reads_encrypted_readout_after_noise() -> None:
    raw = _readout()

    (readout,) = ModeDReader().read(b"noise\r\n" + raw)

    assert readout.as_bytes == raw
    assert readout.is_valid


def test_reader_reads_encrypted_readout_split_anywhere() -> None:
    raw = _readout()
    for split in range(len(raw) + 1):
        reader = ModeDReader()

        readouts = reader.read(raw[:split]) + reader.read(raw[split:])

        assert [r.as_bytes for r in readouts] == [raw], split


def test_reader_reads_encrypted_readout_one_octet_at_a_time() -> None:
    raw = _readout()
    reader = ModeDReader()

    readouts = [r for i in range(len(raw)) for r in reader.read(raw[i : i + 1])]

    assert [r.as_bytes for r in readouts] == [raw]


def test_reader_reads_encrypted_readouts_one_after_the_other() -> None:
    first = _readout()
    second = _readout(invocation_counter=1)

    readouts = ModeDReader().read(first + second + first)

    assert [r.as_bytes for r in readouts] == [first, second, first]


def test_reader_reads_plain_readout_after_encrypted_one() -> None:
    encrypted = _readout()
    plain = frames.p1_readout_x25(IDENT, LINES)

    readouts = ModeDReader().read(encrypted + plain)

    assert [r.as_bytes for r in readouts] == [encrypted, plain]
    assert [r.is_valid for r in readouts] == [True, True]


def test_reader_reads_the_next_readout_after_a_cut_encrypted_one() -> None:
    raw = _readout()
    cut = raw[:200]

    readouts = ModeDReader().read(cut + raw)

    assert [r.as_bytes for r in readouts] == [raw]
    assert readouts[0].is_valid


def test_reader_reads_the_next_readout_after_one_whose_length_is_wrong() -> None:
    raw = _readout()

    readouts = ModeDReader().read(_with_length_one_short(raw) + raw)

    assert [r.as_bytes for r in readouts] == [raw]


def test_reader_gives_up_an_encrypted_readout_longer_than_the_limit() -> None:
    raw = _readout()
    too_long = raw[: _content_start(raw)] + b"\x00\x83\x01\x00\x00"

    readouts = ModeDReader().read(too_long + raw)

    assert [r.as_bytes for r in readouts] == [raw]


def _with_length_octets(raw: bytes, first: bytes) -> bytes:
    # The same length after the A-XDR length octet first (0x82 to 0x84), and the
    # checksum of the readout so changed
    position = _content_start(raw) + 1
    padding = bytes(first[0] - 0x82)
    return _with_end_line(raw[:position] + first + padding + raw[position + 1 :])


def _with_length_in_four_octets(raw: bytes) -> bytes:
    return _with_length_octets(raw, b"\x84")


def test_readout_whose_length_has_four_octets_is_not_encrypted() -> None:
    # Not an A-XDR length that han.protection reads, so read as text, which it is not
    readout = DataReadout(_with_length_in_four_octets(_readout()))

    assert not readout.is_protected
    assert not readout.is_valid


def test_encrypted_readout_whose_length_has_three_octets_is_read() -> None:
    # The longest A-XDR length han.protection reads
    raw = _with_length_octets(_readout(), b"\x83")

    (readout,) = ModeDReader().read(raw)

    assert readout.as_bytes == raw
    assert readout.is_valid
    assert readout.is_protected
    assert protection.unprotect(readout.payload, KEYS).verified


def test_reader_gives_up_an_encrypted_readout_whose_length_has_no_octets() -> None:
    raw = _readout()
    no_octets = raw[: _content_start(raw)] + b"\x00\x80!00\r\n"

    readouts = ModeDReader().read(no_octets + raw)

    assert [r.as_bytes for r in readouts] == [raw]


def test_reader_gives_up_an_encrypted_readout_whose_length_has_four_octets() -> None:
    raw = _readout()

    readouts = ModeDReader().read(_with_length_in_four_octets(raw) + raw)

    assert [r.as_bytes for r in readouts] == [raw]


def test_reader_logs_a_readout_it_gives_up_as_a_warning_the_first_time(
    caplog: pytest.LogCaptureFixture,
) -> None:
    raw = _readout()
    reader = ModeDReader()

    with caplog.at_level(logging.DEBUG):
        reader.read(_with_length_one_short(raw) + raw + _with_length_one_short(raw))

    given_up = [r for r in caplog.records if "given up" in r.getMessage()]
    assert [r.levelno for r in given_up] == [logging.WARNING, logging.DEBUG]
    assert "encrypted content" in given_up[0].getMessage().lower()
    caplog.clear()
    ModeDReader().read(_with_length_one_short(raw))
    assert [r.levelno for r in caplog.records if "given up" in r.getMessage()] == [
        logging.WARNING
    ]


def test_payload_of_encrypted_readout_is_decoded_without_its_identification_line() -> (
    None
):
    decoded = AutoDecoder(security_keys=KEYS).decode_message_payload(
        DataReadout(_readout()).payload
    )

    assert decoded is not None
    assert decoded["active_power_import_total"] == EXPECTED["active_power_import_total"]
    assert decoded["meter_id"] == EXPECTED["meter_id"]
    assert "meter_manufacturer_id" not in decoded
    assert "meter_type_id" not in decoded


def test_data_lines_of_encrypted_readout_are_not_given() -> None:
    with pytest.raises(ValueError, match="encrypted"):
        _ = DataReadout(_readout()).data_lines


@pytest.mark.parametrize(
    "parse", [dlde.parse_p1_readout, dlde.decode_p1_readout], ids=["parse", "decode"]
)
def test_encrypted_readout_is_not_parsed_without_its_decrypted_content(
    parse: Callable[[DataReadout], object],
) -> None:
    with pytest.raises(ValueError, match="encrypted"):
        parse(DataReadout(_readout()))


def _with_line_feeds_only(raw: bytes) -> bytes:
    start = _content_start(raw)
    return _with_end_line(raw[:start].replace(b"\r\n", b"\n") + raw[start:])


def test_encrypted_readout_with_line_feeds_only_is_read() -> None:
    crlf = _readout()
    raw = _with_line_feeds_only(crlf)
    for split in range(len(raw) + 1):
        reader = ModeDReader()

        readouts = reader.read(raw[:split]) + reader.read(raw[split:])

        assert [r.as_bytes for r in readouts] == [raw], split
    readout = DataReadout(raw)
    assert readout.is_valid
    assert readout.is_protected
    assert readout.payload == DataReadout(crlf).payload
    (readout,) = ModeDReader().read(raw[:-2] + b"\n")
    assert readout.is_valid


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(
            _with_end_line(_readout().replace(b"EGM5G35\r\n", b"EGM5G35\xb5\r\n", 1)),
            id="identification-line",
        ),
        pytest.param(_readout()[:-2] + b"\xb5\r\n", id="end-line"),
    ],
)
def test_encrypted_readout_with_non_ascii_outside_its_content_is_not_valid(
    raw: bytes,
) -> None:
    readout = DataReadout(raw)

    assert readout.is_protected
    assert readout._invalid_reason() == "non-ASCII byte"


# A text readout with 0x00 first after its empty line: 0x00 is ASCII
TEXT_WITH_NUL = frames.p1_readout_x25(IDENT, ["\x00" + LINES[0], *LINES[1:]])


def test_text_readout_with_nul_after_the_empty_line_is_valid_text() -> None:
    readout = DataReadout(TEXT_WITH_NUL)

    assert readout.is_valid
    assert not readout.is_protected


def test_reader_gives_up_a_text_readout_with_nul_after_the_empty_line() -> None:
    # Read as encrypted content, whose length does not end at the end line. No meter
    # is known to send this; the readout after it is read.
    raw = _readout()

    readouts = ModeDReader().read(TEXT_WITH_NUL + raw)

    assert [r.as_bytes for r in readouts] == [raw]


def test_reader_reads_text_readout_with_nul_first_in_a_later_line() -> None:
    raw = frames.p1_readout_x25(IDENT, [LINES[0], "", "\x00" + LINES[1], *LINES[2:]])

    (readout,) = ModeDReader().read(raw)

    assert readout.as_bytes == raw
    assert readout.is_valid


def test_encrypted_readout_whose_length_has_three_octets_is_read_split_anywhere() -> (
    None
):
    raw = _with_length_octets(_readout(), b"\x83")
    for split in range(len(raw) + 1):
        reader = ModeDReader()

        first = reader.read(raw[:split])
        readouts = first + reader.read(raw[split:])

        assert [r.as_bytes for r in readouts] == [raw], split
        assert first == [] or split == len(raw), split


def test_reader_gives_up_a_length_that_is_not_an_axdr_length_when_it_arrives(
    caplog: pytest.LogCaptureFixture,
) -> None:
    reader = ModeDReader()

    with caplog.at_level(logging.WARNING):
        readouts = reader.read(b"/EGM5G35\r\n\r\n\x00\x80")

    assert readouts == []
    assert reader.is_in_hunt_mode
    assert "given up" in caplog.text


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"\x00\x00", id="no-octets"),
        pytest.param(b"\x00\x04\x30\x00\x00\x00", id="counter-cut"),
    ],
)
def test_content_too_short_for_security_control_and_counter_is_not_encrypted(
    content: bytes,
) -> None:
    # Read as text, as before
    raw = b"/EGM5G35\r\n\r\n" + content + b"!\r\n"

    readout = DataReadout(raw)

    assert not readout.is_protected
    assert readout.payload == b"\r\n" + content


def test_encrypted_readout_without_checksum_is_not_valid() -> None:
    raw = _readout()

    readout = DataReadout(raw[: raw.rindex(b"!") + 1] + b"\r\n")

    assert readout.is_protected
    assert not readout.is_valid


@pytest.mark.xfail(
    strict=True,
    reason="The reader waits for the length a cut readout claims, which may take "
    "the next readout as its content when the length ends at its '!'",
)
def test_reader_reads_the_next_readout_when_a_cut_length_ends_at_its_end_line() -> None:
    raw = _readout()
    claimed = raw.rindex(b"!") + len(b"/EGM5G35\r\n\r\n\x00\x82\x00\x00") - 2
    cut = b"/EGM5G35\r\n\r\n\x00\x82" + claimed.to_bytes(2, "big") + b"\r\n"

    readouts = ModeDReader().read(cut + raw)

    assert [r.as_bytes for r in readouts if r.is_valid] == [raw]


@pytest.mark.xfail(
    strict=True,
    reason="The reader waits for the length a cut readout claims before it reads "
    "the readouts after it",
)
def test_reader_gives_the_next_readout_before_the_claimed_length_has_arrived() -> None:
    plain = frames.p1_readout_x25(IDENT, LINES)
    cut = b"/EGM5G35\r\n\r\n\x00\x82\x10\x00\r\n"

    readouts = ModeDReader().read(cut + plain)

    assert [r.as_bytes for r in readouts] == [plain]
