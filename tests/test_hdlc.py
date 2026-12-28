"""HDLC tests."""

from __future__ import annotations

import logging
import random
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from han import hdlc
from han.common import DlmsMessage
from han.fastframecheck import FastFrameCheckSequence16, crc16_x25
from tests import frames

FLAG_SEQUENCE = "7e"
CONTROL_ESCAPE = "7d"

FRAME_EMPTY_INFO = "a00801020110378d"
FRAME_SHORT_INFO = "a00C0102011027a00201e7de"
FRAME_WITH_ESCAPE_CHARACTER_IN_INFO = "a02a410883130413e6e7000f40000000000101020309060100010700ff060000067d02020f00161b1c05"
FRAME_WITH_FLAG_SEQUENCE_CHARACTER_IN_INFO = (
    "a027010201105a87e6e7000f40000000090c07e4020f06011922ff8000000201060000157eea5e"
)
STUFFED_FRAME_SHORT_INFO = "a00d0102011063ab7d5e7d5d7d23932D"


class TestHdlcFrameReader:
    """Test HdlcFrameReader."""

    def test_frame_with_escape_character(self) -> None:
        """Test fram with escape character."""
        data_feed = bytes.fromhex(
            FLAG_SEQUENCE + FRAME_WITH_ESCAPE_CHARACTER_IN_INFO + FLAG_SEQUENCE
        )

        frame_reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 1
        assert frames[0].is_good_fcs
        assert frames[0].is_expected_length
        assert (
            frames[0].payload
            == bytes.fromhex(FRAME_WITH_ESCAPE_CHARACTER_IN_INFO)[8:-2]
        )

    def test_frame_with_control_character_in_content(self) -> None:
        """Test frame with control character in content."""
        data_feed = bytes.fromhex(
            FLAG_SEQUENCE + FRAME_WITH_FLAG_SEQUENCE_CHARACTER_IN_INFO + FLAG_SEQUENCE
        )

        frame_reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 1
        assert frames[0].is_good_fcs
        assert frames[0].is_expected_length
        assert (
            frames[0].payload
            == bytes.fromhex(FRAME_WITH_FLAG_SEQUENCE_CHARACTER_IN_INFO)[8:-2]
        )

    @pytest.mark.parametrize(
        "data_feed",
        [
            bytes.fromhex("c3" + FLAG_SEQUENCE + FRAME_SHORT_INFO + FLAG_SEQUENCE),
            bytes.fromhex(
                "0600001fc7cec3" + FLAG_SEQUENCE + FRAME_SHORT_INFO + FLAG_SEQUENCE
            ),
        ],
    )
    def test_start_read_in_frame(self, data_feed: bytes) -> None:
        """Test start reading in middle of frame."""
        frame_reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 1
        assert frames[0].is_good_fcs
        assert frames[0].is_expected_length
        assert frames[0].payload == bytes.fromhex(FRAME_SHORT_INFO)[8:-2]

    def test_empty_info_frame(self) -> None:
        """Test read empty frame."""
        data_feed = bytes.fromhex(FLAG_SEQUENCE + FRAME_EMPTY_INFO + FLAG_SEQUENCE)

        frame_reader = hdlc.HdlcFrameReader()
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 1
        assert frames[0].is_good_fcs
        assert frames[0].is_expected_length
        assert frames[0].header.header_check_sequence is not None
        assert frames[0].payload is None

    def test_too_short_frame_is_discarded(self) -> None:
        """Test that too short frame is discarded."""
        data_feed = bytes.fromhex(FLAG_SEQUENCE + "a0080102011037" + FLAG_SEQUENCE)

        frame_reader = hdlc.HdlcFrameReader()
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 0

    def test_abort_sequence(self) -> None:
        """Control escape followed by flag aborts the frame when octet stuffing is used."""
        data_feed = bytes.fromhex(
            FLAG_SEQUENCE + FRAME_SHORT_INFO + CONTROL_ESCAPE + FLAG_SEQUENCE
        )

        frame_reader = hdlc.HdlcFrameReader(
            use_octet_stuffing=True, use_abort_sequence=True
        )
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 0

    def test_single_flag_sequences_between_frames(self) -> None:
        """Test single flag sequnce between frames."""
        data_feed = bytes.fromhex(
            FLAG_SEQUENCE
            + FRAME_SHORT_INFO
            + FLAG_SEQUENCE
            + FRAME_EMPTY_INFO
            + FLAG_SEQUENCE
        )

        frame_reader = hdlc.HdlcFrameReader()
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 2
        assert frames[0].is_good_fcs
        assert frames[0].is_expected_length
        assert frames[0].payload == bytes.fromhex(FRAME_SHORT_INFO)[8:-2]
        assert frames[1].is_good_fcs
        assert frames[1].is_expected_length
        assert frames[1].payload is None

    def test_two_flag_sequences_between_frames(self) -> None:
        """Test double flag seqeuncene between frames."""
        data_feed = bytes.fromhex(
            FLAG_SEQUENCE
            + FRAME_SHORT_INFO
            + FLAG_SEQUENCE
            + FLAG_SEQUENCE
            + FRAME_EMPTY_INFO
            + FLAG_SEQUENCE
        )

        frame_reader = hdlc.HdlcFrameReader()
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 2
        assert frames[0].is_good_fcs
        assert frames[0].is_expected_length
        assert frames[0].payload == bytes.fromhex(FRAME_SHORT_INFO)[8:-2]
        assert frames[1].is_good_fcs
        assert frames[1].is_expected_length
        assert frames[1].payload is None

    def test_many_flag_sequences_between_frames(self) -> None:
        """Test many flag seqeunces between frames."""
        data_feed = bytes.fromhex(
            FLAG_SEQUENCE
            + FRAME_SHORT_INFO
            + FLAG_SEQUENCE
            + FLAG_SEQUENCE
            + FLAG_SEQUENCE
            + FLAG_SEQUENCE
            + FLAG_SEQUENCE
            + FLAG_SEQUENCE
            + FRAME_EMPTY_INFO
            + FLAG_SEQUENCE
        )

        frame_reader = hdlc.HdlcFrameReader()
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 2
        assert frames[0].is_good_fcs
        assert frames[0].is_expected_length
        assert frames[0].payload == bytes.fromhex(FRAME_SHORT_INFO)[8:-2]
        assert frames[1].is_good_fcs
        assert frames[1].is_expected_length
        assert frames[1].payload is None

    def test_stuffed_frame_short_info(self) -> None:
        """Test stuffed frame."""
        data_feed = bytes.fromhex(
            FLAG_SEQUENCE + STUFFED_FRAME_SHORT_INFO + FLAG_SEQUENCE
        )

        frame_reader = hdlc.HdlcFrameReader(use_octet_stuffing=True)
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 1
        assert frames[0].is_good_fcs
        assert frames[0].is_expected_length
        assert frames[0].header.header_check_sequence is not None
        assert frames[0].payload == bytes.fromhex("7e7d03")

    def test_too_long_frame_is_discarded(self) -> None:
        """Test too long frame is discarded."""
        data_feed = bytes.fromhex(FLAG_SEQUENCE + FRAME_SHORT_INFO) + bytearray(
            hdlc.HdlcFrame.MAX_FRAME_LENGTH
        )

        frame_reader = hdlc.HdlcFrameReader()
        frames = frame_reader.read(data_feed)

        assert frames is not None
        assert len(frames) == 0


