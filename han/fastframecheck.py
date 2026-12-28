"""
Compute or check the 16 bit frame check sequence (FCS) of HDLC frames.

The table driven implementation is derived from RFC 1662, as in Green Book Ed. 9,
8.5.2. The same FCS is used for the header check sequence (HCS). In the CRC
catalogue the algorithm is called CRC-16/IBM-SDLC (also CRC-16/X-25).
crc16_x25 computes it over a whole buffer: compute_checksum uses it, and so does the
check of the end line of a P1 readout (han.dlde).

See docs/references.md for the documents referred to.
"""

from __future__ import annotations

__all__ = [
    "FastFrameCheckSequence16",
    "crc16_x25",
]


def _compute_fcs_16_crc_table() -> list[int]:
    """Generate a FCS-16 table."""
    polynomial = 0x8408  # The FCS-16 generator polynomial: x**0 + x**5 + x**12 + x**16.
    crc_table = [] * 256
    for value in range(256):
        byte = value
        crc = 0
        for _ in range(8):
            if (byte ^ crc) & 1:
                crc = (crc >> 1) ^ polynomial
            else:
                crc >>= 1
            byte >>= 1
        crc_table.append(crc)
    return crc_table


class FastFrameCheckSequence16:
    """16 bit Fast Frame Check Sequence (FCS)."""

    INIT_FCS_16 = 0xFFFF  # Initial FCS value
    # Value after running the FCS over data and its (complemented) FCS when the
    # frame is good (the "residue" in the CRC catalogue).
    GOOD_FCS_16 = 0xF0B8

    fast_frame_check_crc_table = _compute_fcs_16_crc_table()

    def __init__(self) -> None:
        """Initialize FastFrameCheckSequence16."""
        self._crc_value = self.INIT_FCS_16

    @staticmethod
    def _next(crc: int, byte: int) -> int:
        """Calculate a new fcs CRC given the current CRC value and the new data."""
        crc_index = (crc ^ byte) & 0xFF
        return (crc >> 8) ^ FastFrameCheckSequence16.fast_frame_check_crc_table[
            crc_index
        ]

    def update(self, byte: int) -> int:
        """Update the calculated CRC value for the specified input data."""
        self._crc_value = self._next(self._crc_value, byte)
        return self._crc_value

    @property
    def is_good(self) -> bool:
        """
        Return True when data AND checksum has been processed with update(), and the checksum is correct.

        FCS was designed so that a particular pattern results
        when the FCS operation passes over the complemented FCS.  A good
        frame is indicated by this "good FCS" value
        """
        return self._crc_value == self.GOOD_FCS_16

    @property
    def checksum(self) -> int:
        """Return current checksum."""
        return self._crc_value ^ 0xFFFF  # complement

    @staticmethod
    def compute_checksum(data: bytes, start: int, length: int) -> int:
        """Compute the checksum of data[start] to data[start + length - 1], indexed."""
        if start >= 0 and start + length <= len(data):
            return crc16_x25(memoryview(data)[start : start + length])
        # As indexing gives them: from the end for a negative index, else IndexError
        return crc16_x25(bytes(data[i] for i in range(start, start + length)))


def crc16_x25(data: bytes | bytearray | memoryview) -> int:
    """
    Return the CRC-16/X-25 of data.

    It is the FCS of HDLC (RFC 1662, C.2): polynomial 0x1021 (0x8408 reflected),
    input and output reflected, initial value and final XOR 0xFFFF. The CRC is
    returned as a number; HDLC sends it low byte first.
    """
    fcs = FastFrameCheckSequence16.INIT_FCS_16
    table = FastFrameCheckSequence16.fast_frame_check_crc_table
    for byte in data:
        fcs = (fcs >> 8) ^ table[(fcs ^ byte) & 0xFF]
    return fcs ^ 0xFFFF  # complement
