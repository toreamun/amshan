"""Use this module to read HDLC frames.

Frame format
------------
Meters send DLMS/COSEM data in HDLC frame format type 3 (Green Book Ed. 9, 8.4.1)::

    Flag | Format | Dest. addr. | Src. addr. | Control | HCS | Information | FCS | Flag

- The frame format field is two octets: the format type (4 bits, 0b1010 for type
  3), the segmentation bit and an 11 bit length, which counts the octets between
  the flags (8.4.1.3). The reader does not join segmented frames.
- When frames are sent back to back, one flag closes a frame and opens the next
  (8.4.1.2).
- The header check sequence (HCS) covers the header, and the frame check sequence
  (FCS) the frame between the flags except the FCS itself (8.4.1.6, 8.4.1.8). Both
  are the 16 bit FCS in ``han.fastframecheck`` (8.5). A frame without information
  field has only the FCS, where the HCS would be (8.4.1.6).

See docs/references.md for the documents referred to.

Framing, octet stuffing and the abort sequence
----------------------------------------------
HDLC frames start and end with the flag octet 0x7E. With *octet stuffing* (RFC
1662, 4.2, as in PPP) the sender replaces 0x7E and 0x7D in the data with 0x7D
followed by the octet XOR 0x20, so a flag can only appear at frame boundaries.
In that scheme 0x7D directly followed by a flag can never be data, and it is used
as the *abort sequence*: the sender aborts a frame by sending 0x7D 0x7E and the
receiver discards the frame.

The meters this package has been tested with on the Norwegian and Swedish HAN
port (Aidon, Kaifa and Kamstrup) send HDLC frames *without* octet stuffing: 0x7E
and 0x7D occur as ordinary data octets, and the frame boundary is given by the
length in the frame format field. The Green Book selects "non-basic frame format
transparency" from ISO/IEC 13239 (Green Book Ed. 9, 8.1.2), which we read as no
octet stuffing (the term is defined in ISO/IEC 13239, which we have not read).
Other meters or new firmware may still behave differently, so this is
configurable. ``use_octet_stuffing=False`` is the default because it matches the
meters seen so far. Use ``use_octet_stuffing=True`` for a meter that escapes 0x7E
and 0x7D in the data.

The abort sequence is part of octet stuffing. It is used when both
``use_octet_stuffing`` and ``use_abort_sequence`` are true: a frame aborted with
0x7D 0x7E is then discarded. With octet stuffing but without the abort sequence,
the dangling 0x7D is dropped and the frame goes through the normal length and frame
check (an aborted frame normally fails them). Without octet stuffing there is no
abort sequence, because a valid frame may end with 0x7D (for example as the last
octet of the frame check sequence), so ``use_abort_sequence`` has no effect.

Recovering after broken frames
------------------------------
Without octet stuffing a flag inside a frame may be data, or the opening flag of
the next frame after a frame that was cut short. The reader cannot tell at the flag,
so it reads the flag as data while the frame is shorter than its length field says
(see ``HdlcFrameReader._handle_flag_sequence`` for each decision at a flag), and
finds out from what follows:

- **The header cannot be right.** After each octet the header read so far is
  checked: the first octet must have frame format type 3, the frame length must not
  be shorter than the shortest frame, the addresses must end within the longest the
  Green Book allows (see ``_MAX_ADDRESSES_END``), and the HCS must be correct. A
  header that fails is given up at once, so the frames after it are not swallowed
  until its length has passed.
- **The frame passes its length,** or ends at its length with a bad frame check
  sequence.

The reader then reads the octets of the broken frame again from the first flag
inside it (``_rescan``), so frames it had swallowed are returned later instead of
lost (unless the data stops; see the cases that need a timeout below). Without octet stuffing a frame can only be found too short at a flag when it
has reached or passed its length before the end of its header; it is read again in
the same way.

What callers get (``read`` returns frames with correct and incorrect checksum):

- A frame whose header is complete and that ends at its length is returned, valid or
  not, so the same octets can give one invalid and one valid frame. A frame is only
  valid when its header check is right as well as its frame check.
- A header given up after it was read far enough to look like a frame (wrong HCS,
  addresses too long) is returned as an invalid frame, unless it holds a flag read
  as header data (the flag then most likely ended a frame that was too short). It
  is returned by the read call that reads the octet at which it is given up.
- Octets rejected at the first two octets of a header (not frame format type 3,
  length shorter than the shortest frame), frames found too short, frames that
  passed their length or the maximum frame length, and given-up headers holding a
  flag read as header data are not returned. They are logged at debug level with
  the reason; octets after a closing flag that do not start a frame are logged as
  a header given up.
- Octets skipped while hunting for a flag (before the first flag, and after a frame
  or header that was discarded) are logged at debug level with their count. Extra
  flags between frames are skipped without logging.

The reader has no timeout; these cases need one in the caller: a frame cut short
after a header that is right keeps its length, so the next frame comes only when
that length has been reached or passed, and not at all if the data stops. A header
cut just before its last HCS octet, when that octet is 0x7E, is completed with a
correct HCS by the opening flag of the next frame, and is a case of this.

With octet stuffing (``use_octet_stuffing=True``) a flag always delimits a frame and
the header is not checked early. Frames of the wrong length are returned as invalid;
frames too short to hold a header, and with ``use_abort_sequence`` aborted frames,
are discarded.
"""