class TestHdlcFrameHeader:
    """Test HdlcFrameHeader."""

    def test_empty_frame(self) -> None:
        """Test empty frame."""
        frame = hdlc.HdlcFrame()

        assert frame.header is not None

        assert frame.header.frame_format is None
        assert frame.header.frame_format_type is None
        assert frame.header.segmentation is None
        assert frame.header.frame_length is None
        assert frame.header.destination_address is None
        assert frame.header.source_address is None
        assert frame.header.information_position is None
        assert frame.header.control is None
        assert frame.header.header_check_sequence is None

    def test_read_byte(self) -> None:
        """Test read byte."""
        frame = hdlc.HdlcFrame()

        fragment = bytes.fromhex(FRAME_SHORT_INFO)[:1]
        for byte in fragment:
            frame.append(byte)

        assert frame.header is not None

        assert frame.header.frame_format is None
        assert frame.header.frame_format_type is None
        assert frame.header.segmentation is None
        assert frame.header.frame_length is None
        assert frame.header.destination_address is None
        assert frame.header.source_address is None
        assert frame.header.information_position is None
        assert frame.header.control is None
        assert frame.header.header_check_sequence is None

    def test_read_including_frame_format(self) -> None:
        """Test read past frame format."""
        frame = hdlc.HdlcFrame()

        fragment = bytes.fromhex(FRAME_SHORT_INFO)[:2]
        for byte in fragment:
            frame.append(byte)

        assert frame.header is not None

        assert frame.header.frame_format is not None
        assert (
            frame.header.frame_format_type
            == (int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0xF000) >> 12
        )
        assert (
            frame.header.segmentation
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x800
        )
        assert (
            frame.header.frame_length
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x7FF
        )

        assert frame.header.destination_address is None
        assert frame.header.source_address is None
        assert frame.header.information_position is None
        assert frame.header.control is None
        assert frame.header.header_check_sequence is None

    def test_read_including_destination_address(self) -> None:
        """Test read past destination address."""
        frame = hdlc.HdlcFrame()

        fragment = bytes.fromhex(FRAME_SHORT_INFO)[:3]
        for byte in fragment:
            frame.append(byte)

        assert frame.header is not None

        assert frame.header.frame_format is not None
        assert (
            frame.header.frame_format_type
            == (int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0xF000) >> 12
        )
        assert (
            frame.header.segmentation
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x800
        )
        assert (
            frame.header.frame_length
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x7FF
        )

        assert frame.header.destination_address == bytes.fromhex(
            FRAME_SHORT_INFO[2 * 2 : 3 * 2]
        )
        assert frame.header.source_address is None
        assert frame.header.information_position is None
        assert frame.header.control is None
        assert frame.header.header_check_sequence is None

    def test_read_including_halve_source_address(self) -> None:
        """Test read past halve source address."""
        frame = hdlc.HdlcFrame()

        fragment = bytes.fromhex(FRAME_SHORT_INFO)[:4]
        for byte in fragment:
            frame.append(byte)

        assert frame.header is not None

        assert frame.header.frame_format is not None
        assert (
            frame.header.frame_format_type
            == (int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0xF000) >> 12
        )
        assert (
            frame.header.segmentation
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x800
        )
        assert (
            frame.header.frame_length
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x7FF
        )

        assert frame.header.destination_address == bytes.fromhex(
            FRAME_SHORT_INFO[2 * 2 : 3 * 2]
        )
        assert frame.header.source_address is None
        assert frame.header.information_position is None
        assert frame.header.control is None
        assert frame.header.header_check_sequence is None

    def test_read_including_source_address(self) -> None:
        """Test read past source address."""
        frame = hdlc.HdlcFrame()

        fragment = bytes.fromhex(FRAME_SHORT_INFO)[:5]
        for byte in fragment:
            frame.append(byte)

        assert frame.header is not None

        assert frame.header.frame_format is not None
        assert (
            frame.header.frame_format_type
            == (int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0xF000) >> 12
        )
        assert (
            frame.header.segmentation
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x800
        )
        assert (
            frame.header.frame_length
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x7FF
        )

        assert frame.header.destination_address == bytes.fromhex(
            FRAME_SHORT_INFO[2 * 2 : 3 * 2]
        )
        assert frame.header.source_address == bytes.fromhex(
            FRAME_SHORT_INFO[3 * 2 : 5 * 2]
        )
        assert frame.header.information_position == 8
        assert frame.header.control is None
        assert frame.header.header_check_sequence is None

    def test_read_including_control(self) -> None:
        """Test read past control."""
        frame = hdlc.HdlcFrame()

        fragment = bytes.fromhex(FRAME_SHORT_INFO)[:6]
        for byte in fragment:
            frame.append(byte)

        assert frame.header is not None

        assert frame.header.frame_format is not None
        assert (
            frame.header.frame_format_type
            == (int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0xF000) >> 12
        )
        assert (
            frame.header.segmentation
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x800
        )
        assert (
            frame.header.frame_length
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x7FF
        )

        assert frame.header.destination_address == bytes.fromhex(
            FRAME_SHORT_INFO[2 * 2 : 3 * 2]
        )
        assert frame.header.source_address == bytes.fromhex(
            FRAME_SHORT_INFO[3 * 2 : 5 * 2]
        )
        assert frame.header.information_position == 8
        assert frame.header.control == 16
        assert frame.header.header_check_sequence is None

    def test_read_halve_header_check_sequence(self) -> None:
        """Test read past halve header check sequence."""
        frame = hdlc.HdlcFrame()

        fragment = bytes.fromhex(FRAME_SHORT_INFO)[:7]
        for byte in fragment:
            frame.append(byte)

        assert frame.header is not None

        assert frame.header.frame_format is not None
        assert (
            frame.header.frame_format_type
            == (int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0xF000) >> 12
        )
        assert (
            frame.header.segmentation
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x800
        )
        assert (
            frame.header.frame_length
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x7FF
        )

        assert frame.header.destination_address == bytes.fromhex(
            FRAME_SHORT_INFO[2 * 2 : 3 * 2]
        )
        assert frame.header.source_address == bytes.fromhex(
            FRAME_SHORT_INFO[3 * 2 : 5 * 2]
        )
        assert frame.header.information_position == 8
        assert frame.header.control == int(FRAME_SHORT_INFO[5 * 2 : 6 * 2], 16)
        assert frame.header.header_check_sequence is None

    def test_read_header_check_sequence(self) -> None:
        """Test read past check sequence."""
        frame = hdlc.HdlcFrame()

        fragment = bytes.fromhex(FRAME_SHORT_INFO)[:8]
        for byte in fragment:
            frame.append(byte)

        assert frame.header is not None

        assert frame.header.frame_format is not None
        assert (
            frame.header.frame_format_type
            == (int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0xF000) >> 12
        )
        assert (
            frame.header.segmentation
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x800
        )
        assert (
            frame.header.frame_length
            == int(FRAME_SHORT_INFO[0 * 2 : 2 * 2], 16) & 0x7FF
        )

        assert frame.header.destination_address == bytes.fromhex(
            FRAME_SHORT_INFO[2 * 2 : 3 * 2]
        )
        assert frame.header.source_address == bytes.fromhex(
            FRAME_SHORT_INFO[3 * 2 : 5 * 2]
        )
        assert frame.header.information_position == 8
        assert frame.header.control == int(FRAME_SHORT_INFO[5 * 2 : 6 * 2], 16)
        assert frame.header.header_check_sequence == int(
            FRAME_SHORT_INFO[6 * 2 : 8 * 2], 16
        )


