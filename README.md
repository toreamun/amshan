[![GitHub Release](https://img.shields.io/github/release/toreamun/amshan?style=for-the-badge)](https://github.com/toreamun/amshan/releases)
[![License](https://img.shields.io/github/license/toreamun/amshan?style=for-the-badge)](LICENSE)

![Project Maintenance](https://img.shields.io/badge/maintainer-Tore%20Amundsen%20%40toreamun-blue.svg?style=for-the-badge)
[![buy me a coffee](https://img.shields.io/badge/If%20you%20like%20it-Buy%20me%20a%20coffee-orange.svg?style=for-the-badge)](https://www.buymeacoffee.com/toreamun)

# AMSHAN

Package to help decode smart power meter data stream of IEC 62056-21 Mode D P1 or DLMS/Cosem HDLC frames used by MBUS (Meter Bus). The package can both help reading frames of meter data and/or decoding them.

The package has special support for DLMS formats used by Aidon, Kaifa and Kamstrup smart meters (HAN) in Norway (See https://www.nek.no/info-ams-han-utviklere/) and Sweden. The Swedish P1 format is also supported.

## Reading asynchronous from a stream of data

SmartMeterMessagePayloadProtocol can be used to read smart meter P1 data readout (ascii) or MBUS HDLC (binary) frames asynchronous. The content of each message (no headers and control characters) is passed as bytes to a Queue. Headers are checked and checksum validated, and only content from non empty frames with expected length (only DLMS) and checksum is passed to the queue.

SmartMeterMessageProtocol can be used to read smart meter P1 data readout (ascii) or MBUS HDLC frames asynchronous. The complete message is sent to a Queue as an instance of a subclass of MeterMessageBase. Frames are not validated. This class is a more low level alternative to SmartMeterMessagePayloadProtocol. This type has to be used to get the meter type from P1 readouts as this is part of the message "header".

Both SmartMeterMessagePayloadProtocol and SmartMeterMessageProtocol is a [Python asyncio protocol](https://docs.python.org/3/library/asyncio-protocol.html#protocols). Protocols support different types of transports like network and serial.

It is recommended to use provided ConnectionManager and connection factories to read the data stream.

### Create protocol using transport

Pass a factory for the selected protocol (SmartMeterMessagePayloadProtocol or SmartMeterMessageProtocol) to a utility function of your selected transport (e.g., EventLoop.create_connection() for TCP/IP or serial_asyncio.create_serial_connection() for serial). The readers are instances: `ModeDReader()` for P1 and `HdlcFrameReader()` for HDLC.

Serial example:

```python
loop = asyncio.get_running_loop()
transport, protocol = await serial_asyncio.create_serial_connection(
    loop, lambda: SmartMeterMessagePayloadProtocol(queue, [ModeDReader()]), url="/dev/tty01"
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

### Create resilient connection with ConnectionManager

ConnectionManager maintains the connection and reconnects if it is lost. A back-off retry strategy is used when reconnecting, and a simple circuit breaker is used for lost connection. The connection factory must be an `async def` function.

`close()` stops the manager for good. It is synchronous, so a signal handler can call it; `connect_loop()` then returns. A serial port stays locked until its transport has closed it, which happens after `close()` returns: await `wait_closed()` before opening the port again.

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

# Decode norwegian and swedish messages

P1 readout and MBUS frames using the norwegian or swedish DLMS AMS format can be parsed into meter specific objects or decoded into a common dictionary. Modules exist for P1 (generic format), Aidon, Kaifa and Kamstrup meters, but the easiest is to use [autodecoder.AutoDecoder](han/autodecoder.py) to automatically detect meter type and decode the frame into a dictionary. The dictionary content is as far as possible common between meters. Possible dictionary keys can be found as constants in [obis_map.py](han/obis_map.py).

Example:

```python
decoder = AutoDecoder()
frame = bytes.fromhex("e6e700" "0f" "40000000" "00" "0101" "020309060100010700ff060000011802020f00161b")
decoded = decoder.decode_message_payload(frame)
```

`decode_message_payload()` takes the payload of a frame, as SmartMeterMessagePayloadProtocol puts on its queue. `decode_message()` takes a whole message, as SmartMeterMessageProtocol puts on its queue.

# Public API and stability

What each module lists in `__all__` is the public API, and changes only in a major version. Other names can still be imported and are removed only after a deprecation, but are not documented and may change in other ways; the construct structures of the meter modules are for advanced use, and their form may change in minor versions. Names that start with `_` are private to the package.

Deprecated names and ways of calling give a `DeprecationWarning`, which says what to use instead, and go in the next major version. Python shows these warnings by default only for code run as `__main__`; run with `-W default::DeprecationWarning` to see them in your own code, or `-W error::DeprecationWarning` to make them errors.

The package logs to loggers under the name `han`, such as `han.hdlc` and `han.autodecoder`.