from __future__ import annotations

import logging
import warnings
from typing import Any, cast

from han import fastframecheck
from han._deprecation import warn_deprecated
from han.common import MeterMessageBase, MeterMessageType, MeterReaderBase

_LOGGER = logging.getLogger(__name__)

# The frame format field is the first two octets after the opening flag.
_FRAME_FORMAT_LENGTH = 2
# Format type of HDLC frame format type 3, the first four bits of the frame format
# field (Green Book Ed. 9, 8.4.1.3).
_FRAME_FORMAT_TYPE_3 = 0b1010
# The control field follows the frame format field and the two addresses. One of them
# is the client address, one octet, and the other the server address, one, two or
# four octets (Green Book Ed. 9, 8.4.2.2), so the addresses end within the first
# this many octets after the opening flag. Only the sum is checked, not each address.
_MAX_ADDRESSES_END = _FRAME_FORMAT_LENGTH + 1 + 4
# The shortest frame: frame format, two one-octet addresses, control and FCS. A frame
# without information field has no HCS (Green Book Ed. 9, 8.4.1.6).
_MIN_FRAME_LENGTH = _FRAME_FORMAT_LENGTH + 1 + 1 + 1 + 2


class HdlcFrameHeader:
    """The start (header) of an HdlcFrame."""

    def __init__(self, frame: HdlcFrame) -> None:
        """
        Initialize header.

        Used by parent frame.
        """
        self._frame: HdlcFrame = frame
        self._control_position: int | None = None
        self._is_header_good: bool | None = None

    def update(self) -> None:
        """Update fields when more frame data has been read. Used by parent HdlcFrame."""
        # The control field position can be known once the frame format and at least one
        # octet of each address are read (2 + 1 + 1 octets); it stays None while an
        # extended address is incomplete.
        if (
            self._control_position is None
            and len(self._frame) > _FRAME_FORMAT_LENGTH + 1
        ):
            self._control_position = self._get_control_field_position()

        if (
            self._control_position is not None
            and self._is_header_good is None
            and len(self._frame) == self._control_position + 3
        ):
            self._is_header_good = self._frame.is_good_fcs

    @property
    def is_header_good(self) -> bool | None:
        """Return True when the HCS is correct, or None until the header has been read."""
        return self._is_header_good

    @property
    def frame_format(self) -> int | None:
        """Return the value of frame format if the value has been read."""
        # Two octets: format type (4 bits), segmentation bit (1 bit) and frame length
        # (11 bits) (Green Book Ed. 9, 8.4.1.3).
        if len(self._frame) >= _FRAME_FORMAT_LENGTH:
            return self._frame.as_bytes[0] << 8 | self._frame.as_bytes[1]
        return None

    @property
    def frame_format_type(self) -> int | None:
        """Return the value of frame format type sub-field when frame format has been read."""
        if self.frame_format is not None:
            return (self.frame_format >> 12) & 0b1111
        return None

    @property
    def segmentation(self) -> bool | None:
        """Return the value of frame format Segmentation flag when frame format has been read."""
        if self.frame_format is not None:
            return ((self.frame_format >> 11) & 0x1) == 0x1
        return None

    @property
    def frame_length(self) -> int | None:
        """
        Return the value of frame format length sub-field when frame format has been read.

        The value of the frame length subfield is the count of octets in the frame
        excluding the opening and closing frame flag sequences (Green Book Ed. 9,
        8.4.1.3).
        """
        if self.frame_format is not None:
            return self.frame_format & 0b11111111111
        return None

    @property
    def destination_address(self) -> bytes | None:
        """
        Return the value of destination address when the field has been read.

        Depending on the direction of the data transfer, both the client and the server addresses can
        be destination or source addresses.

        The client address shall always be expressed on one byte.
        """
        if len(self._frame) >= _FRAME_FORMAT_LENGTH:
            return self._get_address(_FRAME_FORMAT_LENGTH)
        return None

    @property
    def source_address(self) -> bytes | None:
        """
        Return the value of source address when the field has been read.

        Depending on the direction of the data transfer, both the client and the server addresses can
        be destination or source addresses.

        The client address shall always be expressed on one byte.
        """
        destination_adr = self.destination_address
        if destination_adr is not None:
            return self._get_address(_FRAME_FORMAT_LENGTH + len(destination_adr))
        return None

    @property
    def control(self) -> int | None:
        """
        Return the value of control field when the field has been read.

        It indicates the type of commands or responses,
        and contains sequence numbers, where appropriate (frames I, RR and RNR).
        """
        is_available = (
            self._control_position is not None
            and len(self._frame) > self._control_position
        )
        if is_available:
            return self._frame.as_bytes[cast(int, self._control_position)]
        return None

    @property
    def header_check_sequence(self) -> int | None:
        """
        Header check sequence (HCS) field when the field has been read.

        This check sequence is applied to only the header,
        i.e., the bits between the opening flag sequence and the header check sequence
        (Green Book Ed. 9, 8.4.1.6).
        """
        is_available = (
            self._control_position is not None
            and len(self._frame) > self._control_position + 2
        )
        if is_available:
            return (
                self._frame.as_bytes[cast(int, self._control_position) + 1] << 8
                | self._frame.as_bytes[cast(int, self._control_position) + 2]
            )
        return None

    @property
    def information_position(self) -> int | None:
        """
        Information field position when the field position is known and is available.

        Frames that do not have an information field or have an empty information field,
        e.g., as with some supervisory frames, do not contain an HCS and FCS, only an FCS
        (Green Book Ed. 9, 8.4.1.6).
        """
        if self._control_position is not None:
            return self._control_position + 3
        return None

    def _get_address(self, position: int) -> bytes | None:
        """Get variable length address from position."""
        # An address is extended octet by octet: a low-order bit of 0 means another
        # address octet follows, and 1 marks the last octet (Green Book Ed. 9, 8.4.2.1,
        # which refers to ISO/IEC 13239:2002, 4.7.1).

        if len(self._frame) > position:
            adr = bytearray()

            i = position
            frame_data = self._frame.as_bytes
            while True:
                if i >= len(self._frame):
                    return None

                current = frame_data[i]
                adr.append(current)

                if (current & 0x01) == 0x01:
                    return bytes(adr)

                i += 1

        return None

    def _get_control_field_position(self) -> int | None:
        destination_adr = self.destination_address
        if destination_adr is not None:
            source_adr = self.source_address
            if source_adr is not None:
                return _FRAME_FORMAT_LENGTH + len(destination_adr) + len(source_adr)
        return None