class TestHdlcFrame:
    """Test HdlcFrame."""

    def test_empty_frame(self) -> None:
        """Test empty frame."""
        frame = hdlc.HdlcFrame()

        assert frame.header is not None
        assert frame.as_bytes is not None
        assert len(frame.as_bytes) == 0
        assert len(frame) == 0
        assert frame.payload is None
        assert frame.frame_check_sequence is None
        assert frame.is_good_fcs is False
        assert frame.is_expected_length is False

    def test_empty_info_frame(self) -> None:
        """Test empty info frame."""
        frame = hdlc.HdlcFrame()

        frame_data = bytes.fromhex(FRAME_EMPTY_INFO)
        for byte in frame_data:
            frame.append(byte)

        assert frame.header is not None
        assert frame.as_bytes is not None
        assert len(frame.as_bytes) == len(frame_data)
        assert len(frame) == len(frame_data)
        assert frame.payload is None
        assert frame.frame_check_sequence == int(FRAME_EMPTY_INFO[-4:], 16)
        assert frame.is_good_fcs
        assert frame.is_expected_length

    def test_short_info_frame(self) -> None:
        """Test short info frame."""
        frame = hdlc.HdlcFrame()

        frame_data = bytes.fromhex(FRAME_SHORT_INFO)
        for byte in frame_data:
            frame.append(byte)

        assert frame.header is not None
        assert frame.as_bytes is not None
        assert len(frame.as_bytes) == len(frame_data)
        assert len(frame) == len(frame_data)
        assert frame.payload == bytes.fromhex(FRAME_SHORT_INFO)[-4:-2]
        assert frame.frame_check_sequence == int(FRAME_SHORT_INFO[-4:], 16)
        assert frame.is_good_fcs
        assert frame.is_expected_length


def test_long_hdlc_frame_with_format_a1() -> None:
    """Frames longer than 255 bytes have format byte 0xA1 (length bit 8 set)."""
    registers = [
        frames.aidon_register(f"1.0.{c}.7.0.255", frames.double_long_unsigned(c), 0, 27)
        for c in range(1, 16)
    ]
    information = frames.data_notification(frames.aidon_list(*registers))
    frame = frames.hdlc_frame(information)
    assert frame[1] == 0xA1

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame)

    assert len(read) == 1
    assert read[0].is_valid
    assert read[0].payload == information


def _frame_with_flag_octet_in_header(where: str) -> bytes:
    """Build a valid frame with the flag octet 0x7E in the given header field."""
    information = frames.data_notification(frames.aidon_list())
    if where == "length":
        # The frame length counts format (2), addresses and control (4), HCS (2),
        # information and FCS (2).
        information += b"\x00" * (0x7E - 10 - len(information))
    frame = frames.hdlc_frame(information, **HEADER_FIELDS[where])
    position = {"length": 2, "hcs first": 7, "hcs last": 8}.get(where)
    assert position is None or frame[position] == 0x7E
    return frame


# Header fields with 0x7E. The HCS values were found by trying source addresses
# and control octets.
HEADER_FIELDS: dict[str, dict[str, Any]] = {
    "length": {},
    "destination": {"destination": b"\x7e\x41"},
    "source": {"source": b"\x7e\x83"},
    "control": {"control": 0x7E},
    "hcs first": {"source": b"\x08\x03", "control": 16},
    "hcs last": {"source": b"\x08\x01", "control": 140},
}


@pytest.mark.parametrize("where", list(HEADER_FIELDS))
def test_frame_with_flag_octet_in_header(where: str) -> None:
    frame = _frame_with_flag_octet_in_header(where)

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame)

    assert _valid(read) == [frame[1:-1]]


@pytest.mark.parametrize("where", list(HEADER_FIELDS))
def test_frame_with_flag_octet_in_header_does_not_delay_next_frame(
    where: str,
) -> None:
    frame = _frame_with_flag_octet_in_header(where)
    other = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame + other)

    assert _valid(read)[-1:] == [other[1:-1]]
    assert _valid(read).count(other[1:-1]) == 1


def test_frame_after_a_header_with_impossible_length_is_kept() -> None:
    """A header claiming fewer octets than the shortest frame must not swallow flags."""
    frame = _frame_with_flag_octet_in_header("length")

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(b"\x7e\xa0\x03" + frame)

    assert [f.as_bytes for f in read] == [frame[1:-1]]


@pytest.mark.xfail(
    reason="a cut header completed by the next opening flag needs a timeout",
    strict=True,
    raises=AssertionError,
)
def test_cut_header_completed_by_next_opening_flag() -> None:
    """The cut header lacks only its last HCS octet, which is 0x7E.

    The opening flag of the next frame then completes the header with a correct HCS,
    so the reader cannot tell that the frame was cut until its length has passed.
    """
    cut = _frame_with_flag_octet_in_header("hcs last")[:8]
    short = frames.hdlc_frame(b"")

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(cut + short)

    assert _valid(read) == [short[1:-1]]


def test_flags_after_a_cut_header_do_not_cost_the_next_frame() -> None:
    """0x7E as an address octet means "more address", so it cannot go on forever."""
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(
        b"\x7e\xa7\xff" + b"\x7e" * 50 + frame
    )

    assert [f.as_bytes for f in read] == [frame[1:-1]]


