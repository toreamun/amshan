"""Build synthetic meter frames for tests.

The frames are built from scratch with made-up values, so tests do not depend on
captured consumption data.
"""

from __future__ import annotations

from han.fastframecheck import FastFrameCheckSequence16

FLAG = b"\x7e"
LLC = bytes.fromhex("e6e700")


def checksum(data: bytes) -> bytes:
    """Return HDLC check sequence (HCS/FCS) as transmitted (little endian)."""
    return FastFrameCheckSequence16.compute_checksum(data, 0, len(data)).to_bytes(
        2, "little"
    )


def hdlc_frame(
    information: bytes,
    destination: bytes = b"\x41",
    source: bytes = b"\x08\x83",
    control: int = 0x13,
    flags: bool = True,
) -> bytes:
    """Build a HDLC frame (type 3 format) with correct HCS and FCS.

    A frame without information field has only FCS, no HCS.
    """
    address_control = destination + source + bytes([control])
    hcs_length = 2 if information else 0
    length = 2 + len(address_control) + hcs_length + len(information) + 2
    assert length < 0x800, "frame length must fit in 11 bits"
    frame_format = (0xA000 | length).to_bytes(2, "big")
    header = frame_format + address_control
    if information:
        header += checksum(header)
    body = header + information
    body += checksum(body)
    return FLAG + body + FLAG if flags else body


def data_notification(body: bytes, date_time: bytes = b"\x00") -> bytes:
    """Build LLC + DLMS data-notification APDU with the given notification body."""
    return LLC + b"\x0f" + b"\x40\x00\x00\x00" + date_time + body


def general_glo_ciphering() -> bytes:
    """Build a general-glo-ciphering APDU (tag 0xDB) without LLC.

    Made-up system title, security control 0x30 (authenticated encryption),
    invocation counter 1 and 32 octets standing for the ciphertext and
    authentication tag.
    """
    system_title = b"\x08" + b"SYSTITLE"
    content = b"\x30" + (1).to_bytes(4, "big") + bytes(range(32))
    return b"\xdb" + system_title + bytes([len(content)]) + content


# Made-up keys and system title for ciphered test messages
ENCRYPTION_KEY = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
AUTHENTICATION_KEY = bytes.fromhex("d0d1d2d3d4d5d6d7d8d9dadbdcdddedf")
SYSTEM_TITLE = b"KAM\x00\x00\x00\x00\x01"


def axdr_length(length: int) -> bytes:
    """Encode a length as A-XDR: one octet below 128, else 0x80 + the octet count."""
    if length < 0x80:
        return bytes([length])
    octets = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(octets)]) + octets


def ciphered(
    apdu: bytes,
    *,
    security_control: int = 0x30,
    encryption_key: bytes = ENCRYPTION_KEY,
    authentication_key: bytes = AUTHENTICATION_KEY,
    system_title: bytes = SYSTEM_TITLE,
    invocation_counter: int = 1,
) -> bytes:
    """Protect an APDU as a general-glo-ciphering APDU (tag 0xDB), without LLC.

    Built with AESGCM and AES-CTR of cryptography directly (Green Book Ed. 11,
    9.2.7.2.4): the initialization vector is the system title and the invocation
    counter; an authenticated APDU has the first 12 octets of the GCM tag, over the
    security control octet and the authentication key, and for an APDU that is only
    authenticated also the APDU. Only encrypted is GCM without tag, which is CTR from
    counter 2. A system title of no octets gives 8 zero octets in the initialization
    vector.
    """
    from cryptography.hazmat.primitives.ciphers import (  # noqa: PLC0415
        Cipher,
        algorithms,
        modes,
    )
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: PLC0415

    counter = invocation_counter.to_bytes(4, "big")
    iv = (system_title or bytes(8)) + counter
    sc = bytes([security_control])
    authenticated = bool(security_control & 0x10)
    encrypted = bool(security_control & 0x20)
    if encrypted and authenticated:
        sealed = AESGCM(encryption_key).encrypt(iv, apdu, sc + authentication_key)
        body = sealed[:-16] + sealed[-16:-4]
    elif encrypted:
        cipher = Cipher(algorithms.AES(encryption_key), modes.CTR(iv + b"\0\0\0\2"))
        encryptor = cipher.encryptor()
        body = encryptor.update(apdu) + encryptor.finalize()
    elif authenticated:
        aad = sc + authentication_key + apdu
        body = apdu + AESGCM(encryption_key).encrypt(iv, b"", aad)[:12]
    else:
        body = apdu
    content = sc + counter + body
    return (
        b"\xdb"
        + bytes([len(system_title)])
        + system_title
        + axdr_length(len(content))
        + content
    )


def obis(code: str) -> bytes:
    """Encode an OBIS code 'a.b.c.d.e.f' as COSEM octet-string."""
    return b"\x09\x06" + bytes(int(x) for x in code.split("."))


def octet_string(text: str) -> bytes:
    """Encode ASCII text as a COSEM octet-string, as Kaifa sends its list version."""
    data = text.encode("ascii")
    return b"\x09" + bytes([len(data)]) + data


def structure(*elements: bytes) -> bytes:
    """Encode a COSEM structure of the given elements."""
    return b"\x02" + bytes([len(elements)]) + b"".join(elements)


def visible_string(text: str) -> bytes:
    """Encode a COSEM visible-string."""
    data = text.encode("ascii")
    return b"\x0a" + bytes([len(data)]) + data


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
    clock_status: int = 0,
) -> bytes:
    """Encode a COSEM date-time (12 octets with the length octet first, no tag)."""
    return (
        b"\x0c"
        + year.to_bytes(2, "big")
        + bytes([month, day, day_of_week, hour, minute, second, hundredths])
        + deviation.to_bytes(2, "big", signed=True)
        + bytes([clock_status])
    )


