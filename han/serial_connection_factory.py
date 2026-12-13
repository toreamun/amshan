"""Serial connection factory.

The serial transport is made by serialx when it is installed (the serialx extra),
otherwise by pyserial-asyncio (the serial extra). The package is chosen and imported
when this module is imported, and logged at debug level. The module can be imported
without either of them; the factories then raise ImportError. A serialx that is
installed but cannot be imported stops the import of this module; pyserial-asyncio is
not used in its place.

With serialx the transport settings must be keywords, and baudrate is 9600 unless the
keyword is given. With pyserial-asyncio the settings go to
serial_asyncio.create_serial_connection() and further to serial.Serial as they are.

Errors when the port is opened are OSError. With pyserial-asyncio they are
serial.SerialException, a subclass. serialx.SerialException, for a URL scheme or a
setting that serialx does not support, is not an OSError. serialx raises ValueError for
a value of a setting that it does not know, and TypeError for a keyword that the port
does not take.
"""

from __future__ import annotations

import logging
from asyncio import (
    AbstractEventLoop,
    Queue,
)
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, cast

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

if TYPE_CHECKING:
    from types import ModuleType

__all__ = [
    "create_serial_message_connection",
    "create_serial_message_payload_connection",
]

_LOGGER = logging.getLogger(__name__)

# serialx.create_serial_connection() requires a baudrate. 9600 is what pyserial uses when
# none is given.
_DEFAULT_BAUDRATE = 9600

_CANNOT_IMPORT = (
    "han.serial_connection_factory: {} is installed, but cannot be imported. Repair "
    "or uninstall it; no other serial package is used in its place."
)

# A package that is not installed is skipped. An installed package that fails to
# import, for example because one of its own dependencies is missing, raises.
_serialx: ModuleType | None = None
_serial_asyncio: ModuleType | None = None
try:
    import serialx
except ModuleNotFoundError as ex:
    if ex.name != "serialx":
        ex.add_note(_CANNOT_IMPORT.format("serialx"))
        raise
else:
    _serialx = serialx
if _serialx is None:
    try:
        import serial_asyncio
    except ModuleNotFoundError as ex:
        if ex.name != "serial_asyncio":
            ex.add_note(_CANNOT_IMPORT.format("pyserial-asyncio"))
            raise
    else:
        _serial_asyncio = serial_asyncio

if _serialx:
    _LOGGER.debug("Serial connections are made with serialx")
elif _serial_asyncio:
    _LOGGER.debug("Serial connections are made with pyserial-asyncio")
else:
    _LOGGER.debug("No serial package is installed")


def _serial_package(
    function: str, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> tuple[Any, dict[str, Any]]:
    """Return create_serial_connection() of the serial package, and its keywords.

    function is the name of the factory that was called, for the error messages. args
    and kwargs are the transport settings it was given.

    Raises TypeError when serialx is in use and args is not empty, and ImportError when
    no serial package is installed.
    """
    if _serialx:
        if args:
            # serialx has the settings in another order than pyserial.
            msg = (
                f"{function}() got transport settings by position. With serialx they "
                "must be keywords: pass url=, baudrate= and the others by name."
            )
            raise TypeError(msg)
        return _serialx.create_serial_connection, {
            "baudrate": _DEFAULT_BAUDRATE,
            **kwargs,
        }
    if _serial_asyncio:
        return _serial_asyncio.create_serial_connection, kwargs
    msg = (
        f"{function}() needs serialx or pyserial-asyncio: install amshan[serialx] "
        "(recommended) or amshan[serial], and restart the program. The package is "
        "chosen when han.serial_connection_factory is imported."
    )
    raise ImportError(msg)


async def create_serial_message_connection(
    queue: Queue[MeterMessageBase],
    loop: AbstractEventLoop | None = UNSET,
    readers: Sequence[MeterReaderBase[Any]] | None = None,
    *args: Any,
    **kwargs: Any,
) -> MeterTransportProtocol:
    """
    Create serial connection using SmartMeterMessageProtocol.

    The DeprecationWarning for loop and for args points at the line that awaits the
    factory, when the coroutine is awaited directly. It points into asyncio when the
    coroutine is run in another way, like with asyncio.create_task() or wait_for().

    :param queue: Queue for received data readouts
    :param loop: Deprecated and goes in 3.0, which uses the running loop.
    :param readers: message reader(s). None or an empty sequence means all.
    :param args: Deprecated: pass the transport settings as keywords. With serialx they raise TypeError.
    :param kwargs: Transport settings, like url, baudrate and parity, for create_serial_connection() of the serial package in use. See the module docstring.
    :return: Tuple of transport and protocol
    :raises ImportError: Neither serialx nor pyserial-asyncio is installed.
    :raises TypeError: serialx is in use, and transport settings are given by position or the port does not take a keyword.
    :raises ValueError: serialx is in use and does not know the value of a setting, like the parity.
    :raises OSError: The port cannot be opened.
    :raises serialx.SerialException: serialx does not support the URL scheme or a setting. Not an OSError.
    """
    create_serial_connection, settings = _serial_package(
        "create_serial_message_connection", args, kwargs
    )
    return cast(
        MeterTransportProtocol,
        await create_serial_connection(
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
            **settings,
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

    The DeprecationWarning for loop and for args points at the line that awaits the
    factory, when the coroutine is awaited directly. It points into asyncio when the
    coroutine is run in another way, like with asyncio.create_task() or wait_for().

    :param queue: Queue for received data readout content
    :param loop: Deprecated and goes in 3.0, which uses the running loop.
    :param readers: message reader(s). None or an empty sequence means all.
    :param args: Deprecated: pass the transport settings as keywords. With serialx they raise TypeError.
    :param kwargs: Transport settings, like url, baudrate and parity, for create_serial_connection() of the serial package in use. See the module docstring.
    :return: Tuple of transport and protocol
    :raises ImportError: Neither serialx nor pyserial-asyncio is installed.
    :raises TypeError: serialx is in use, and transport settings are given by position or the port does not take a keyword.
    :raises ValueError: serialx is in use and does not know the value of a setting, like the parity.
    :raises OSError: The port cannot be opened.
    :raises serialx.SerialException: serialx does not support the URL scheme or a setting. Not an OSError.
    """
    create_serial_connection, settings = _serial_package(
        "create_serial_message_payload_connection", args, kwargs
    )
    return cast(
        MeterTransportProtocol,
        await create_serial_connection(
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
            **settings,
        ),
    )