def test_frame_ending_with_control_escape_is_not_aborted_without_octet_stuffing() -> (
    None
):
    """Without octet stuffing 0x7D is data, so a valid FCS may end with it."""
    frame = frames.aidon_frame_with_last_octet(0x7D)

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame)

    assert [f.as_bytes for f in read] == [frame[1:-1]]
    assert read[0].is_valid


def test_abort_sequence_without_octet_stuffing_warns_and_has_no_effect() -> None:
    frame = frames.aidon_frame_with_last_octet(0x7D)

    with pytest.warns(UserWarning, match="no effect without use_octet_stuffing"):
        reader = hdlc.HdlcFrameReader(use_octet_stuffing=False, use_abort_sequence=True)

    assert [f.as_bytes for f in reader.read(frame)] == [frame[1:-1]]


@pytest.mark.parametrize(
    ("stuffing", "abort"), [(False, False), (True, True), (True, False)]
)
def test_valid_combinations_give_no_warning(
    recwarn: pytest.WarningsRecorder, stuffing: bool, abort: bool
) -> None:
    hdlc.HdlcFrameReader(use_octet_stuffing=stuffing, use_abort_sequence=abort)

    assert not recwarn.list


def test_aborted_frame_is_returned_invalid_without_abort_sequence() -> None:
    frame = _stuff(frames.aidon_frame_with_last_octet(0x7D))

    read = hdlc.HdlcFrameReader(use_octet_stuffing=True).read(
        frame[:15] + b"\x7d\x7e" + frame[1:]
    )

    assert [f.is_valid for f in read] == [False, True]


def _stuff(frame: bytes, also_escape: bytes = b"") -> bytes:
    """Apply HDLC octet stuffing to a flagged frame."""
    out = bytearray()
    for octet in frame[1:-1]:
        if octet in (0x7E, 0x7D) or octet in also_escape:
            out += bytes([0x7D, octet ^ 0x20])
        else:
            out.append(octet)
    return b"\x7e" + bytes(out) + b"\x7e"


def test_stuffed_frame_with_escaped_last_fcs_octet_is_not_aborted() -> None:
    """0x5D may be sent escaped as 0x7D 0x7D; the closing flag is then no abort."""
    frame = frames.aidon_frame_with_last_octet(0x5D)
    stuffed = _stuff(frame, also_escape=b"\x5d")
    assert stuffed[-3:] == b"\x7d\x7d\x7e"

    read = hdlc.HdlcFrameReader(use_octet_stuffing=True, use_abort_sequence=True).read(
        stuffed
    )

    assert [f.as_bytes for f in read] == [frame[1:-1]]
    assert read[0].is_valid


def test_abort_right_after_opening_flag_does_not_corrupt_next_frame() -> None:
    frame = frames.aidon_frame_with_last_octet(0x7D)

    read = hdlc.HdlcFrameReader(use_octet_stuffing=True, use_abort_sequence=True).read(
        b"\x7e\x7d\x7e" + _stuff(frame)
    )

    assert [f.as_bytes for f in read] == [frame[1:-1]]
    assert read[0].is_valid


def test_aborting_flag_opens_next_frame() -> None:
    frame = _stuff(frames.aidon_frame_with_last_octet(0x7D))

    read = hdlc.HdlcFrameReader(use_octet_stuffing=True, use_abort_sequence=True).read(
        frame[:15] + b"\x7d\x7e" + frame[1:]
    )

    assert len(read) == 1
    assert read[0].is_valid


def test_repeated_aborts_do_not_grow_the_buffer() -> None:
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=True, use_abort_sequence=True)
    fragment = b"\x7e" + bytes.fromhex("a0084102011037") + b"\x7d\x7e"

    for _ in range(1000):
        reader.read(fragment)

    assert len(reader._buffer._buffer) < 2 * len(fragment)


class TestReaderBuffer:
    """Edge cases of the internal byte buffer used by HdlcFrameReader."""

    @staticmethod
    def _filled(data: bytes, popped: int = 0) -> hdlc._ReaderBuffer:
        buffer = hdlc._ReaderBuffer()
        buffer.extend(data)
        for _ in range(popped):
            buffer.pop()
        return buffer

    @staticmethod
    def _rest(buffer: hdlc._ReaderBuffer) -> bytes:
        rest = bytearray()
        while buffer.is_available:
            rest.append(buffer.pop())
        return bytes(rest)

    def test_pop_on_empty_buffer_raises(self) -> None:
        buffer = hdlc._ReaderBuffer()

        assert not buffer.is_available
        with pytest.raises(IndexError):
            buffer.pop()

    @pytest.mark.parametrize(
        ("data", "popped", "expected"),
        [
            (b"\x7e\x01\x02", 0, b"\x7e\x01\x02"),  # flag first
            (b"\x01\x02\x7e\x03", 0, b"\x7e\x03"),  # flag in the middle
            (b"\x01\x02\x7e", 0, b"\x7e"),  # flag last
            (b"\x01\x02\x03", 0, b""),  # no flag
            (b"", 0, b""),  # empty
            (b"\x7e\x01\x7e\x02", 1, b"\x7e\x02"),  # flag before position is consumed
            (b"\x7e\x01\x02", 3, b""),  # everything consumed
        ],
        ids=[
            "first",
            "middle",
            "last",
            "none",
            "empty",
            "consumed-flag",
            "all-consumed",
        ],
    )
    def test_skip_to_flag_or_end(
        self, data: bytes, popped: int, expected: bytes
    ) -> None:
        buffer = self._filled(data, popped)

        buffer.skip_to_flag_or_end()

        assert self._rest(buffer) == expected

    def test_skip_to_flag_or_end_does_not_copy(self) -> None:
        """Hunting starts once per rejected header, so a copy would be quadratic."""
        buffer = self._filled(b"\x01\x02\x7e\x03")
        data = buffer._buffer

        buffer.skip_to_flag_or_end()

        assert buffer._buffer is data
        assert self._rest(buffer) == b"\x7e\x03"

    def test_unread_of_octets_just_read_does_not_copy(self) -> None:
        """Reading again starts once per rejected header, so a copy would be quadratic."""
        buffer = self._filled(b"\x01\x02\x7e\x03", popped=3)
        data = buffer._buffer

        buffer.unread(b"\x02\x7e")

        assert buffer._buffer is data
        assert len(data) == 4
        assert self._rest(buffer) == b"\x02\x7e\x03"

    def test_trim_to_current_position_keeps_unread_and_accepts_more(self) -> None:
        buffer = self._filled(b"\x01\x02\x03", popped=2)

        buffer.trim_buffer_to_current_position()
        buffer.extend(b"\x04")

        assert self._rest(buffer) == b"\x03\x04"

    def test_trim_when_everything_is_read(self) -> None:
        buffer = self._filled(b"\x01\x02", popped=2)

        buffer.trim_buffer_to_current_position()

        assert not buffer.is_available
        buffer.extend(b"\x03")
        assert self._rest(buffer) == b"\x03"