class HdlcFrame(MeterMessageBase):
    """
    Use this class to read HDLC frames by calling append for each byte.

    is_good_fcs is true when the frame check sequence over the octets appended so far
    is right. This can be the case both when the header is read and when the whole
    frame is read.
    """

    def __init__(self) -> None:
        """Construct HdlcFrame."""
        self._frame_data = bytearray()
        self._ffc = fastframecheck.FastFrameCheckSequence16()
        self._escape_next = False
        self._header = HdlcFrameHeader(self)

    # Frame length is specified with 11 bit.
    MAX_FRAME_LENGTH: int = 0b11111111111

    def __len__(self) -> int:
        """
        Length of currently parsed bytes.

        Note that expected complete frame length is found in header when header has been read.
        """
        return len(self._frame_data)

    def append(self, byte: int) -> None:
        """Append byte to frame."""
        self._frame_data.append(byte)
        self._ffc.update(byte)
        self._header.update()

    @property
    def message_type(self) -> MeterMessageType:
        """Return MeterMessageType of message."""
        return MeterMessageType.HDLC_DLMS

    @property
    def is_valid(self) -> bool:
        """Return True when the frame has its length and right header and frame checks."""
        # The header must have been read and checked: a frame given up at its header
        # can have a correct FCS by chance. For a frame without information field the
        # check is that of its FCS.
        return (
            self.is_good_fcs
            and self.is_expected_length
            and self._header.is_header_good is True
        )

    @property
    def as_bytes(self) -> bytes:
        """
        Return frame data bytes.

        Data has been unescaped when the reader uses octet stuffing (see HdlcFrameReader).
        """
        return bytes(self._frame_data)

    @property
    def is_good_fcs(self) -> bool:
        """
        Return whether the frame check sequence over the octets so far is good.

        Can be true for both end of header and body.
        """
        return self._ffc.is_good

    @property
    def is_good_ffc(self) -> bool:
        """Return whether the frame check sequence is good. Deprecated: use is_good_fcs."""
        warn_deprecated("HdlcFrame.is_good_ffc", "HdlcFrame.is_good_fcs")
        return self.is_good_fcs

    @property
    def is_expected_length(self) -> bool:
        """Return True when current length is the same as length from header."""
        return self._header.frame_length == len(self)

    @property
    def header(self) -> HdlcFrameHeader:
        """Frame header."""
        return self._header

    @property
    def frame_check_sequence(self) -> int | None:
        """Frame check sequence if complete frame has been read. None or invalid number if not."""
        if (
            self._header.information_position is not None
            and len(self._frame_data) >= self._header.information_position
        ):
            return (
                self._frame_data[len(self._frame_data) - 2] << 8
                | self._frame_data[len(self._frame_data) - 1]
            )
        return None

    @property
    def payload(self) -> bytes | None:
        """Information field (the payload) when the field has been read and is available."""
        info_position = self._header.information_position
        if info_position is not None and len(self._frame_data) > info_position:
            return bytes(self._frame_data[info_position:-2])
        return None