def double_long_unsigned(value: int) -> bytes:
    """Encode a COSEM double-long-unsigned (type 6)."""
    return b"\x06" + value.to_bytes(4, "big")


def double_long(value: int) -> bytes:
    """Encode a COSEM double-long (type 5, signed 32 bit)."""
    return b"\x05" + value.to_bytes(4, "big", signed=True)


def boolean(value: bool) -> bytes:
    """Encode a COSEM boolean (type 3)."""
    return b"\x03" + (b"\x01" if value else b"\x00")


def unsigned(value: int) -> bytes:
    """Encode a COSEM unsigned (type 17, unsigned 8 bit)."""
    return b"\x11" + value.to_bytes(1, "big")


def long64(value: int) -> bytes:
    """Encode a COSEM long64 (type 20, signed 64 bit)."""
    return b"\x14" + value.to_bytes(8, "big", signed=True)


def long64_unsigned(value: int) -> bytes:
    """Encode a COSEM long64-unsigned (type 21, unsigned 64 bit)."""
    return b"\x15" + value.to_bytes(8, "big")


def integer(value: int) -> bytes:
    """Encode a COSEM integer (type 15, signed 8 bit)."""
    return b"\x0f" + value.to_bytes(1, "big", signed=True)


def long(value: int) -> bytes:
    """Encode a COSEM long (type 16, signed 16 bit)."""
    return b"\x10" + value.to_bytes(2, "big", signed=True)


def long_unsigned(value: int) -> bytes:
    """Encode a COSEM long-unsigned (type 18)."""
    return b"\x12" + value.to_bytes(2, "big")


def scaler_unit(scaler: int, unit: int) -> bytes:
    """Encode a COSEM scaler-unit structure."""
    return (
        b"\x02\x02\x0f"
        + scaler.to_bytes(1, "big", signed=True)
        + b"\x16"
        + bytes([unit])
    )


def aidon_register(code: str, value: bytes, scaler: int, unit: int) -> bytes:
    """Encode an Aidon style register element (obis, value, scaler-unit)."""
    return b"\x02\x03" + obis(code) + value + scaler_unit(scaler, unit)


def aidon_list(*elements: bytes) -> bytes:
    """Encode an Aidon style array of elements."""
    return b"\x01" + bytes([len(elements)]) + b"".join(elements)


def p1_readout(ident: str, lines: list[str]) -> bytes:
    """Build a P1 (IEC 62056-21 mode D) readout with correct CRC16."""
    body = f"/{ident}\r\n\r\n" + "".join(f"{line}\r\n" for line in lines) + "!"
    crc = crc16_arc(body.encode("ascii"))
    return (body + f"{crc:04X}\r\n").encode("ascii")


def p1_readout_x25(ident: str, lines: list[str]) -> bytes:
    """Build a P1 readout ending with CRC-16/X-25, low byte first, as GAMA 350 sends."""
    content = "".join(f"{line}\r\n" for line in lines).encode("ascii")
    return _with_x25_end_line(f"/{ident}\r\n\r\n".encode("ascii") + content)


def _with_x25_end_line(body: bytes) -> bytes:
    """Return the readout with "!" and the CRC-16/X-25 of all before it, low byte first.

    The CRC covers the "!" too.
    """
    body += b"!"
    crc = crc16_x25(body)
    return body + f"{crc & 0xFF:02X}{crc >> 8:02X}\r\n".encode("ascii")


def p1_protected_readout(
    ident: str,
    lines: list[str],
    *,
    encryption_key: bytes = ENCRYPTION_KEY,
    authentication_key: bytes = AUTHENTICATION_KEY,
    invocation_counter: int = 0,
) -> bytes:
    """Build an encrypted P1 readout as Elgama and Kaifa meters of Stoen send it.

    The identification line and an empty line, then a general-glo-ciphering APDU
    without its tag octet and with a system title of no octets: 0x00, the A-XDR
    length, security control 0x30, the invocation counter, the ciphertext of the
    data lines and the 12-octet authentication tag. The initialization vector is 8
    zero octets and the invocation counter. The end line has the CRC-16/X-25 of the
    readout up to and including "!", low byte first.
    """
    apdu = ciphered(
        "".join(f"{line}\r\n" for line in lines).encode("ascii"),
        encryption_key=encryption_key,
        authentication_key=authentication_key,
        system_title=b"",
        invocation_counter=invocation_counter,
    )
    # Without the tag octet of the APDU
    return _with_x25_end_line(f"/{ident}\r\n\r\n".encode("ascii") + apdu[1:])


def crc16_x25(data: bytes) -> int:
    """CRC-16/X-25: polynomial 0x1021 (0x8408 reflected), initial value and XOR 0xFFFF.

    Bit by bit, apart from han.fastframecheck, so that the readouts the tests build
    do not take their checksum from the code under test.
    """
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc ^ 0xFFFF


def crc16_arc(data: bytes) -> int:
    """CRC-16/ARC used by P1 (IEC 62056-21 mode D) readouts."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def aidon_frame_with_last_octet(value: int) -> bytes:
    """A valid Aidon HDLC frame whose last octet before the closing flag is ``value``.

    The last octet is the high byte of the frame check sequence. Used to build frames
    ending with 0x7D (HDLC control escape).
    """
    for n in range(100_000):
        frame = hdlc_frame(
            data_notification(
                aidon_list(
                    aidon_register("1.0.1.7.0.255", double_long_unsigned(n), 0, 27)
                )
            )
        )
        if frame[-2] == value:
            return frame
    raise AssertionError("no such frame found")