_buffer_operation = st.one_of(
    # a small alphabet makes flags (0x7E) common at every position
    st.tuples(
        st.just("extend"),
        st.lists(st.sampled_from([0x01, 0x7D, 0x7E]), max_size=6).map(bytes),
    ),
    st.tuples(st.just("pop"), st.none()),
    st.tuples(st.just("trim_current"), st.none()),
    st.tuples(st.just("trim_flag"), st.none()),
    st.tuples(st.just("unread_last"), st.none()),
    st.tuples(
        st.just("unread_any"),
        st.lists(st.sampled_from([0x01, 0x7E]), max_size=3).map(bytes),
    ),
)


@given(operations=st.lists(_buffer_operation, max_size=60))
def test_reader_buffer_matches_simple_model(
    operations: list[tuple[str, bytes | None]],
) -> None:
    """The buffer behaves like a plain byte string with a read position."""
    buffer = hdlc._ReaderBuffer()
    unread = b""  # model: the bytes that are not read yet
    popped = b""  # the bytes read since the last unread

    for operation, data in operations:
        if operation == "extend":
            assert data is not None
            buffer.extend(data)
            unread += data
        elif operation == "pop":
            if unread:
                assert buffer.pop() == unread[0]
                popped += unread[:1]
                unread = unread[1:]
        elif operation == "trim_current":
            buffer.trim_buffer_to_current_position()
        elif operation == "unread_last":  # putting back the octets just read
            buffer.unread(popped[-2:])
            unread = popped[-2:] + unread
            popped = b""
        elif operation == "unread_any":
            assert data is not None
            buffer.unread(data)
            unread = data + unread
            popped = b""
        else:
            buffer.skip_to_flag_or_end()
            flag = unread.find(b"\x7e")
            unread = b"" if flag == -1 else unread[flag:]
        assert buffer.is_available == bool(unread)

    assert TestReaderBuffer._rest(buffer) == unread


def test_dangling_escape_before_flag_does_not_corrupt_next_frame() -> None:
    """With stuffing but without abort handling, a lone escape before a flag is dropped."""
    frame = _stuff(frames.aidon_frame_with_last_octet(0x7D))
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=True)

    assert reader.read(b"\x7e\x7d") == []
    assert reader.read(b"\x7e") == []
    read = reader.read(frame[1:])

    assert len(read) == 1
    assert read[0].is_valid


# Recovery after a broken frame: the reader must resynchronise on the flag that ends it.
# Without octet stuffing a truncated frame has no closing flag of its own: the flag that
# "ends" it is the opening flag of the next frame. The reader reads that flag as data
# and finds out later that the frame is broken (see the module docstring of han.hdlc);
# these tests check that the frames after it are not lost.


def _aidon_frame() -> bytes:
    frame = frames.hdlc_frame(
        frames.data_notification(
            frames.aidon_list(
                frames.aidon_register(
                    "1.0.1.7.0.255", frames.double_long_unsigned(42), 0, 27
                )
            )
        )
    )
    assert 0x7E not in frame[1:-1] and 0x7D not in frame[1:-1]
    return frame


def _valid(read: list[hdlc.HdlcFrame]) -> list[bytes]:
    return [f.as_bytes for f in read if f.is_good_fcs and f.is_expected_length]


@pytest.mark.parametrize("cut", [5, 9, 20, 30])
@pytest.mark.parametrize("chunked", [False, True])
def test_frames_after_truncated_frame_are_recovered(cut: int, chunked: bool) -> None:
    frame = _aidon_frame()
    stream = frame[:cut] + frame * 5
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)

    if chunked:
        read = [f for b in stream for f in reader.read(bytes([b]))]
    else:
        read = reader.read(stream)

    assert _valid(read) == [frame[1:-1]] * 5


def test_frames_with_shared_flags_after_truncated_frame_are_recovered() -> None:
    frame = _aidon_frame()
    shared = frame + frame[1:] * 4  # one flag between frames
    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame[:20] + shared)

    assert _valid(read) == [frame[1:-1]] * 5


@pytest.mark.parametrize("use_octet_stuffing", [False, True])
def test_too_short_frame_does_not_cost_the_next_frame(
    use_octet_stuffing: bool,
) -> None:
    frame = _aidon_frame()
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=use_octet_stuffing)

    read = reader.read(b"\x7e\xa0\x2a\x41" + frame)

    assert _valid(read) == [frame[1:-1]]


def test_frames_after_garbage_claiming_max_length_are_recovered() -> None:
    frame = _aidon_frame()
    # A complete header with a correct HCS (format field claiming 2047 octets,
    # addresses, control), so the following frames are swallowed until the maximum
    # length is reached.
    header = b"\xa7\xff\x41\x08\x83\x13"
    garbage = b"\x7e" + header + frames.checksum(header)
    filler = b"\x00" * (hdlc.HdlcFrame.MAX_FRAME_LENGTH + 10)

    reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)

    assert reader.read(garbage + frame * 5) == []  # swallowed for now
    read = reader.read(filler + frame)

    assert _valid(read) == [frame[1:-1]] * 6


def test_frame_without_information_field() -> None:
    """A frame without information field has only an FCS, where the HCS would be."""
    short = frames.hdlc_frame(b"")
    broken = bytearray(short)
    broken[-2] ^= 0xFF
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(
        short + bytes(broken) + frame
    )

    assert _valid(read) == [short[1:-1], frame[1:-1]]


def test_shared_flags_across_chunks() -> None:
    frame = _aidon_frame()
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)

    read = [f for part in (frame[:-1], frame[:-1], frame) for f in reader.read(part)]

    assert _valid(read) == [frame[1:-1]] * 3


def test_large_chunk_of_noise_before_a_frame() -> None:
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(
        b"\x7e\x00" * 100_000 + frame
    )

    # Noise rejected at its first octets is not returned, not even as invalid frames.
    assert [f.as_bytes for f in read] == [frame[1:-1]]


def test_text_between_frames_does_not_delay_them() -> None:
    """Some meters may send an ASCII identification before each frame."""
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(
        (b"/ADN9 6534\r\n" + frame) * 3
    )

    assert _valid(read) == [frame[1:-1]] * 3


def _frame_with_wrong_hcs(*, correct_fcs: bool) -> bytes:
    """A valid frame with its HCS changed, and the FCS made correct again if asked."""
    frame = bytearray(_aidon_frame())
    frame[7] ^= 0xFF
    if correct_fcs:
        frame[-3:-1] = frames.checksum(bytes(frame[1:-3]))
    return bytes(frame)