# Default of the HdlcFrameReader flags, to tell a flag not given from one given as
# False. Typed Any so that the flags keep the type bool.
_UNSET: Any = object()


class HdlcFrameReader(MeterReaderBase[HdlcFrame]):
    """Use this class to read HDLC frames from a stream of bytes."""

    # The Control Escape octet is defined as binary 01111101 (hexadecimal 0x7d)
    CONTROL_ESCAPE: int = 0x7D

    # The Flag Sequence indicates the beginning or end of a frame.
    # The octet stream is examined on an octet-by-octet basis for the value 01111110 (hexadecimal 0x7e).
    FLAG_SEQUENCE: int = 0x7E

    def __init__(
        self,
        *args: bool,
        use_octet_stuffing: bool = _UNSET,
        use_abort_sequence: bool = _UNSET,
    ) -> None:
        """
        Construct HdlcFrameReader.

        :param use_octet_stuffing: true to use octet stuffing (0x7D as escape octet).
            The HAN meters seen so far do not use octet stuffing, but this is not
            guaranteed. See the module documentation.
        :param use_abort_sequence: true to silently discard frames aborted with the
            abort sequence (0x7D followed by a flag). Only used together with octet
            stuffing; without octet stuffing it has no effect and a warning is issued.

        Passing them by position is deprecated and goes in 3.0.
        """
        # Positional flags: read them in the old order, and refuse what Python
        # refuses for too many arguments or one given twice.
        flags = {
            "use_octet_stuffing": use_octet_stuffing,
            "use_abort_sequence": use_abort_sequence,
        }
        if args:
            warn_deprecated(
                "Passing the flags of HdlcFrameReader by position",
                "keywords",
            )
            if len(args) > len(flags):
                msg = f"HdlcFrameReader() takes at most {len(flags)} flags by position"
                raise TypeError(msg)
            for name, value in zip(flags, args, strict=False):
                if flags[name] is not _UNSET:
                    msg = (
                        f"HdlcFrameReader() got {name} both by position and as keyword"
                    )
                    raise TypeError(msg)
                flags[name] = value
        use_octet_stuffing, use_abort_sequence = (
            False if value is _UNSET else value for value in flags.values()
        )

        if use_abort_sequence and not use_octet_stuffing:
            warnings.warn(
                "use_abort_sequence has no effect without use_octet_stuffing: "
                "without octet stuffing 0x7D is an ordinary octet",
                UserWarning,
                stacklevel=2,
            )
        self._use_octet_stuffing = use_octet_stuffing
        self._use_abort_sequence = use_abort_sequence
        self._unescape_next = False
        self._buffer = _ReaderBuffer()
        self._raw_frame_data = bytearray()
        self._frame: HdlcFrame | None = None

    @property
    def unescape_next(self) -> bool:
        """Return True if octet stuffing is used and next octet is escaped and must be unescaped."""
        return self._unescape_next

    @property
    def is_in_hunt_mode(self) -> bool:
        """Return True when reader is hunting for start of frame."""
        return self._frame is None

    def read(self, data_chunk: bytes) -> list[HdlcFrame]:
        """
        Call this function to read chunks of bytes.

        :param data_chunk: next bytes to parse.
        :return: frames that are complete, with correct and incorrect checksum, and
            headers given up that looked like a frame (see the module docstring).
        """
        frames_received: list[HdlcFrame] = []

        self._buffer.extend(data_chunk)

        if self._frame is None:  # in hunt mode
            self._skip_to_flag()

        while self._buffer.is_available:
            frame_complete = self._read_next()
            if not frame_complete:
                given_up = self._give_up_broken_header()
                if given_up is not None:
                    frames_received.append(given_up)
            else:
                frame = cast(HdlcFrame, self._frame)
                if _LOGGER.isEnabledFor(logging.DEBUG):
                    _LOGGER.debug(
                        "Frame of %s length %d received with %s checksum%s",
                        "expected" if frame.is_expected_length else "unexpected",
                        len(frame),
                        "good" if frame.is_good_fcs else "bad",
                        # the octets after unescaping, when the checksum is bad
                        "." if frame.is_good_fcs else f": {frame.as_bytes.hex()}",
                    )
                frames_received.append(frame)
                if (
                    not self._use_octet_stuffing
                    and not frame.is_good_fcs
                    and self.FLAG_SEQUENCE in self._raw_frame_data
                ):
                    # A broken frame that reached its length exactly at a flag may hold
                    # a complete frame after a truncated one. The broken frame is still
                    # returned (as invalid), and its octets are read again from the first
                    # flag inside it, followed by the flag that closed it.
                    self._rescan(closing_flag=True)
                else:
                    self._start_frame()
                self._buffer.trim_buffer_to_current_position()

        # Consumed octets are kept in the current frame, so the buffer can be released.
        self._buffer.trim_buffer_to_current_position()
        return frames_received

    def _read_next(self) -> bool:
        frame_complete = False

        current = self._buffer.pop()
        is_flag = current == self.FLAG_SEQUENCE
        if is_flag:
            frame_complete = self._handle_flag_sequence()
        elif self._frame is not None:  # not in hunt mode
            self._append_to_frame(current)
            if len(self._frame) > HdlcFrame.MAX_FRAME_LENGTH:
                self._log_frame("Max frame length reached. " + self._rescan_action())
                # Flags inside the frame (only without octet stuffing) may have opened
                # frames that were swallowed, so read it again from the first of them.
                self._rescan()

        return frame_complete

    def _handle_flag_sequence(self) -> bool:
        """Decide what a flag means. Return True when it ends a complete frame.

        The cases are tried in this order, and each assumes the ones before failed:

        1. Hunting (no frame started): the flag opens a frame.
        2. Octet stuffing with abort sequence, after a Control Escape: the frame is
           aborted.
        3. Nothing read yet: the flag is one of several between frames and is skipped.
        4. No octet stuffing, header not complete and the frame shorter than its length
           (or the flag is the second octet of the frame format field): the flag is
           header data.
        5. Header not complete: the frame is too short. With octet stuffing the flag
           opens a new frame; without, the frame is read again from the first flag
           inside it.
        6. Octet stuffing: the flag ends the frame.
        7. The frame is at its length: the flag ends the frame.
        8. The frame has passed its length: it is broken and read again.
        9. Otherwise (shorter than its length): the flag is data.
        """
        frame_complete = False

        if self._frame is None:
            _LOGGER.debug("Found flag sequence in frame hunt mode")
            self._start_frame()

        elif self._use_abort_sequence and self._unescape_next:
            # Abort sequence: a Control Escape directly followed by a flag. A pending
            # escape only exists with octet stuffing (see _append_to_frame); without it
            # 0x7D is an ordinary octet, e.g. the last FCS octet, so there is no abort.
            # The aborted frame is silently discarded, and the flag may open the next
            # frame.
            self._log_frame("Abort sequence. Discard frame")
            self._start_frame()

        elif len(self._frame) == 0:
            # Found new flag sequence. Two is normal ( end + start), one is allowed, and many possible if time fill.
            # A dangling escape before the flag belongs to no frame and is dropped.
            self._unescape_next = False

        elif not self._use_octet_stuffing and self._flag_may_be_header_data():
            # Without octet stuffing 0x7E may be an octet of the header (frame length,
            # address, control or HCS). The length field says the frame goes on, or is
            # not complete yet (the flag is its second octet).
            self._append_to_frame(self.FLAG_SEQUENCE)

        elif self._frame.header.header_check_sequence is None:
            # A frame that ends before its header is complete is discarded (logged at
            # debug level), not returned.
            # The flag may be the opening flag of the next frame (a truncated frame has no
            # closing flag of its own), so it starts a new frame. Without octet stuffing
            # the frame may have read flags as header data, so it is read again from the
            # first of them, followed by this flag.
            self._log_frame(
                f"Found flag sequence. Too short frame ({len(self._frame)} bytes). "
                + self._rescan_action()
            )
            if self._use_octet_stuffing:
                self._start_frame()
            else:
                self._rescan(closing_flag=True)

        elif self._use_octet_stuffing:
            # With octet stuffing a flag is never data, so it ends the frame.
            frame_complete = True

        elif self._frame.is_expected_length:
            frame_complete = True

        elif len(self._frame) > cast(int, self._frame.header.frame_length):
            # Without octet stuffing a frame ends where its length field says. A frame
            # that has passed its length is broken (typically truncated, so the flag of
            # the next frame was read as data). It is checked here, at a flag, because
            # only a flag can start a frame that was swallowed. Read it again from the
            # first flag inside it, followed by this flag.
            self._log_frame(
                "Frame longer than its length field. " + self._rescan_action()
            )
            self._rescan(closing_flag=True)

        else:
            self._append_to_frame(self.FLAG_SEQUENCE)

        return frame_complete

    def _give_up_broken_header(self) -> HdlcFrame | None:
        """Give up the frame when the header read so far cannot be the start of a frame.

        Called after each octet that did not complete a frame. Without octet stuffing
        the length field is all that ends a frame, so a header that cannot be right is
        given up at once, instead of trusting its length and swallowing the frames
        after it until the length has passed. Its octets are read again from the first
        flag inside it.

        :return: the frame given up, when its header was read far enough to look like a
            frame (wrong HCS, addresses too long) and it holds no flag read as header
            data, else None. A flag in the header most likely ended a frame that was too
            short, and too short frames are not returned. Octets rejected at the first
            two octets are noise. All are logged at debug level. Always None with octet
            stuffing, where headers are not checked early.
        """
        frame = self._frame
        if self._use_octet_stuffing or frame is None:
            return None
        header = frame.header
        looks_like_frame = False
        if header.is_header_good is not None:
            reason = None if header.is_header_good else "Wrong HCS"
            looks_like_frame = True
        elif len(frame) == 1:
            is_type_3 = frame.as_bytes[0] >> 4 == _FRAME_FORMAT_TYPE_3
            reason = None if is_type_3 else "Not frame format type 3"
        elif len(frame) == _FRAME_FORMAT_LENGTH:
            is_long_enough = cast(int, header.frame_length) >= _MIN_FRAME_LENGTH
            reason = None if is_long_enough else "Frame length too short"
        elif header.information_position is None and len(frame) >= _MAX_ADDRESSES_END:
            reason = "Address too long"
            looks_like_frame = True
        else:
            reason = None
        if reason is None:
            return None
        self._log_frame(f"{reason}. Give up frame")
        returned = looks_like_frame and self.FLAG_SEQUENCE not in self._raw_frame_data
        self._rescan()
        return frame if returned else None

    def _flag_may_be_header_data(self) -> bool:
        """Return True when a flag before the end of the header may be header data."""
        # With one octet read the flag is the second octet of the frame format; the
        # first has passed the format type check in _give_up_broken_header, so the
        # frame is plausible.
        frame = cast(HdlcFrame, self._frame)
        return frame.header.header_check_sequence is None and (
            len(frame) < _FRAME_FORMAT_LENGTH
            or len(frame) < cast(int, frame.header.frame_length)
        )

    def _append_to_frame(self, current: int) -> None:
        assert self._frame is not None  # noqa: S101 - narrows the type for mypy
        self._raw_frame_data.append(current)
        if self._use_octet_stuffing:
            if self._unescape_next:
                self._unescape_next = False
                unescaped = current ^ 0x20
                self._frame.append(unescaped)
            elif current == HdlcFrameReader.CONTROL_ESCAPE:
                self._unescape_next = True
            else:
                self._frame.append(current)
        else:
            self._frame.append(current)

    def _start_frame(self) -> None:
        self._frame = HdlcFrame()
        self._raw_frame_data.clear()
        self._unescape_next = False

    def _log_frame(self, text: str) -> None:
        """Log what happens to the current frame, with its octets, at debug level."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("%s: %s", text, self._raw_frame_data.hex())

    def _rescan_action(self) -> str:
        """Describe for the log what reading again does with the current frame."""
        if not self._use_octet_stuffing and self.FLAG_SEQUENCE in self._raw_frame_data:
            return "Read again from the first flag inside"
        return "Discard frame"

    def _goto_hunt_mode(self) -> None:
        self._frame = None
        self._unescape_next = False
        self._skip_to_flag()

    def _skip_to_flag(self) -> None:
        skipped = self._buffer.skip_to_flag_or_end()
        if skipped:
            _LOGGER.debug("Skipped %d octets while hunting for a flag", skipped)

    def _rescan(self, *, closing_flag: bool = False) -> None:
        """Discard the current frame and read its octets again from the first flag inside it.

        Without octet stuffing a flag inside a frame is read as data, but it may be the
        opening flag of a frame that follows a truncated one. The opening flag of the
        discarded frame is never read again, so every rescan consumes at least one octet
        and reading always makes progress.

        :param closing_flag: put back the flag that closed the discarded frame as well.
        """
        flag_pos = self._raw_frame_data.find(self.FLAG_SEQUENCE)
        if flag_pos >= 0:
            again = self._raw_frame_data[flag_pos:]
            if closing_flag:
                again.append(self.FLAG_SEQUENCE)
            self._buffer.unread(bytes(again))
        elif closing_flag:
            self._buffer.unread(bytes([self.FLAG_SEQUENCE]))
        self._goto_hunt_mode()


class _ReaderBuffer:
    """Buffer class used by HdlcFrameReader."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._buffer_pos = 0

    @property
    def is_available(self) -> bool:
        """Byte(s) are available."""
        return len(self._buffer) > self._buffer_pos

    def pop(self) -> int:
        """Pop one byte from buffer."""
        byte = self._buffer[self._buffer_pos]
        self._buffer_pos += 1
        return byte

    def extend(self, data_chunk: bytes) -> None:
        """Add bytes to buffer."""
        self._buffer.extend(data_chunk)

    def unread(self, data: bytes) -> None:
        """Put bytes back so that they are read next, before the bytes not read yet."""
        start = self._buffer_pos - len(data)
        if start >= 0 and self._buffer[start : self._buffer_pos] == data:
            # The usual case: the octets just read. Moving back avoids inserting in
            # the middle of the buffer, which shifts the rest and would make reading a
            # large chunk of noise quadratic.
            self._buffer_pos = start
        else:
            self._buffer[self._buffer_pos : self._buffer_pos] = data

    def trim_buffer_to_current_position(self) -> None:
        """Trim buffer to current position."""
        self._buffer = self._buffer[self._buffer_pos :]
        self._buffer_pos = 0

    def skip_to_flag_or_end(self) -> int:
        """Skip to the next flag sequence, or to the end of the buffer.

        :return: the number of octets skipped.
        """
        # Only the position moves. Copying the rest of the buffer here would make
        # reading a large chunk of noise quadratic, as hunting starts once per
        # rejected header. Read octets are trimmed after each frame and when the chunk
        # has been read.
        flag_pos = self._buffer.find(HdlcFrameReader.FLAG_SEQUENCE, self._buffer_pos)
        new_pos = flag_pos if flag_pos >= 0 else len(self._buffer)
        skipped = new_pos - self._buffer_pos
        self._buffer_pos = new_pos
        return skipped
