[![GitHub Release](https://img.shields.io/github/release/toreamun/amshan?style=for-the-badge)](https://github.com/toreamun/amshan/releases)
[![License](https://img.shields.io/github/license/toreamun/amshan?style=for-the-badge)](LICENSE)

![Project Maintenance](https://img.shields.io/badge/maintainer-Tore%20Amundsen%20%40toreamun-blue.svg?style=for-the-badge)
[![buy me a coffee](https://img.shields.io/badge/If%20you%20like%20it-Buy%20me%20a%20coffee-orange.svg?style=for-the-badge)](https://www.buymeacoffee.com/toreamun)

# AMSHAN

Package to help decode smart power meter data stream of IEC 62056-21 Mode D P1 or DLMS/Cosem HDLC frames used by MBUS (Meter Bus). The package can both help reading frames of meter data and/or decoding them.

The package has special support for DLMS formats used by Aidon, Kaifa and Kamstrup smart meters (HAN) in Norway (See https://www.nek.no/info-ams-han-utviklere/) and Sweden, and for the list DLMS push 1 of Kamstrup meters in Denmark, with power factor and energy per phase. The Swedish P1 format is also supported.

## Reading asynchronous from a stream of data

SmartMeterMessagePayloadProtocol can be used to read smart meter P1 data readout (ascii) or MBUS HDLC (binary) frames asynchronous. The content of each message (no headers and control characters) is passed as bytes to a Queue. Headers are checked and checksum validated, and only content from non empty frames with expected length (only DLMS) and checksum is passed to the queue.

SmartMeterMessageProtocol can be used to read smart meter P1 data readout (ascii) or MBUS HDLC frames asynchronous. The complete message is sent to a Queue as an instance of a subclass of MeterMessageBase. Frames are not validated. This class is a more low level alternative to SmartMeterMessagePayloadProtocol. This type has to be used to get the meter type from P1 readouts as this is part of the message "header".

Both SmartMeterMessagePayloadProtocol and SmartMeterMessageProtocol is a [Python asyncio protocol](https://docs.python.org/3/library/asyncio-protocol.html#protocols). Protocols support different types of transports like network and serial.

It is recommended to use provided ConnectionManager and connection factories to read the data stream.

### Create protocol using transport

Pass a factory for the selected protocol (SmartMeterMessagePayloadProtocol or SmartMeterMessageProtocol) to a utility function of your selected transport (e.g., EventLoop.create_connection() for TCP/IP or serialx.create_serial_connection() for serial). The readers are instances: `ModeDReader()` for P1 and `HdlcFrameReader()` for HDLC.

Serial example, with [serialx](https://pypi.org/project/serialx/):

```python
loop = asyncio.get_running_loop()
transport, protocol = await serialx.create_serial_connection(
    loop,
    lambda: SmartMeterMessagePayloadProtocol(queue, [ModeDReader()]),
    url="/dev/tty01",
    baudrate=115200,
)
```

TCP/IP example:

```python
loop = asyncio.get_running_loop()
transport, protocol = await loop.create_connection(
    lambda: SmartMeterMessagePayloadProtocol(queue, [HdlcFrameReader(), ModeDReader()]),
    host="192.168.1.1",
    port=1234,
)
```

### Create protocol using provided factories

Multiple factories are provided to create a protocol as an alternative to using selected transports create function as above. Use [serial_connection_factory](han/serial_connection_factory.py) for serial and [tcp_connection_factory](han/tcp_connection_factory.py) for TCP/IP. Pass everything after the queue as keywords; `readers` defaults to readers for both HDLC and P1, and the running loop is used.

| Factory module            | SmartMeterMessageProtocol                  | SmartMeterMessagePayloadProtocol           |
| ------------------------- | ------------------------------------------ | ------------------------------------------ |
| serial_connection_factory | create_serial_message_connection()         | create_serial_message_payload_connection() |
| tcp_connection_factory    | create_tcp_message_connection()            | create_tcp_message_payload_connection()    |

Example of creating a SmartMeterMessagePayloadProtocol serial connection on device /dev/ttyUSB0:

```python
queue = Queue()
transport, protocol = await create_serial_message_payload_connection(
    queue, url="/dev/ttyUSB0", baudrate=2400, parity="N"
)
```

Example of creating a SmartMeterMessageProtocol protocol TCP/IP connection to host 192.168.1.1 on port 1234:

```python
queue = Queue()
transport, protocol = await create_tcp_message_connection(queue, host="192.168.1.1", port=1234)
```

See [reader_async.py](reader_async.py) for a complete example.

### Serial package: serialx or pyserial-asyncio

The serial factories need a package for the serial port. The serial package is an optional extra, so amshan can be installed without one:

- `pip install amshan[serialx]` installs [serialx](https://pypi.org/project/serialx/). This is recommended. serialx 1.15.1 or newer is required (below 2).
- `pip install amshan[serial]` installs [pyserial-asyncio](https://pypi.org/project/pyserial-asyncio/), as before 2.4. Nothing changes for code that uses it, unless serialx is installed too (see below).

The package is chosen when `han.serial_connection_factory` is imported: serialx when it is installed, even if pyserial-asyncio is installed as well, otherwise pyserial-asyncio. The choice is logged once, at debug level, by the logger `han.serial_connection_factory`. With neither installed the module can still be imported, and the serial factories raise `ImportError`. A serialx that is installed but cannot be imported, for example because one of its own dependencies is missing, stops the import of `han.serial_connection_factory` with that error: pyserial-asyncio is not used in its place. A package installed while the program runs is used after a restart.

With serialx, this differs from pyserial-asyncio:

- The transport settings (`url`, `baudrate`, `parity` and the others) must be keywords. By position after `readers` they raise `TypeError`. (With pyserial-asyncio that form still works, but is deprecated.)
- The settings are those of `serialx.create_serial_connection()`, which requires a baudrate. amshan adds `baudrate=9600`, the default of pyserial, when the keyword is not given. `baudrate=None` is not replaced by 9600. serialx raises `ValueError` for a value that it does not know, like a parity of `"X"` or 3 stop bits, and `TypeError` for a keyword that the port does not take.
- serialx locks a local serial port that it opens, like `/dev/ttyUSB0`, unless `exclusive=False` is given, so the same port cannot be opened twice. On Linux, a port that is already locked raises `OSError` with `errno.EBUSY`. A network address, like `socket://`, is not locked. pyserial locks the port only with `exclusive=True`.
- Errors when the port is opened are not `serial.SerialException`: catch `OSError`, not `serial.SerialException`. A device that does not exist raises `FileNotFoundError`, one without access `PermissionError`, and a `socket://` address that refuses the connection `ConnectionRefusedError`.
- `serialx.SerialException` is not an `OSError`. serialx raises it, or a subclass of it, for what it does not support: a URL scheme that it does not know, like `hwgrep://` of pyserial, and a setting that it cannot use (`serialx.UnsupportedSetting`).

### Create resilient connection with ConnectionManager

ConnectionManager maintains the connection and reconnects if it is lost. A back-off retry strategy is used when reconnecting, and a simple circuit breaker is used for lost connection. The connection factory must be an `async def` function.

`close()` stops the manager for good. It is synchronous, so a signal handler can call it; `connect_loop()` then returns. With serialx, a lock on a local serial port is held until its transport has closed the port, which happens after `close()` returns: await `wait_closed()` before opening the port again.

A program that opens the first connection itself, for example to tell the user at once that the port cannot be opened, can give it as `ConnectionManager(connect, connection=...)`. The manager takes it over: `connect_loop()` uses it first and calls the factory when it is lost, and `close()` closes it also when the loop has not run.

```python
queue = Queue()

async def connect() -> MeterTransportProtocol:
    return await create_serial_message_connection(
        queue, url="/dev/ttyUSB0", baudrate=2400, parity="N"
    )

connection_manager = ConnectionManager(connect)
asyncio.get_running_loop().add_signal_handler(signal.SIGINT, connection_manager.close)
await connection_manager.connect_loop()
await connection_manager.wait_closed()
```

See [reader_async.py](reader_async.py) for a complete example.

## Parse P1 readouts directly from raw bytes

dlde.ModeDReader can be used to read readout by readout from bytes. Call read() to read readouts as more bytes become available. The function takes bytes as an argument and returns a list of DataReadout (the list can be empty). The function can receive incomplete readout in the buffer input and add incomplete data to an internal buffer. The buffer is shrunk when complete readouts are found and returned. You should check if returned readouts are valid with readout.is_valid before using them.

## Parse frames directly from raw bytes

hdlc.HdlcFrameReader can be used to read frame by frame from bytes. Call read() to read frames as more bytes become available. The function takes bytes as an argument and returns a list of HdlcFrame (the list can be empty). The function can receive incomplete frames in the buffer input and add incomplete data to an internal buffer. The buffer is shrunk when complete frames are found and returned. You should check if returned frames are valid with frame.is_valid before using them.

### HDLC framing, octet stuffing and the abort sequence

HDLC frames start and end with the flag octet `0x7E`. Many HDLC links use *octet stuffing*: the sender replaces `0x7E` and `0x7D` in the data with `0x7D` followed by the octet XOR `0x20`, so a flag can only appear at frame boundaries. In that scheme `0x7D` directly before a flag can never be data, and it is used as the *abort sequence* (the sender aborts a frame with `0x7D 0x7E`).

The meters this package has been tested with on the Norwegian and Swedish HAN port (Aidon, Kaifa and Kamstrup) send frames **without** octet stuffing: `0x7E` and `0x7D` occur as ordinary data octets, and the end of a frame is given by the length in the frame format field. No requirement has been found that rules out octet stuffing, and other meters or new firmware may behave differently. `HdlcFrameReader(use_octet_stuffing=False)` is the default because it matches the meters seen so far; use `use_octet_stuffing=True` for a meter that escapes `0x7E` and `0x7D` in the data. Pass both settings as keywords.

The abort sequence is part of octet stuffing. With `use_octet_stuffing=True, use_abort_sequence=True` a frame aborted with `0x7D 0x7E` is silently discarded; with `use_abort_sequence=False` the dangling `0x7D` is dropped and the frame goes through the normal length and frame check (an aborted frame normally fails them). Without octet stuffing there is no abort sequence, because a valid frame may end with `0x7D` (for example as the last octet of the frame check sequence), so `use_abort_sequence` has no effect and a warning is issued.

Without octet stuffing a truncated frame reads the opening flag of the next frame as data. When the reader finds that a frame is broken (it has passed the length in its frame format field, or ends at that length with a bad frame check sequence), it reads the octets of the broken frame again from the first flag inside it. Frames that the broken frame had swallowed are therefore returned, a little later, instead of being lost.

# Decode norwegian, swedish and danish messages

P1 readout and MBUS frames using the norwegian or swedish DLMS AMS format, or the list DLMS push 1 of Kamstrup meters in Denmark, can be parsed into meter specific objects or decoded into a common dictionary. Modules exist for P1 (generic format), Aidon, Kaifa and Kamstrup meters, but the easiest is to use [autodecoder.AutoDecoder](han/autodecoder.py) to automatically detect meter type and decode the frame into a dictionary. The dictionary content is as far as possible common between meters. Possible dictionary keys can be found as constants in [obis_map.py](han/obis_map.py). A value without such a name is kept under its OBIS code, and can get a name in a minor version.

Example:

```python
decoder = AutoDecoder()
frame = bytes.fromhex("e6e700" "0f" "40000000" "00" "0101" "020309060100010700ff060000011802020f00161b")
decoded = decoder.decode_message_payload(frame)
```

`decode_message_payload()` takes the payload of a frame, as SmartMeterMessagePayloadProtocol puts on its queue. `decode_message()` takes a whole message, as SmartMeterMessageProtocol puts on its queue.

# Decrypt protected messages

Some meters encrypt their messages. Kamstrup meters in Denmark, for example, send each message as a DLMS general-glo-ciphering APDU protected with AES-GCM-128, which han reads. So do Elgama and Kaifa meters of the Polish grid operator Stoen in their P1 readouts: after the identification line comes the encrypted content in place of the data lines. `DataReadout.is_protected` tells such a readout, and its `payload` is then the APDU, not text. `DataReadout.describe_protection()` tells how it is protected, with the manufacturer from the identification line, as the APDU names none. `decode_message` decodes it with the meter type from the identification line; `decode_message_payload` decodes the values only. Install the extra `crypto` of the package `amshan` (`pip install amshan[crypto]`, which installs [cryptography](https://pypi.org/project/cryptography/)), and give the keys from the grid company to `AutoDecoder` of the module `han.autodecoder`. Without cryptography, `AutoDecoder(security_keys=...)` raises ModuleNotFoundError.

```python
from han.autodecoder import AutoDecoder
from han.protection import SecurityKeys

keys = SecurityKeys.from_hex(
    "000102030405060708090A0B0C0D0E0F",  # encryption key (GUEK)
    authentication_key="D0D1D2D3D4D5D6D7D8D9DADBDCDDDEDF",  # GAK, only if the meter authenticates
)
decoder = AutoDecoder(security_keys=keys)
decoded = decoder.decode_message_payload(payload)
```

Messages that are not protected are decoded as before, also with keys. With the authentication key the tag of each message is checked, and an authentication key given for messages that are not authenticated is refused (`NotAuthenticatedError`), so that a changed message cannot pass unchecked. Without it the messages are read without that check, and a wrong encryption key can only be suspected: `AutoDecoder` logs it when no decoder accepts the decrypted content. [han.protection](han/protection.py) also tells, without keys, whether and how a message is protected (`is_protected()`, `describe_protection()`; each message has `describe_protection()` too, which raises `MalformedProtectionError` for a message that is not protected as it says), and takes the protection off a payload (`unprotect()`), with an error that tells a message that fails its check with the keys (a wrong key or a changed message, told only when the message is authenticated and the authentication key is given) from protection han does not read and from a broken message. Messages protected otherwise, such as with AES-GCM-256 or compressed, are not read yet. Keys are never shown by `repr`; log only the text of an error from `unprotect()`, not a traceback with its local variables, as they hold the keys.

# Public API and stability

What each module lists in `__all__` is the public API, and changes only in a major version. Other names can still be imported and are removed only after a deprecation, but are not documented and may change in other ways; the construct structures of the meter modules are for advanced use, and their form may change in minor versions. Names that start with `_` are private to the package.

Deprecated names and ways of calling give a `DeprecationWarning`, which says what to use instead, and go in the next major version. Python shows these warnings by default only for code run as `__main__`; run with `-W default::DeprecationWarning` to see them in your own code, or `-W error::DeprecationWarning` to make them errors.

The package logs to loggers under the name `han`, such as `han.hdlc` and `han.autodecoder`.