@pytest.mark.parametrize(
    ("broken", "header_length"),
    [
        (_frame_with_wrong_hcs(correct_fcs=False)[:-1], 8),
        (_frame_with_wrong_hcs(correct_fcs=True)[:-1], 8),
        (b"\x7e\xa0\x50" + b"\x00" * 8, 7),
    ],
    ids=["wrong hcs", "wrong hcs with correct fcs", "address too long"],
)
def test_header_given_up_is_returned_as_invalid_frame(
    broken: bytes, header_length: int
) -> None:
    """Octets that looked like a frame are returned as an invalid frame."""
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(broken + frame)

    assert [f.is_valid for f in read] == [False, True]
    assert read[0].as_bytes == broken[1 : 1 + header_length]  # given up there
    assert read[1].as_bytes == frame[1:-1]


def test_server_address_longer_than_four_octets_is_given_up() -> None:
    """The client address is one octet and the server address at most four."""
    information = frames.data_notification(frames.aidon_list())
    long_address = frames.hdlc_frame(information, source=b"\x02\x02\x02\x02\x03")

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(long_address)

    # Given up at the seventh octet, the first that must have been the control field.
    assert [(f.as_bytes, f.is_valid) for f in read] == [(long_address[1:8], False)]


def test_server_address_of_four_octets_is_read() -> None:
    information = frames.data_notification(frames.aidon_list())
    frame = frames.hdlc_frame(information, source=b"\x02\x02\x02\x03")

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame)

    assert _valid(read) == [frame[1:-1]]


def test_header_given_up_is_returned_when_the_header_is_read() -> None:
    """The invalid frame comes in the read call that completes the header."""
    broken = _frame_with_wrong_hcs(correct_fcs=False)
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)

    read = reader.read(broken[:9])

    assert [(f.as_bytes, f.is_valid) for f in read] == [(broken[1:9], False)]


def test_cut_header_whose_flag_opens_the_next_frame_is_not_returned() -> None:
    """A header given up with a flag read as header data was a frame cut short."""
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame[:5] + frame)

    assert [f.as_bytes for f in read] == [frame[1:-1]]


@pytest.mark.xfail(
    reason="a cut frame with a valid header needs a timeout", strict=True
)
def test_frame_after_a_cut_frame_with_valid_header() -> None:
    """The header claims 2047 octets and is right, so its length is trusted."""
    header = b"\xa7\xff\x03\x03\x10"
    cut = b"\x7e" + header + frames.checksum(header)
    short = frames.hdlc_frame(b"")

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(cut + short)

    assert _valid(read) == [short[1:-1]]


def test_frames_after_header_with_wrong_hcs_are_not_delayed() -> None:
    frame = _aidon_frame()
    # A header claiming 2047 octets, but with a wrong HCS, so its length is not
    # trusted.
    garbage = b"\x7e\xa7\xff\x41\x08\x83\x13\x00\x00"

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(garbage + frame * 5)

    assert _valid(read) == [frame[1:-1]] * 5


def test_valid_frame_inside_invalid_frame_is_recovered() -> None:
    frame = _aidon_frame()
    # A broken frame whose length field makes the flag that closes `frame` look like
    # its own closing flag: 19 octets + the flag of `frame` + `frame` without flags.
    target = 19 + 1 + (len(frame) - 2)
    broken = frames.hdlc_frame(b"\x00" * (target - 10))
    assert len(broken) - 2 == target and 0x7E not in broken[1:20]

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(broken[:20] + frame)

    assert len(read) == 2
    assert not read[0].is_valid  # the broken frame is still reported as invalid
    assert _valid(read) == [frame[1:-1]]


# Edge cases of recovery after a broken frame.


def _aidon_frame_with_value(value: int) -> bytes:
    return frames.hdlc_frame(
        frames.data_notification(
            frames.aidon_list(
                frames.aidon_register(
                    "1.0.1.7.0.255", frames.double_long_unsigned(value), 0, 27
                )
            )
        )
    )


def test_valid_frame_with_flag_octet_in_data_is_not_read_again() -> None:
    """A valid frame is never read again, even when its data holds a flag octet."""
    frame = _aidon_frame_with_value(0x7E65B1F5)
    other = _aidon_frame_with_value(0x414C343C)

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame + other + other)

    assert len(read) == 3
    assert _valid(read) == [frame[1:-1], other[1:-1], other[1:-1]]


def test_frame_missing_only_its_closing_flag_shares_the_next_opening_flag() -> None:
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame[:-1] + frame)

    assert _valid(read) == [frame[1:-1]] * 2


def test_consecutive_truncated_frames_do_not_cost_following_frames() -> None:
    frame = _aidon_frame()
    stream = frame[:20] + frame[:5] + frame[:30] + frame[:9] + frame * 3

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(stream)

    assert _valid(read) == [frame[1:-1]] * 3


@pytest.mark.parametrize("length", [0, 1, 2, 3, 8, 9])
def test_degenerate_length_field_does_not_cost_following_frames(length: int) -> None:
    frame = _aidon_frame()
    garbage = (
        b"\x7e" + (0xA000 | length).to_bytes(2, "big") + b"\x41\x08\x83\x13\x00\x00"
    )

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(garbage + frame * 2)

    assert _valid(read) == [frame[1:-1]] * 2


def test_frame_with_flag_octets_in_data_after_truncated_frame() -> None:
    frame = _aidon_frame_with_value(0x7E7E7E7E)
    assert frame[1:-1].count(0x7E) == 4

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame[:20] + frame * 3)

    assert _valid(read) == [frame[1:-1]] * 3


def test_frame_with_flag_octets_in_data_inside_invalid_frame_of_expected_length() -> (
    None
):
    frame = _aidon_frame_with_value(0x7E7E7E7E)
    target = 19 + 1 + (len(frame) - 2)
    broken = frames.hdlc_frame(b"\x00" * (target - 10))
    assert 0x7E not in broken[1:20]

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(broken[:20] + frame)

    assert _valid(read) == [frame[1:-1]]


def test_corrupted_frame_with_flag_in_data_does_not_cost_following_frames() -> None:
    frame = _aidon_frame_with_value(0x7E7E7E7E)
    corrupted = bytearray(frame)
    corrupted[-3] ^= 0xFF  # wrong FCS, same length

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(
        bytes(corrupted) + frame * 2
    )

    assert len(read) >= 3
    assert not read[0].is_good_fcs
    assert _valid(read) == [frame[1:-1]] * 2


def test_valid_frame_is_not_read_again() -> None:
    # A valid frame with flag octets in its data must be returned once, and the flags
    # inside it must not start extra frames.
    frame = _aidon_frame_with_value(0x7E7E7E7E)

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame * 3)

    assert [f.as_bytes for f in read] == [frame[1:-1]] * 3


def test_truncated_stuffed_frame_does_not_cost_the_next_frame() -> None:
    frame = _aidon_frame()
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=True)

    read = reader.read(frame[:30] + frame)

    assert len(read) == 2
    assert not read[0].is_good_fcs
    assert _valid(read) == [frame[1:-1]]


