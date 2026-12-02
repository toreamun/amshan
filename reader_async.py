"""Util for reading from HAN port."""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import signal
import sys
from asyncio import Queue, Task, create_task, get_running_loop, run
from typing import Any

from han import autodecoder
from han.meter_connection import (
    AsyncConnectionFactory,
    ConnectionManager,
    MeterTransportProtocol,
)
from han.serial_connection_factory import create_serial_message_payload_connection
from han.tcp_connection_factory import create_tcp_message_payload_connection

logging.basicConfig(
    level=logging.DEBUG,
    format="%(levelname)7s: %(message)s",
    stream=sys.stderr,
)
LOG = logging.getLogger("")


def _get_arg_parser() -> argparse.ArgumentParser:
    def valid_host_port(host_port: str) -> tuple[str, str]:
        match host_port.split(":"):
            case [host, port]:
                return host, port
            case _:
                msg = f"Not a valid host and port: '{host_port}'."
                raise argparse.ArgumentTypeError(msg)

    parser = argparse.ArgumentParser("read HAN port")

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "-host",
        dest="hostandport",
        type=valid_host_port,
        help="input host and port separated by :",
    )
    group.add_argument("-serial", dest="serialdevice", help="input serial port")

    parser.add_argument(
        "-sp",
        dest="ser_parity",
        default="N",
        required=False,
        choices=["N", "O", "E"],
        help="input serial port parity",
    )
    parser.add_argument(
        "-sb",
        dest="ser_baudrate",
        default=2400,
        type=int,
        required=False,
        help="input serial port baud rate",
    )
    parser.add_argument("-mh", dest="mqtthost", default="localhost", help="mqtt host")
    parser.add_argument(
        "-mp", dest="mqttport", type=int, default=1883, help="mqtt port port"
    )
    parser.add_argument(
        "-t", dest="mqtttopic", default="han", help="mqtt publish topic"
    )
    parser.add_argument(
        "-dumpfile", dest="dumpfile", help="dump received bytes to file"
    )
    parser.add_argument(
        "-r",
        dest="reconnect",
        type=bool,
        default=True,
        help="automatic retry/reconnect meter connection",
    )
    parser.add_argument("-v", dest="verbose", default=False)
    return parser


def _json_converter(source: Any) -> str | None:
    if isinstance(source, datetime.datetime):
        return source.isoformat()
    return None


_decoder = autodecoder.AutoDecoder()


def _measure_received(frame: bytes) -> None:
    decoded_frame = _decoder.decode_message_payload(frame)
    if decoded_frame:
        json_frame = json.dumps(decoded_frame, default=_json_converter)
        LOG.debug("Decoded frame: %s", json_frame)
    else:
        LOG.error("Could not decode frame content: %s", frame.hex())


async def _process_frames(queue: Queue[bytes]) -> None:
    while True:
        frame = await queue.get()
        _measure_received(frame)


def _log_processing_failure(task: Task[None]) -> None:
    if not task.cancelled() and (ex := task.exception()):
        LOG.error("Frame processing stopped", exc_info=ex)


async def main() -> None:
    """Start reading."""
    args = _get_arg_parser().parse_args()
    loop = get_running_loop()  # for the signal handlers

    queue: Queue[bytes] = Queue()

    processing = create_task(_process_frames(queue))
    processing.add_done_callback(_log_processing_failure)

    async def tcp_connection_factory() -> MeterTransportProtocol:
        host, port = args.hostandport
        return await create_tcp_message_payload_connection(queue, host=host, port=port)

    async def serial_connection_factory() -> MeterTransportProtocol:
        return await create_serial_message_payload_connection(
            queue,
            url=args.serialdevice,
            baudrate=args.ser_baudrate,
            parity=args.ser_parity,
        )

    connection_factory: AsyncConnectionFactory = (
        serial_connection_factory if args.serialdevice else tcp_connection_factory
    )

    if args.reconnect:
        # use high-level ConnectionManager
        connection_manager = ConnectionManager(connection_factory)
        loop.add_signal_handler(signal.SIGINT, connection_manager.close)
        await connection_manager.connect_loop()
        await connection_manager.wait_closed()  # until the port is free again
    else:
        # use low-level transport and protocol
        transport, protocol = await connection_factory()
        loop.add_signal_handler(signal.SIGINT, transport.close)
        await protocol.done

    processing.cancel()
    LOG.info("Done...")


if __name__ == "__main__":
    run(main())
