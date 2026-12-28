"""
Read and decode P1 readouts (IEC 62056-21 mode D telegrams).

A meter with a P1 port sends readouts as ASCII text at a fixed interval (every ten
seconds in DSMR P1 4.2.2, 5)::

    /XXX5Identification CR LF
    CR LF
    data lines CR LF
    !CRC CR LF

DSMR bases the protocol on protocol mode D in IEC 62056-21 (DSMR P1 4.2.2, 5), and
documents its exceptions: for example the transfer speed does not conform to mode D
(5.1), and the end line has a CRC (5.2). Meters do not all send exactly the same
format, so the reader and decoder are lenient: a readout without CRC is accepted,
the CRC may be CRC-16/X-25 written low byte first instead of the CRC-16/ARC of
DSMR (Elgama and Kaifa meters of the Polish grid operator Stoen), and data lines
without address or value are skipped.

Elgama and Kaifa meters of the Polish grid operator Stoen may send the data lines
encrypted: after the identification line and the empty line comes a
general-glo-ciphering APDU without its tag octet and with a system title of no octets
(0x00 first), then the end line, whose CRC covers the readout as sent. The reader reads
such content by its A-XDR length, as it may hold "!" and line feeds, and the end line
must follow right after it. DataReadout.payload is then the APDU, which
AutoDecoder.decode_message decrypts with the keys and decodes with the identification
line. A text readout with 0x00 first after its empty line is read as such content
too, and so given up by the reader; no meter is known to send one.

A value with a known unit (in any case, and with spaces around it) is decoded as a
number in W, Wh, VA, VAh, var, varh, V, A or Hz: a value in kW, kWh, kVA, kVAh, kvar or
kvarh is multiplied by 1000 exactly. A value in W, Wh, VA, VAh or a kilo unit is an
integer when whole, else a float (so 0.012 kvar is the integer 12); a value in V, A,
var, varh or Hz is always a float. A value without a known unit is kept as text, except
the meter time, which is a datetime, the power factors when they have no unit, which
are floats, and the counts of power failures and of voltage sags and swells, which are
integers. A power factor with a unit, of any kind, is kept as text, and a count with
a unit, of any kind, is left out.

Only data lines with exactly one value are decoded. A data line the decoder cannot read
is left out and logged, so the other values of the readout are kept. It may be a value
that is not valid (a value with a known unit or a power factor that is not a number, or
is too large for a float, or a count that is not digits only without a unit), or a
format the decoder does not know (several values, an address that is not an OBIS code
such as F.F, a time in a form the decoder does not know, or a line that cannot be split
into address and values: a missing ")", text after the last value, or a value with more
than one "*"). A line of a known field is logged as a warning the first time for that
field, any other line at debug level.

Values are keyed by the groups C.D.E of their OBIS code, so of several lines with the
same key, such as the lines of M-Bus devices in DSMR, the last is kept. When no line
can be read, decode_p1_readout_content raises ValueError, while decode_p1_readout still
gives the manufacturer, and the meter type when there is one, from the identification
line.

See docs/references.md for the documents referred to.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Context, Decimal, localcontext
from functools import cached_property
from re import Pattern
from re import compile as regex_compile
from typing import cast

from han import obis_map, protection
from han.common import MeterMessageBase, MeterMessageType, MeterReaderBase
from han.fastframecheck import crc16_x25
from han.obis import Obis

__all__ = [
    "DataReadout",
    "DataSet",
    "DataSetValue",
    "Ident",
    "ModeDReader",
    "decode_p1_readout",
    "decode_p1_readout_content",
    "parse_p1_readout",
    "parse_p1_readout_content",
]


_LOGGER = logging.getLogger(__name__)

# A readout starts with "/" (the identification line) and its last line starts with "!".
START_CHARACTER_HEX = 0x2F
END_CHARACTER_HEX = 0x21
LF_CHARACTER = 0x0A
# Longest readout, and longest line without line feed, that the P1 reader keeps. Longer
# is discarded, as it is most likely noise or a readout whose end line was lost. A readout can be
# about 11 520 characters: DSMR P1 5.0.2, 6.1 requires 115200 baud, 8N1 (10 bits per
# character), and the whole telegram within one second; 16383 leaves room above that.
# The example in DSMR P1 4.2.2, 5.13 is about 1100 bytes.
_MAX_BUFFER_LENGTH = 16383


# Identification line: "/", the manufacturer's three letter FLAG ID, a digit (5 in
# DSMR P1 4.2.2, 5.2), optional backslash sequences, and up to 16 characters chosen
# by the manufacturer. Example from DSMR P1 4.2.2, 5.13: "/ISk5\2MT382-1000". The
# letters of the FLAG ID may be lower case: meters of a Dutch grid operator send
# "/Ene5\XS210 ESMR 5.0".
_ident_pattern: Pattern[str] = regex_compile(
    r"\/(?P<MANID>[a-zA-Z]{3})(?P<BAUDID>\d)((\\\w)*)(?P<ID>[ -~]{1,16})?(\r\n)?$"
)
# The same pattern for the reader, which searches lines of bytes.
_ident_line_pattern: Pattern[bytes] = regex_compile(_ident_pattern.pattern.encode())


@dataclass
class DataSetValue:
    """Represent a data set value with optional unit."""

    value: str
    """Value: 32 printable characters maximum with the exception of (, ), *, / and !. """

    unit: str | None
    """Unit: 16 printable characters maximum except for (, ), / and !."""

    @classmethod
    def parse(cls, value: str) -> DataSetValue:
        """Parse from string."""
        match value.split("*"):
            case [single]:
                return cls(single, None)
            case [number, unit]:
                return cls(number, unit)
            case _:
                raise ValueError("Found multiple value unit separators (*).")


@dataclass
class DataSet:
    """
    Readout dataset.

    To reduce the quantity of data, the address and/or the unit information and can be dispensed with,
    provided that an unambiguous correlation exists. For example, the identification code or the
    unit information is not necessary for a sequence of similar values (sequence of historical values)
    on condition that the evaluation unit can clearly establish the identification code and
    unit of the succeeding values from the first value of a sequence.
    """

    address: str
    """Identification number or address: 16 printable characters maximum with the exception of (, ), /, and !."""

    values: list[DataSetValue]
    """List of values."""

    @classmethod
    def parse_data_block(cls, data: str) -> list[DataSet]:
        """Parse data set lines into a list of data sets.

        A line without address or value is skipped. A line that cannot be split into
        address and values is left out and logged, so that the other lines are kept.
        """
        items: list[DataSet] = []
        for data_line in data.splitlines():
            line = data_line.strip()
            try:
                items.extend(cls._parse_line(line))
            except ValueError as ex:
                address = line.partition("(")[0]
                _log_left_out(_field_of_address(address), repr(line), ex)

        return items

    @classmethod
    def _parse_line(cls, line: str) -> list[DataSet]:
        """Parse one data line, or raise ValueError when it cannot be split."""
        items: list[DataSet] = []
        pos = 0
        while pos < len(line):
            address_end = line.find("(", pos)
            if pos == 0 and address_end <= 0:
                break  # no address or no value: the line is skipped, as before
            if address_end == -1:
                msg = f"Text after the last value in data line: {line!r}"
                raise ValueError(msg)
            address = line[pos:address_end]
            values: list[DataSetValue] = []
            pos = address_end
            while pos < len(line) and line[pos] == "(":
                value_end = line.find(")", pos)
                if value_end == -1:
                    msg = f"Missing ')' in data line: {line!r}"
                    raise ValueError(msg)
                values.append(DataSetValue.parse(line[pos + 1 : value_end]))
                pos = value_end + 1
            items.append(cls(address, values))
        return items


class Ident:
    """Identification message."""

    def __init__(self, ident_line: str) -> None:
        """Initialize Ident."""
        match = _ident_pattern.match(ident_line)
        if not match:
            raise ValueError(f"{ident_line}' is not an ident message.")
        self._match = match

    @property
    def manufacturer_id(self) -> str:
        """
        Manufacturer's identification (FLAG ID) comprising three letters.

        See https://www.dlms.com/flag-id/flag-id-list
        """
        return cast(str, self._match.group("MANID"))

    @property
    def identification(self) -> str | None:
        """Manufacturer specific identification."""
        return cast(str, self._match.group("ID"))

    @staticmethod
    def is_ident_line(line: str) -> bool:
        """Return true if line match ident pattern."""
        return bool(_ident_pattern.match(line))

    def __str__(self) -> str:
        """Return readout as text."""
        return self._match.string


# An encrypted readout (see DataReadout.is_protected) has an empty line after its
# identification line, then content that begins with a system title of no octets. Its
# payload gets the tag of a general-glo-ciphering APDU in front.
_EMPTY_LINES = (b"\r\n", b"\n")
_PROTECTED_CONTENT_START = b"\x00"
_GENERAL_GLO_CIPHERING_TAG = bytes((protection._GENERAL_GLO_CIPHERING_TAG,))

# Encrypted content has at least its security control and invocation counter after its
# length
_PROTECTED_CONTENT_MIN_LENGTH = 5

# Put after the length octets that have arrived, to tell a length that may still come
# from one that cannot: it makes the first octet or the octets after 0x8n a length of
# at least 129, so that only a first octet han.protection does not read is refused
_LENGTH_STILL_TO_COME = b"\x81\xff\xff\xff"


def _protected_content_start(data: bytes | bytearray, data_pos: int) -> int | None:
    """Return where encrypted content begins after the empty line, or None."""
    for empty_line in _EMPTY_LINES:
        start = data_pos + len(empty_line)
        if data.startswith(empty_line, data_pos) and data.startswith(
            _PROTECTED_CONTENT_START, start
        ):
            return start
    return None


def _protected_content_length(data: bytes | bytearray, start: int) -> int:
    """
    Return the number of octets of the encrypted content at start.

    The content is 0x00 (no system title), an A-XDR length and as many octets, all
    counted. Raise MalformedProtectionError when the length has not all arrived, is
    not an A-XDR length that han.protection reads, or is too short for a security
    control octet and an invocation counter.
    """
    length, end = protection._axdr_length(data, start + 1)
    if length < _PROTECTED_CONTENT_MIN_LENGTH:
        msg = f"Encrypted content of {length} octets"
        raise protection.MalformedProtectionError(msg)
    return end - start + length


class DataReadout(MeterMessageBase):
    """Mode D data readout."""

    def __init__(self, readout: bytes) -> None:
        """
        Initialize DataReadout.

        Raise ValueError when the readout does not start with "/" or has no "!".
        Content that begins as encrypted content (see is_protected) but whose length
        does not end at "!" is read as text, which is not valid unless it is ASCII.
        """
        self._readout = readout.lstrip()
        if not self._readout or self._readout[0] != START_CHARACTER_HEX:
            raise ValueError("Readout must start with '/' character")

        self._data_pos = self._readout.find(LF_CHARACTER) + 1
        self._protected_pos = _protected_content_start(self._readout, self._data_pos)
        if self._protected_pos is not None:
            # The end line follows the encrypted content, which may have "!" too
            try:
                end = self._protected_pos + _protected_content_length(
                    self._readout, self._protected_pos
                )
            except protection.MalformedProtectionError:
                end = len(self._readout)
            if not self._readout.startswith(b"!", end):
                self._protected_pos = None
        self._end_pos = (
            self._readout.find(END_CHARACTER_HEX)
            if self._protected_pos is None
            else end
        )
        if self._end_pos == -1:
            raise ValueError(
                "Readout must have an end line starting with '!' character."
            )

        self._ident: Ident | None = None

    def __len__(self) -> int:
        """Length of readout bytes."""
        return len(self._readout)

    @property
    def message_type(self) -> MeterMessageType:
        """Return MeterMessageType of message."""
        return MeterMessageType.P1

    @property
    def is_protected(self) -> bool:
        """
        Return True when the readout has encrypted content in place of data lines.

        Elgama and Kaifa meters of Stoen (Poland) send the identification line, an
        empty line, a general-glo-ciphering APDU without its tag octet and with a
        system title of no octets (0x00 first), and the end line right after it. This
        is told by that form (with a length that has room for the security control
        octet and the invocation counter), not by decrypting, and is_valid also asks for
        the CRC these meters send. payload is then the APDU with its tag
        octet put back, for han.protection and AutoDecoder with keys; data_lines,
        parse_p1_readout and decode_p1_readout without content raise ValueError.
        """
        return self._protected_pos is not None

    def describe_protection(self) -> protection.ProtectionInfo | None:
        """
        Return how the readout is protected, or None if it is not (see is_protected).

        As han.protection.describe_protection() of payload, with the manufacturer from
        the identification line, as the system title of these readouts has no octets.
        manufacturer_id is None when the identification line cannot be read. Content
        whose length does not end at "!" is read as text (see the constructor), so it
        gives None too. The CRC is not checked (see is_valid). Raise
        MalformedProtectionError if content read as encrypted is not protected as it
        says.
        """
        if self._protected_pos is None:
            return None
        described = protection.describe_protection(self.payload)
        if described is None or described.manufacturer_id is not None:
            return described
        try:
            manufacturer_id = self.identification_line.manufacturer_id
        except ValueError:
            return described
        return replace(described, manufacturer_id=manufacturer_id)

    @property
    def is_valid(self) -> bool:
        """
        Return True when the readout is valid.

        It must be ASCII (but for encrypted content), its identification and end lines
        must parse, and its CRC must match the end line when the end line has one (a
        text readout without CRC is valid, an encrypted one is not). The CRC may be
        CRC-16/ARC or CRC-16/X-25 low byte first; it covers encrypted content as sent.
        """
        return self._invalid_reason() is None

    def _invalid_reason(self) -> str | None:
        """Return why the readout is not valid, or None when it is."""
        if self._protected_pos is None:
            text_parts = [self._readout]
        else:
            text_parts = [
                self._readout[: self._protected_pos],
                self._readout[self._end_pos :],
            ]
        if not all(part.isascii() for part in text_parts):
            return "non-ASCII byte"
        try:
            expected_checksum = self.expected_checksum
            self._ident = self.identification_line
        except ValueError as ex:
            return f"bad identification or end line: {ex}"
        if expected_checksum is None and self._protected_pos is not None:
            # As the meters that encrypt send it, and the content is not text to check
            return "encrypted content without CRC"
        # CRC-16/X-25 only when CRC-16/ARC does not match: DSMR specifies ARC, and only
        # meters of Stoen are known to send X-25
        if expected_checksum is None or expected_checksum == self._calculated_crc:
            return None
        if expected_checksum != self._calculated_crc_x25:
            return (
                f"CRC-16/ARC is {self._calculated_crc:04X} and CRC-16/X-25 low byte "
                f"first is {self._calculated_crc_x25:04X}, end line has "
                f"{expected_checksum:04X}"
            )
        return None

    @property
    def as_bytes(self) -> bytes:
        """Return raw data."""
        return bytes(self._readout)

    @property
    def payload(self) -> bytes:
        """
        Readout data block as bytes.

        For an encrypted readout (see is_protected), its general-glo-ciphering APDU,
        with the tag octet 0xDB put back in front, not the data lines.
        """
        if self._protected_pos is not None:
            return _GENERAL_GLO_CIPHERING_TAG + bytes(
                self._readout[self._protected_pos : self._end_pos]
            )
        return bytes(self._readout[self._data_pos : self._end_pos])

    @property
    def identification_line(self) -> Ident:
        """Identification line (first line of data readout)."""
        if self._ident is None:
            self._ident = Ident(self._readout[: self._data_pos].decode("ascii").strip())
        return self._ident

    @property
    def end_line(self) -> str:
        """End line (last line of data readout)."""
        return self._readout[self._end_pos :].decode("ascii").strip()

    @property
    def expected_checksum(self) -> int | None:
        """Checksum from end line."""
        end = self.end_line
        if len(end) > 1:
            return int(end[1:].strip(), base=16)
        return None

    @property
    def data_lines(self) -> list[str]:
        """
        Return data lines.

        Raises ValueError (UnicodeDecodeError) when the data is not ASCII, which
        is_valid reports as an invalid readout, and ValueError when it is encrypted.
        """
        if self._protected_pos is not None:
            raise ValueError("The data lines of the readout are encrypted.")
        data = self._readout[self._data_pos : self._end_pos]
        return [line for line in data.decode("ascii").splitlines() if len(line.strip())]

    def __str__(self) -> str:
        """Return readout as text (non-ASCII bytes as escapes, e.g. \\xff)."""
        return self._readout.decode("ascii", errors="backslashreplace")

    def __repr__(self) -> str:
        """Return the “official” string representation."""
        return str(self)

    @property
    def _checked_bytes(self) -> bytes:
        """Return the readout from "/" up to and including "!", which the CRC covers."""
        return self._readout[0 : self._end_pos + 1]

    @cached_property
    def _calculated_crc(self) -> int:
        # CRC-16/ARC: least significant bit first, without XOR in or out (DSMR P1
        # 4.2.2, 5.2)
        crc = 0x0000
        for byte in self._checked_bytes:
            crc ^= byte
            for _ in range(8):
                if crc & 0x01:
                    crc >>= 1
                    crc ^= 0xA001  # CRC16 polynomial x16 + x15 + x2 +1
                else:
                    crc >>= 1
        return crc

    @cached_property
    def _calculated_crc_x25(self) -> int:
        # CRC-16/X-25 over the same bytes, as the end line shows it: low byte first.
        # Elgama and Kaifa meters of Stoen (Poland) send it instead of CRC-16/ARC.
        crc = crc16_x25(self._checked_bytes)
        return (crc & 0xFF) << 8 | crc >> 8


class ModeDReader(MeterReaderBase[DataReadout]):
    """Direct Local Data Exchange mode D data reader."""

    def __init__(self) -> None:
        """Initialize ModeDReader."""
        self._buffer = bytearray()  # bytes after the last line feed
        self._raw_data = bytearray()  # lines of the readout being read
        # The identification line and an empty line are read: encrypted content
        # (0x00 first) may follow, which is read by its length, not by lines
        self._content_may_follow = False
        self._given_up = False  # a readout has been given up and logged as a warning

    @property
    def is_in_hunt_mode(self) -> bool:
        """Return True when reader is hunting for start of readout."""
        return not self._raw_data

    def read(self, data_chunk: bytes) -> list[DataReadout]:
        """
        Call this function to read chunks of bytes.

        :param data_chunk: next bytes to parsed.
        :return: readout when a readout is complete (both with correct and incorrect checksum).
        """
        readouts_received: list[DataReadout] = []
        self._buffer.extend(data_chunk)

        while True:
            if self._content_may_follow:
                if not self._buffer:
                    break
                if not self._buffer.startswith(_PROTECTED_CONTENT_START):
                    self._content_may_follow = False
                elif not self._read_protected_content():
                    break
                continue
            lf_pos = self._buffer.find(LF_CHARACTER)
            if lf_pos < 0:
                break
            line = self._buffer[: lf_pos + 1]
            del self._buffer[: lf_pos + 1]
            readout = self._read_line(line)
            if readout is not None:
                readouts_received.append(readout)

        if len(self._buffer) > _MAX_BUFFER_LENGTH:
            # Keep the end from the first "/" within the limit, which may be the
            # start of a readout that is still arriving. (Not the last "/", as the
            # identification line may have one too.)
            _LOGGER.debug("Line without line feed is too long, discarding it")
            start = self._buffer.find(
                START_CHARACTER_HEX, len(self._buffer) - _MAX_BUFFER_LENGTH
            )
            del self._buffer[: start if start >= 0 else len(self._buffer)]
            self._raw_data.clear()
            self._content_may_follow = False

        return readouts_received

    def _read_protected_content(self) -> bool:
        """
        Read the encrypted content at the start of the buffer.

        Return False when more bytes are needed. The content is 0x00, an A-XDR length
        and as many octets (see DataReadout.is_protected); "!" and line feeds in it are
        data. The readout is given up when the length is not an A-XDR length that
        han.protection reads, is too long, or does not end at the end line.
        """
        try:
            length = _protected_content_length(self._buffer, 0)
        except protection.MalformedProtectionError:
            try:
                _protected_content_length(self._buffer + _LENGTH_STILL_TO_COME, 0)
            except protection.MalformedProtectionError:
                length = _MAX_BUFFER_LENGTH  # not a length: given up below
            else:
                return False
        if len(self._raw_data) + length > _MAX_BUFFER_LENGTH:
            self._give_up("has no valid length or is too long")
            return True
        if len(self._buffer) <= length:
            return False
        if self._buffer[length] != END_CHARACTER_HEX:
            self._give_up("is not followed by the end line")
            return True
        self._raw_data.extend(self._buffer[:length])
        del self._buffer[:length]
        self._content_may_follow = False
        return True

    def _give_up(self, reason: str) -> None:
        """
        Give up the readout being read, and hunt for the next one in the buffer.

        The buffer still has the bytes taken for its content, where the next readout
        may begin when this one was cut. Logged as a warning the first time for this
        reader, then at debug level, as no readout comes of it.
        """
        _LOGGER.log(
            logging.DEBUG if self._given_up else logging.WARNING,
            "Encrypted content of a P1 readout %s, the readout is given up (later "
            "ones are logged at debug level)",
            reason,
        )
        self._given_up = True
        self._raw_data.clear()
        self._content_may_follow = False

    def _read_line(self, line: bytearray) -> DataReadout | None:
        # When hunting, a readout may start after noise on the same line. While
        # reading a readout, a new identification line at the start of a line means
        # that the end of the readout was lost. A "/" later in a line is data, for
        # example in a text message.
        hunting = self.is_in_hunt_mode
        ident = (
            _ident_line_pattern.search(line)
            if hunting
            else _ident_line_pattern.match(line)
        )
        if ident is not None:
            if not hunting:
                _LOGGER.debug("New readout before end line, discarding readout")
            _LOGGER.debug("Ident line found: %r", ident.group())
            self._raw_data[:] = line[ident.start() :]
        elif hunting:
            return None
        else:
            self._raw_data.extend(line)
            # An empty line right after the identification line
            self._content_may_follow = (
                line in _EMPTY_LINES and self._raw_data.count(LF_CHARACTER) == 2  # noqa: PLR2004
            )

        if len(self._raw_data) > _MAX_BUFFER_LENGTH:
            _LOGGER.debug("Readout is too long, discarding it")
            self._raw_data.clear()
            # The line may hold the start of the next readout after noise.
            return None if hunting else self._read_line(line)

        if ident is None and line[0] == END_CHARACTER_HEX:
            readout = DataReadout(bytes(self._raw_data))
            if _LOGGER.isEnabledFor(logging.DEBUG):
                reason = readout._invalid_reason()
                _LOGGER.debug(
                    "Readout received%s:\n%s",
                    f", invalid ({reason})" if reason else "",
                    readout,
                )
            self._raw_data.clear()
            return readout
        return None


# The meter time forms the P1 decoder reads. DSMR writes YYMMDDhhmmss with an S (DST
# active) or W (DST not active) suffix (DSMR P1 4.2.2, 5.4). A NES meter writes
# YYYYMMDD hh:mm:ss; YYYY-MM-DD hh:mm:ss is read too, as other P1 readers read it.
_P1_TIME_PATTERNS = (
    regex_compile(
        r"(?P<yy>\d{2})(?P<month>\d{2})(?P<day>\d{2})"
        r"(?P<hour>\d{2})(?P<minute>\d{2})(?P<second>\d{2})[SW]?"
    ),
    regex_compile(
        r"(?P<year>\d{4})(?P<month>\d{2})(?P<day>\d{2}) "
        r"(?P<hour>\d{2}):(?P<minute>\d{2}):(?P<second>\d{2})"
    ),
    regex_compile(
        r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2}) "
        r"(?P<hour>\d{2}):(?P<minute>\d{2}):(?P<second>\d{2})"
    ),
)


def _parse_p1_datetime(value: str) -> datetime:
    """Parse a P1 meter time to a naive datetime (local time, no time zone).

    The forms are in _P1_TIME_PATTERNS; the DSMR suffix is ignored. Another form, or a
    date or time that does not exist, raises ValueError.
    """
    for pattern in _P1_TIME_PATTERNS:
        if match := pattern.fullmatch(value):
            parts = match.groupdict()
            year = int(parts["year"]) if "year" in parts else 2000 + int(parts["yy"])
            return datetime(  # noqa: DTZ001 - naive by design, see above
                year,
                int(match["month"]),
                int(match["day"]),
                int(match["hour"]),
                int(match["minute"]),
                int(match["second"]),
            )
    msg = f"Not a P1 time: {value!r}"
    raise ValueError(msg)


def parse_p1_readout(
    readout: DataReadout,
) -> list[DataSet]:
    """Parse data readout content.

    Raise ValueError when the content is not ASCII, or when it is encrypted (see
    DataReadout.is_protected).
    """
    if readout.is_protected:
        raise ValueError("The data lines of the readout are encrypted.")
    return parse_p1_readout_content(readout.payload)


def parse_p1_readout_content(
    content: bytes,
) -> list[DataSet]:
    """Parse data readout content.

    A line without address or value is skipped, and one that cannot be split into
    address and values is left out and logged. Raise ValueError when the content is
    not ASCII.
    """
    if not content.isascii():
        raise ValueError("Readout must be ascii.")
    return DataSet.parse_data_block(content.decode("ascii"))


# Units of active and apparent power and energy, and of kilo reactive power and energy,
# with the factor to the unit given in the result: W, Wh, VA, VAh, var or varh. V, A,
# var, varh and Hz are not here: they are always floats (see _decode_item).
_FACTOR_TO_BASE_UNIT = {
    "w": 1,
    "wh": 1,
    "va": 1,
    "vah": 1,
    "kw": 1000,
    "kwh": 1000,
    "kva": 1000,
    "kvah": 1000,
    "kvar": 1000,
    "kvarh": 1000,
}


def _decode_parsed(
    parsed: list[DataSet],
) -> dict[str, str | int | float | datetime]:
    decoded: dict[str, str | int | float | datetime] = {}

    for item in parsed:
        # A line the decoder cannot read, whether its value is not valid or its format
        # is not known, is left out and logged, so that the other values are kept.
        try:
            element_name, value = _decode_item(item)
        except ValueError as ex:
            _log_line_left_out(item, ex)
            continue
        decoded[element_name] = value

    return decoded


# Known fields already logged as a warning when a line of theirs could not be read. The
# set is for the process, across meters, and is not emptied when a field is read again.
_fields_warned: set[str] = set()


def _log_line_left_out(item: DataSet, reason: ValueError) -> None:
    """Log a line that is split but cannot be read, as _log_left_out."""
    field = _field_of_address(item.address) if len(item.values) == 1 else None
    _log_left_out(field, item, reason)


def _field_of_address(address: str) -> str | None:
    """Return the name of the field of an OBIS address, or None."""
    try:
        return obis_map.obis_name_map.get(Obis.from_string(address).to_group_cde_str())
    except ValueError:
        return None


def _log_left_out(field: str | None, line: object, reason: ValueError) -> None:
    """Log a line that cannot be read.

    A line of a known field, such as the active power, is a warning the first time for
    that field, then at debug level, so that a value that is never read is seen; other
    lines (several values, an unknown or invalid address) are at debug level. The line
    is formatted only when the record is written.
    """
    if field is not None and field not in _fields_warned:
        _fields_warned.add(field)
        _LOGGER.warning("P1 field %s not read from line %s: %s", field, line, reason)
    else:
        _LOGGER.debug("P1 line %s not decoded: %s", line, reason)


# Fields whose values have no unit but are numbers, as 1-0:13.7.0(0.992); the counts
# (_COUNT_FIELDS) are integers, and other values without a unit are kept as text
_UNITLESS_NUMBER_FIELDS = frozenset(
    {
        obis_map.FIELD_POWER_FACTOR,
        obis_map.FIELD_POWER_FACTOR_L1,
        obis_map.FIELD_POWER_FACTOR_L2,
        obis_map.FIELD_POWER_FACTOR_L3,
    }
)


# Counts, sent as whole numbers without a unit, as 0-0:96.7.21(00004) (DSMR P1 5.0.2,
# 6.12: F5(0,0))
_COUNT_FIELDS = frozenset(
    {
        obis_map.FIELD_POWER_FAILURES,
        obis_map.FIELD_LONG_POWER_FAILURES,
        obis_map.FIELD_VOLTAGE_SAGS_L1,
        obis_map.FIELD_VOLTAGE_SAGS_L2,
        obis_map.FIELD_VOLTAGE_SAGS_L3,
        obis_map.FIELD_VOLTAGE_SWELLS_L1,
        obis_map.FIELD_VOLTAGE_SWELLS_L2,
        obis_map.FIELD_VOLTAGE_SWELLS_L3,
    }
)


def _decode_item(item: DataSet) -> tuple[str, str | int | float | datetime]:
    """Return the name and value of a data line, or raise ValueError."""
    # Lines with several values, like the power failure log
    # 1-0:99.97.0(2)(0-0:96.7.19)(TST)(value*s)... or a gas reading with its time stamp
    # (DSMR P1 4.2.2, 5.10 and 5.11), are not decoded.
    if len(item.values) != 1:
        msg = f"it has {len(item.values)} values"
        raise ValueError(msg)
    (data,) = item.values
    obis = Obis.from_string(item.address)
    obis_group_cde = obis.to_group_cde_str()
    element_name = obis_map.obis_name_map.get(obis_group_cde, obis_group_cde)
    if obis.a == 0 and obis.b:
        # In DSMR, an abstract object with a group B other than 0 (1 to 4) belongs to
        # an M-Bus device, such as a gas meter (DSMR P1 5.0.2, 6.12 and the example in
        # 6.13). The key has no group B, so the value is keyed as if it were the
        # meter's own: of lines with the same C.D.E, the last is kept. (A gas reading
        # with its time has several values and is left out before this.)
        _LOGGER.debug(
            "P1 line %s is of M-Bus device %d, keyed as %s", item, obis.b, element_name
        )

    unit = data.unit.strip().lower() if data.unit else None
    value: str | int | float | datetime
    if element_name in _UNITLESS_NUMBER_FIELDS:
        # A power factor with any unit is not known to be in the scale of one
        value = _finite_float(data.value) if unit is None else data.value
    elif element_name in _COUNT_FIELDS:
        value = _count(data.value, data.unit)
    elif unit in ("v", "a", "var", "varh", "hz"):
        value = _finite_float(data.value)
    elif factor := _FACTOR_TO_BASE_UNIT.get(unit or ""):
        value = _scaled(data.value, factor)
    elif obis_group_cde == "1.0.0":
        value = _parse_p1_datetime(data.value)
    else:
        value = data.value
    return element_name, value


def _scaled(text: str, factor: int) -> int | float:
    """Return the number in text multiplied by factor.

    The multiplication is done in decimal without rounding; the result is an integer
    when it is whole (0001.023 kW is 1023 W), else the nearest float. Raise ValueError
    when text is not a number or the result is too large for a float.
    """
    try:
        # Decimal arithmetic is rounded to the precision of the current context, which
        # the caller may have set (the default is 28 digits). A value has at most as
        # many digits as characters, and multiplying by 1000 adds three, so this
        # precision keeps every digit whatever the length of the value or the context.
        with localcontext(Context(prec=len(text) + 3)):
            value = Decimal(text) * factor
    except ArithmeticError as ex:  # not a number, or beyond the Decimal range
        raise ValueError(f"Not a number: {text!r}") from ex
    as_float = float(value)
    if not math.isfinite(as_float):
        raise ValueError(f"Not a number in range: {text!r}")
    return int(value) if value == value.to_integral_value() else as_float


def _count(text: str, unit: str | None) -> int:
    """Return the count in text: digits only, without sign, spaces or unit.

    Raise ValueError otherwise, also for an empty unit, as in (4*). The content is
    ASCII (checked in parse_p1_readout_content), so isdigit accepts 0-9 only.
    """
    if unit is not None:
        raise ValueError(f"Not a count: {text!r} has the unit {unit!r}")
    if not text.isdigit():
        raise ValueError(f"Not a count: {text!r}")
    return int(text)


def _finite_float(text: str) -> float:
    """Return the number in text as a float.

    Raise ValueError when text is not a number, is nan or infinity, or is too large for
    a float.
    """
    try:
        value = float(text)
    except ValueError as ex:
        raise ValueError(f"Not a number: {text!r}") from ex
    if not math.isfinite(value):
        raise ValueError(f"Not a number in range: {text!r}")
    return value


def decode_p1_readout_content(
    content: bytes,
) -> dict[str, str | int | float | datetime]:
    """Decode P1 readout content into dictionary.

    Raise ValueError when no data line with exactly one value can be read (lines with
    several values, such as the power failure log, are not decoded), or when the
    content is not ASCII.
    """
    decoded = _decode_parsed(parse_p1_readout_content(content))
    if not decoded:
        raise ValueError("Content has no values that can be decoded.")
    return decoded


def decode_p1_readout(
    readout: DataReadout, content: bytes | None = None
) -> dict[str, str | int | float | datetime]:
    """Decode P1 readout into dictionary.

    The identification line gives the manufacturer and, when there is one, the meter
    type, also when no data line gives a value: such a readout still shows that the
    meter is there. content is the data lines when they are not those of the readout:
    the decrypted content of an encrypted readout (see DataReadout.is_protected), which
    without it raises ValueError.
    """
    data_sets = (
        parse_p1_readout(readout)
        if content is None
        else parse_p1_readout_content(content)
    )
    decoded = _decode_parsed(data_sets)

    decoded[obis_map.FIELD_METER_MANUFACTURER_ID] = (
        readout.identification_line.manufacturer_id
    )
    if readout.identification_line.identification is not None:
        decoded[obis_map.FIELD_METER_TYPE_ID] = (
            readout.identification_line.identification
        )

    return decoded