def test_reader_buffer_stays_bounded_with_garbage() -> None:
    rnd = random.Random(20261127)
    frame = _aidon_frame()
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)
    valid = 0
    for _ in range(100):
        chunk = bytes(rnd.choice(b"\x7e\xa0\xa7\x00\xff\x41") for _ in range(400))
        valid += len(_valid(reader.read(chunk + frame)))
        # Unread octets are kept in the buffer and octets of a frame being read in
        # the frame: neither can grow past what one frame can hold.
        assert len(reader._buffer._buffer) <= hdlc.HdlcFrame.MAX_FRAME_LENGTH + 500
        assert len(reader._raw_frame_data) <= hdlc.HdlcFrame.MAX_FRAME_LENGTH + 1
    assert valid > 0


def test_fcs_matches_the_green_book_test_sequence() -> None:
    """Green Book Ed. 9, 8.5.1: the frame 0x03 0x3F has the FCS octets 0x5B 0xEC."""
    assert frames.checksum(b"\x03\x3f") == b"\x5b\xec"


def test_fcs_matches_the_crc_catalogue() -> None:
    """CRC-16/IBM-SDLC in the CRC catalogue: check 0x906E and residue 0xF0B8."""
    data = b"123456789"
    fcs = FastFrameCheckSequence16.compute_checksum(data, 0, len(data))
    check = FastFrameCheckSequence16()
    for byte in data + fcs.to_bytes(2, "little"):
        check.update(byte)

    assert fcs == 0x906E
    assert check.is_good


def test_crc16_x25_matches_the_crc_catalogue() -> None:
    """The same algorithm under the name of CRC-16/X-25, for P1 readouts."""
    assert crc16_x25(b"123456789") == 0x906E


@pytest.mark.parametrize(("start", "length"), [(0, 10), (2, 2), (-4, 1)])
def test_checksum_of_more_bytes_than_the_data_has_is_an_error(
    start: int, length: int
) -> None:
    with pytest.raises(IndexError):
        FastFrameCheckSequence16.compute_checksum(b"abc", start, length)


# The bytes data[start], data[start + 1] ... as indexing gives them
@pytest.mark.parametrize(
    ("start", "length", "covered"),
    [(1, 2, b"bc"), (0, 3, b"abc"), (-1, 2, b"ca"), (4, 0, b""), (-9, 0, b"")],
)
def test_checksum_covers_the_bytes_from_start(
    start: int, length: int, covered: bytes
) -> None:
    assert FastFrameCheckSequence16.compute_checksum(
        b"abc", start, length
    ) == crc16_x25(covered)


def test_fcs_of_a_part_of_the_data_is_the_crc16_x25_of_that_part() -> None:
    data = b"xx123456789yy"

    assert FastFrameCheckSequence16.compute_checksum(data, 2, 9) == 0x906E


def test_is_valid_of_invalid_frame_does_not_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    broken = bytearray(_aidon_frame())
    broken[-3] ^= 0xFF
    frame = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(bytes(broken))[0]

    with caplog.at_level(logging.DEBUG):
        assert not frame.is_valid

    assert caplog.records == []


def test_header_given_up_with_a_correct_fcs_is_not_valid() -> None:
    """Addresses that never end, with a length of 7 and a correct FCS over it."""
    header = b"\xa0\x07\x00\x00\x00"
    given_up = header + frames.checksum(header)
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(
        b"\x7e" + given_up + frame
    )

    assert [(f.as_bytes, f.is_valid) for f in read] == [
        (given_up, False),
        (frame[1:-1], True),
    ]


def test_frame_with_bad_fcs_is_logged_with_its_octets(
    caplog: pytest.LogCaptureFixture,
) -> None:
    broken = bytearray(_aidon_frame())
    broken[-3] ^= 0xFF

    with caplog.at_level(logging.DEBUG, logger="han.hdlc"):
        hdlc.HdlcFrameReader(use_octet_stuffing=False).read(bytes(broken))

    assert broken[1:-1].hex() in caplog.text


def test_octets_skipped_after_a_header_given_up_are_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.hdlc"):
        hdlc.HdlcFrameReader(use_octet_stuffing=False).read(
            b"\x7e\x41" + b"\xa0" * 40 + b"\x7e"
        )

    assert "Skipped 40 octets" in caplog.text


# Edges of giving up headers.

_STREAMS_FOR_SPLITTING = [
    *(_aidon_frame()[:cut] + _aidon_frame() * 2 for cut in range(2, 11)),
    _frame_with_wrong_hcs(correct_fcs=False)[:-1] + _aidon_frame(),
    b"\x7e\xa0\x50" + b"\x00" * 8 + _aidon_frame(),
    b"\x7e\xa7\xff" + b"\x7e" * 50 + _aidon_frame(),
    b"\x7e\x00\xa0\x07\x7e" + _aidon_frame(),
]


def _read_in_chunks(data: bytes, sizes: list[int]) -> list[tuple[bytes, bool]]:
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)
    read: list[hdlc.HdlcFrame] = []
    position = 0
    for size in sizes:
        read += reader.read(data[position : position + size])
        position += size
    read += reader.read(data[position:])
    return [(f.as_bytes, f.is_valid) for f in read]


@given(
    stream=st.sampled_from(_STREAMS_FOR_SPLITTING),
    sizes=st.lists(st.integers(min_value=1, max_value=8), max_size=60),
)
def test_result_does_not_depend_on_how_the_stream_is_split(
    stream: bytes, sizes: list[int]
) -> None:
    assert _read_in_chunks(stream, sizes) == _read_in_chunks(stream, [])


def test_header_given_up_across_read_calls() -> None:
    broken = _frame_with_wrong_hcs(correct_fcs=False)
    frame = _aidon_frame()
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)

    assert reader.read(broken[:5]) == []
    assert [(f.as_bytes, f.is_valid) for f in reader.read(broken[5:9])] == [
        (broken[1:9], False)
    ]
    assert [(f.as_bytes, f.is_valid) for f in reader.read(broken[9:] + frame)] == [
        (frame[1:-1], True)
    ]


@pytest.mark.parametrize(
    "broken",
    [_frame_with_wrong_hcs(correct_fcs=False), b"\x7e\x41" + _aidon_frame()[2:]],
    ids=["wrong hcs", "not format type 3"],
)
def test_octet_stuffing_does_not_give_up_headers(broken: bytes) -> None:
    """With octet stuffing a flag ends a frame, so the header is not checked early."""
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=True).read(broken + frame)

    assert [(f.as_bytes, f.is_valid) for f in read] == [
        (broken[1:-1], False),
        (frame[1:-1], True),
    ]


