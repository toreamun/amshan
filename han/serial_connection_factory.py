"""Serial connection factory."""

from __future__ import annotations

from asyncio import (
    AbstractEventLoop,
    Queue,
)
from collections.abc import Sequence
from typing import Any, cast

import serial_asyncio

from han._deprecation import UNSET, factory_loop
from han.common import (
    MeterMessageBase,
    MeterReaderBase,
)
from han.dlde import ModeDReader
from han.hdlc import HdlcFrameReader
from han.meter_connection import (
    MeterTransportProtocol,
    SmartMeterMessagePayloadProtocol,
    SmartMeterMessageProtocol,
)

__all__ = [
    "create_serial_message_connection",
    "create_serial_message_payload_connection",
]


async def create_serial_message_connection(
    queue: Queue[MeterMessageBase],
    loop: AbstractEventLoop | None = UNSET,
    readers: Sequence[MeterReaderBase[Any]] | None = None,
    *args: Any,
    **kwargs: Any,
) -> MeterTransportProtocol:
    """
    Create serial connection using SmartMeterMessageProtocol.

    :param queue: Queue for received data readouts
    :param loop: Deprecated and goes in 3.0, which uses the running loop.
    :param readers: message reader(s). None or an empty sequence means all.
    :param args: Passed to serial_asyncio.create_serial_connection and further to serial.Serial init function. Passing them by position is deprecated: pass them as keywords.
    :param kwargs: Passed to serial_asyncio.create_serial_connection and further the serial.Serial init function
    :return: Tuple of transport and protocol
    """
    return cast(
        MeterTransportProtocol,
        await serial_asyncio.create_serial_connection(
            factory_loop("create_serial_message_connection", loop, args),
            lambda: SmartMeterMessageProtocol(
                queue,
                readers
                if readers
                else [
                    HdlcFrameReader(use_octet_stuffing=False),
                    ModeDReader(),
                ],
            ),
            *args,
            **kwargs,
        ),
    )


async def create_serial_message_payload_connection(
    queue: Queue[bytes],
    loop: AbstractEventLoop | None = UNSET,
    readers: Sequence[MeterReaderBase[Any]] | None = None,
    *args: Any,
    **kwargs: Any,
) -> MeterTransportProtocol:
    """Create serial connection using SmartMeterMessagePayloadProtocol.

    :param queue: Queue for received data readout content
    :param loop: Deprecated and goes in 3.0, which uses the running loop.
    :param readers: message reader(s). None or an empty sequence means all.
    :param args: Passed to serial_asyncio.create_serial_connection and further to serial.Serial init function. Passing them by position is deprecated: pass them as keywords.
    :param kwargs: Passed to serial_asyncio.create_serial_connection and further the serial.Serial init function
    :return: Tuple of transport and protocol
    """
    return cast(
        MeterTransportProtocol,
        await serial_asyncio.create_serial_connection(
            factory_loop("create_serial_message_payload_connection", loop, args),
            lambda: SmartMeterMessagePayloadProtocol(
                queue,
                readers
                if readers
                else [
                    HdlcFrameReader(use_octet_stuffing=False),
                    ModeDReader(),
                ],
            ),
            *args,
            **kwargs,
        ),
    )
