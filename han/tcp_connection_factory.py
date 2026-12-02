"""TCP/IP connection factory."""

from __future__ import annotations

from asyncio import (
    AbstractEventLoop,
    BaseProtocol,
    Queue,
)
from collections.abc import Sequence
from typing import Any, cast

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
    "create_tcp_message_connection",
    "create_tcp_message_payload_connection",
]


async def create_tcp_message_connection(
    queue: Queue[MeterMessageBase],
    loop: AbstractEventLoop | None = UNSET,
    readers: Sequence[MeterReaderBase[Any]] | None = None,
    *args: Any,
    **kwargs: Any,
) -> MeterTransportProtocol:
    """
    Create TCP connection using SmartMeterMessageProtocol.

    :param queue: Queue for received data readouts
    :param loop: Deprecated and goes in 3.0, which uses the running loop.
    :param readers: message reader(s). None or an empty sequence means all.
    :param args: Passed to the loop.create_connection. Passing them by position is deprecated: pass them as keywords.
    :param kwargs: Passed to the loop.create_connection
    :return: Tuple of transport and protocol
    """
    loop = factory_loop("create_tcp_message_connection", loop, args)
    return cast(
        MeterTransportProtocol,
        await loop.create_connection(
            lambda: cast(
                BaseProtocol,
                SmartMeterMessageProtocol(
                    queue,
                    readers
                    if readers
                    else [
                        HdlcFrameReader(use_octet_stuffing=False),
                        ModeDReader(),
                    ],
                ),
            ),
            *args,
            **kwargs,
        ),
    )


async def create_tcp_message_payload_connection(
    queue: Queue[bytes],
    loop: AbstractEventLoop | None = UNSET,
    readers: Sequence[MeterReaderBase[Any]] | None = None,
    *args: Any,
    **kwargs: Any,
) -> MeterTransportProtocol:
    """
    Create TCP connection using SmartMeterMessagePayloadProtocol.

    :param queue: Queue for received data readout content
    :param loop: Deprecated and goes in 3.0, which uses the running loop.
    :param readers: message reader(s). None or an empty sequence means all.
    :param args: Passed to the loop.create_connection. Passing them by position is deprecated: pass them as keywords.
    :param kwargs: Passed to the loop.create_connection
    :return: Tuple of transport and protocol
    """
    loop = factory_loop("create_tcp_message_payload_connection", loop, args)
    return cast(
        MeterTransportProtocol,
        await loop.create_connection(
            lambda: cast(
                BaseProtocol,
                SmartMeterMessagePayloadProtocol(
                    queue,
                    readers
                    if readers
                    else [
                        HdlcFrameReader(use_octet_stuffing=False),
                        ModeDReader(),
                    ],
                ),
            ),
            *args,
            **kwargs,
        ),
    )