@pytest.mark.parametrize("cut", range(2, 11))
def test_cut_frame_gives_only_the_frames_after_it(cut: int) -> None:
    """A cut frame took the next opening flag as header data, so it is not returned."""
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(frame[:cut] + frame * 2)

    assert [f.as_bytes for f in read] == [frame[1:-1]] * 2


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        # length 6 is shorter than the shortest frame: noise, not returned
        (b"\xa0\x06\x41\x03\x13\x00\x00", []),
        # length 7 is the shortest frame: given up at its wrong FCS, returned invalid
        (b"\xa0\x07\x41\x03\x13\x00\x00", [(b"\xa0\x07\x41\x03\x13\x00\x00", False)]),
    ],
    ids=["length 6", "length 7"],
)
def test_length_field_at_the_shortest_frame(
    data: bytes, expected: list[tuple[bytes, bool]]
) -> None:
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(b"\x7e" + data + frame)

    assert [(f.as_bytes, f.is_valid) for f in read] == [*expected, (frame[1:-1], True)]


@pytest.mark.parametrize("source", [b"\x03", b"\x35", b"\xe9"])
def test_shortest_frame_is_read(source: bytes) -> None:
    """Frames of 7 octets without information field, some with 0x7E in the FCS."""
    short = frames.hdlc_frame(b"", source=source)
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(short + frame)

    assert [(f.as_bytes, f.is_valid) for f in read] == [
        (short[1:-1], True),
        (frame[1:-1], True),
    ]


def test_frame_too_short_at_a_flag_is_not_returned() -> None:
    """A flag after the length is reached but before the header ends."""
    frame = _aidon_frame()

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(
        b"\x7e\xa0\x07\x41\x08\x83\x13\xaa" + frame
    )

    assert [f.as_bytes for f in read] == [frame[1:-1]]


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"\x7e\x00", "Not frame format type 3"),
        (b"\x7e\xa0\x03", "Frame length too short"),
        (b"\x7e\xa0\x50" + b"\x00" * 5, "Address too long"),
        (_frame_with_wrong_hcs(correct_fcs=False), "Wrong HCS"),
    ],
)
def test_header_given_up_is_logged_with_the_reason(
    caplog: pytest.LogCaptureFixture, data: bytes, reason: str
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.hdlc"):
        hdlc.HdlcFrameReader(use_octet_stuffing=False).read(data)

    assert f"{reason}. Give up frame" in caplog.text
    assert all(r.levelno == logging.DEBUG for r in caplog.records)


def test_frame_with_segmentation_bit_is_read_as_one_frame() -> None:
    """The reader does not join segmented frames, but reads each as a frame."""
    information = frames.data_notification(frames.aidon_list())
    frame = bytearray(frames.hdlc_frame(information))
    frame[1] |= 0x08  # segmentation bit
    header = bytes(frame[1:7])
    frame[7:9] = frames.checksum(header)
    frame[-3:-1] = frames.checksum(bytes(frame[1:-3]))

    read = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(bytes(frame))

    assert [(f.as_bytes, f.is_valid) for f in read] == [(bytes(frame[1:-1]), True)]
    assert read[0].header.segmentation


@pytest.mark.parametrize("stuffing", [False, True])
def test_frame_without_information_field_and_longest_addresses_is_valid(
    stuffing: bool,
) -> None:
    """Client address of one octet, server address of four, and no HCS."""
    short = frames.hdlc_frame(b"", source=b"\x02\x02\x02\x03")
    data = _stuff(short) if stuffing else short

    read = hdlc.HdlcFrameReader(use_octet_stuffing=stuffing).read(data)

    assert [(f.as_bytes, f.is_valid) for f in read] == [(short[1:-1], True)]


def test_is_good_ffc_is_deprecated() -> None:
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=False)
    (frame,) = reader.read(frames.hdlc_frame(frames.data_notification(b"\x00")))

    with pytest.warns(DeprecationWarning, match="is_good_fcs") as record:
        good = frame.is_good_ffc

    assert good is frame.is_good_fcs
    assert record[0].filename == __file__  # points at the caller


@pytest.mark.parametrize(
    ("args", "octet_stuffing", "abort_sequence"),
    [((False,), False, False), ((True,), True, False), ((True, True), True, True)],
)
def test_flags_by_position_are_deprecated(
    args: tuple[bool, ...], octet_stuffing: bool, abort_sequence: bool
) -> None:
    with pytest.warns(DeprecationWarning, match="keywords") as record:
        reader = hdlc.HdlcFrameReader(*args)

    assert reader._use_octet_stuffing is octet_stuffing
    assert reader._use_abort_sequence is abort_sequence
    assert record[0].filename == __file__  # points at the caller


@pytest.mark.filterwarnings("error::DeprecationWarning")
def test_flags_as_keywords_give_no_deprecation_warning() -> None:
    reader = hdlc.HdlcFrameReader(use_octet_stuffing=True, use_abort_sequence=True)

    assert reader._use_octet_stuffing
    assert reader._use_abort_sequence


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize(
    ("args", "kwargs"),
    [
        ((True, True, True), {}),
        ((True,), {"use_octet_stuffing": False}),
        ((True, False), {"use_abort_sequence": True}),
    ],
)
def test_flags_given_twice_or_too_many_are_refused(
    args: tuple[bool, ...], kwargs: dict[str, bool]
) -> None:
    with pytest.raises(TypeError, match="HdlcFrameReader"):
        hdlc.HdlcFrameReader(*args, **kwargs)


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_abort_sequence_without_octet_stuffing_by_position_warns_at_the_caller() -> (
    None
):
    with pytest.warns(UserWarning, match="no effect") as record:
        hdlc.HdlcFrameReader(False, True)

    assert record[0].filename == __file__


def test_protection_of_a_frame_is_described_from_its_payload() -> None:
    raw = frames.hdlc_frame(frames.LLC + frames.general_glo_ciphering())
    (frame,) = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(raw)

    described = frame.describe_protection()

    assert described is not None
    assert described.manufacturer_id == "SYS"  # the system title is "SYSTITLE"


def test_a_frame_that_is_not_protected_has_no_protection_to_describe() -> None:
    raw = frames.hdlc_frame(frames.data_notification(frames.double_long_unsigned(1)))
    (frame,) = hdlc.HdlcFrameReader(use_octet_stuffing=False).read(raw)
    assert frame.payload

    assert frame.describe_protection() is None


@pytest.mark.parametrize("payload", [None, b""], ids=["None", "empty"])
def test_a_message_without_payload_has_no_protection_to_describe(
    payload: bytes | None,
) -> None:
    class Message(DlmsMessage):
        @property
        def payload(self) -> bytes | None:
            return payload

    assert Message(b"").describe_protection() is None


def test_protection_of_a_dlms_message_is_described_from_it() -> None:
    described = DlmsMessage(frames.general_glo_ciphering()).describe_protection()

    assert described is not None
    assert described.manufacturer_id == "SYS"
