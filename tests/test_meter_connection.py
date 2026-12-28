"""Tests for han.meter_connection."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import typing
import warnings
from collections.abc import Awaitable
from typing import Any

import pytest

from han import meter_connection
from han.dlde import DataReadout, ModeDReader
from han.hdlc import HdlcFrameReader
from han.meter_connection import (
    ConnectionManager,
    ExponentialBackOff,
    SmartMeterBaseProtocol,
    SmartMeterMessagePayloadProtocol,
    SmartMeterMessageProtocol,
)
from tests import frames

INFORMATION = frames.data_notification(
    frames.aidon_list(
        frames.aidon_register("1.0.1.7.0.255", frames.double_long_unsigned(1000), 0, 27)
    )
)
FRAME = frames.hdlc_frame(INFORMATION)


class FakeTransport:
    """Minimal transport used by the protocols."""

    def __init__(self, peername: Any = ("10.0.0.1", 3001)) -> None:
        self.peername = peername
        self.closed = 0
        self.fail_on_close = False

    def get_extra_info(self, name: str, default: Any = None) -> Any:
        return self.peername if name == "peername" else default

    def close(self) -> None:
        self.closed += 1
        if self.fail_on_close:
            raise OSError("close failed")


class FakeSerialTransport(FakeTransport):
    """Transport with a serial attribute, like the transports of the serial packages."""

    serial: Any = "Serial<port='/dev/ttyUSB0'>"

    def __init__(self, **serial_attributes: Any) -> None:
        super().__init__()
        if serial_attributes:
            self.serial = type("Serial", (), serial_attributes)()


def hdlc_readers() -> list[Any]:
    return [HdlcFrameReader(use_octet_stuffing=False)]


class TestExponentialBackOff:
    """ExponentialBackOff."""

    def test_doubles_up_to_max_and_resets(self) -> None:
        back_off = ExponentialBackOff()
        assert back_off.current_delay_sec == 0

        delays = []
        for _ in range(8):
            back_off.failure()
            delays.append(back_off.current_delay_sec)
        assert delays == [1, 2, 4, 8, 16, 32, 60, 60]

        back_off.reset()
        assert back_off.current_delay_sec == 0


class TestSmartMeterMessageProtocol:
    """SmartMeterMessageProtocol and the common base protocol."""

    async def test_frames_in_chunks_are_queued(self) -> None:
        queue: asyncio.Queue[Any] = asyncio.Queue()
        protocol = SmartMeterMessageProtocol(queue, hdlc_readers())
        protocol.connection_made(FakeTransport())  # type: ignore[arg-type]

        data = FRAME + FRAME
        for start in range(0, len(data), 7):
            protocol.data_received(data[start : start + 7])

        assert queue.qsize() == 2
        message = queue.get_nowait()
        assert message.is_valid
        assert message.payload == INFORMATION

    async def test_reader_is_selected_from_candidates(self) -> None:
        queue: asyncio.Queue[Any] = asyncio.Queue()
        readout = frames.p1_readout("ABC5TEST", ["1-0:1.7.0(01.000*kW)"])
        protocol = SmartMeterMessageProtocol(
            queue, [HdlcFrameReader(use_octet_stuffing=False), ModeDReader()]
        )
        protocol.connection_made(FakeTransport())  # type: ignore[arg-type]

        protocol.data_received(readout)
        protocol.data_received(readout)

        assert queue.qsize() == 2
        assert all(queue.get_nowait().is_valid for _ in range(2))

    async def test_nothing_queued_before_a_valid_message(self) -> None:
        queue: asyncio.Queue[Any] = asyncio.Queue()
        protocol = SmartMeterMessageProtocol(queue, hdlc_readers())
        protocol.connection_made(FakeTransport())  # type: ignore[arg-type]

        broken = bytearray(FRAME)
        broken[-3] ^= 0xFF  # corrupt FCS
        protocol.data_received(bytes(broken))

        assert queue.empty()

    async def test_invalid_message_after_selection_is_queued(self) -> None:
        queue: asyncio.Queue[Any] = asyncio.Queue()
        protocol = SmartMeterMessageProtocol(queue, hdlc_readers())
        protocol.connection_made(FakeTransport())  # type: ignore[arg-type]
        protocol.data_received(FRAME)

        broken = bytearray(FRAME)
        broken[-3] ^= 0xFF
        protocol.data_received(bytes(broken))

        assert queue.qsize() == 2
        queue.get_nowait()
        assert not queue.get_nowait().is_valid

    async def test_header_given_up_after_selection_is_queued_as_invalid(
        self,
    ) -> None:
        queue: asyncio.Queue[Any] = asyncio.Queue()
        protocol = SmartMeterMessageProtocol(queue, hdlc_readers())
        protocol.connection_made(FakeTransport())  # type: ignore[arg-type]
        protocol.data_received(FRAME)
        queue.get_nowait()

        wrong_hcs = bytearray(FRAME)
        wrong_hcs[7] ^= 0xFF  # first HCS octet
        protocol.data_received(bytes(wrong_hcs[:-1]) + FRAME)

        received = [queue.get_nowait() for _ in range(queue.qsize())]
        assert [(m.as_bytes, m.is_valid) for m in received] == [
            (bytes(wrong_hcs[1:9]), False),
            (FRAME[1:-1], True),
        ]

    async def test_connection_lost_closes_transport_and_sets_done(self) -> None:
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        transport = FakeTransport()
        protocol.connection_made(transport)  # type: ignore[arg-type]

        protocol.connection_lost(ConnectionResetError("reset"))

        assert transport.closed == 1
        await asyncio.wait_for(protocol.done, 1)

    async def test_connection_lost_survives_failing_close(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        transport = FakeTransport()
        transport.fail_on_close = True
        protocol.connection_made(transport)  # type: ignore[arg-type]

        with caplog.at_level(logging.WARNING):
            protocol.connection_lost(None)

        assert "Error when closing transport" in caplog.text
        await asyncio.wait_for(protocol.done, 1)

    @pytest.mark.parametrize(
        ("transport", "expected"),
        [
            (FakeTransport(("10.0.0.1", 3001)), "host 10.0.0.1 and port 3001"),
            (FakeSerialTransport(), "connected to Serial<port='/dev/ttyUSB0'>"),
            pytest.param(
                FakeSerialTransport(path="/dev/ttyUSB0", baudrate=2400),
                "connected to serial port /dev/ttyUSB0 at 2400 baud",
                id="serialx",
            ),
            pytest.param(
                FakeSerialTransport(port="/dev/ttyUSB0", baudrate=2400),
                "connected to serial port /dev/ttyUSB0 at 2400 baud",
                id="pyserial",
            ),
            pytest.param(
                FakeSerialTransport(port="socket://host:1", baudrate=None),
                "connected to serial port socket://host:1\n",
                id="no-baudrate",
            ),
            pytest.param(
                FakeSerialTransport(
                    port="/dev/ttyUSB0",
                    baudrate=2400,
                    bytesize=8,
                    parity="E",
                    stopbits=1,
                ),
                "connected to serial port /dev/ttyUSB0 at 2400 baud 8E1\n",
                id="frame-format",
            ),
            pytest.param(
                FakeSerialTransport(
                    port="/dev/ttyUSB0",
                    baudrate=2400,
                    bytesize=7,
                    parity="N",
                    stopbits=1.5,
                ),
                "connected to serial port /dev/ttyUSB0 at 2400 baud 7N1.5\n",
                id="one-and-a-half-stop-bits",
            ),
            pytest.param(
                FakeSerialTransport(
                    port="/dev/ttyUSB0", baudrate=2400, bytesize=8, parity="E"
                ),
                "connected to serial port /dev/ttyUSB0 at 2400 baud\n",
                id="frame-format-not-complete",
            ),
            pytest.param(
                FakeSerialTransport(
                    port="/dev/ttyUSB0",
                    baudrate=2400,
                    bytesize=8,
                    parity="E",
                    stopbits="?",
                ),
                "connected to serial port /dev/ttyUSB0 at 2400 baud\n",
                id="stop-bits-not-a-number",
            ),
            (FakeTransport(None), "FakeTransport"),
        ],
    )
    async def test_transport_info_is_logged(
        self, transport: FakeTransport, expected: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())

        with caplog.at_level(logging.INFO):
            protocol.connection_made(transport)  # type: ignore[arg-type]

        assert expected in caplog.text

    @pytest.mark.parametrize(
        ("module", "settings", "expected"),
        [
            pytest.param(
                "serialx",
                {"baudrate": 2400, "parity": "E"},
                "serial port /dev/ttyUSB0 at 2400 baud 8E1",
                id="serialx",
            ),
            pytest.param(
                "serialx",
                {"baudrate": 115200, "byte_size": 7, "parity": None, "stopbits": 2},
                "serial port /dev/ttyUSB0 at 115200 baud 7N2",
                id="serialx-7N2",
            ),
            pytest.param(
                "serial",
                {"baudrate": 2400, "parity": "E", "do_not_open": True},
                "serial port /dev/ttyUSB0 at 2400 baud 8E1",
                id="pyserial",
            ),
            pytest.param(
                "serial",
                {"baudrate": 115200, "bytesize": 7, "stopbits": 2, "do_not_open": True},
                "serial port /dev/ttyUSB0 at 115200 baud 7N2",
                id="pyserial-7N2",
            ),
        ],
    )
    async def test_serial_port_of_the_serial_package_is_logged_with_its_frame_format(
        self,
        module: str,
        settings: dict[str, Any],
        expected: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The port object is that of the serial package itself, which is not opened."""
        package = pytest.importorskip(module)
        transport = FakeSerialTransport()
        transport.serial = package.serial_for_url("/dev/ttyUSB0", **settings)
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())

        with caplog.at_level(logging.INFO):
            protocol.connection_made(transport)  # type: ignore[arg-type]

        assert [record.getMessage() for record in caplog.records] == [
            f"SmartMeterMessageProtocol[{protocol.instance_id}]: "
            f"Smart meter connected to {expected}"
        ]

    async def test_secrets_in_the_url_of_serialx_are_not_logged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """serialx takes secrets as parameters of the URL, and the URL is logged."""
        serialx = pytest.importorskip("serialx")
        transport = FakeSerialTransport()
        transport.serial = serialx.serial_for_url(
            "socket://user:pass-word@192.0.2.1:2001"
            "?password=pass-word&key=pass-word&noise_psk=pass-word&other=1",
            baudrate=2400,
            parity="E",
        )
        transport.fail_on_close = True
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        name = f"SmartMeterMessageProtocol[{protocol.instance_id}]"
        port = (
            "serial port socket://REDACTED@192.0.2.1:2001"
            "?password=REDACTED&key=REDACTED&noise_psk=REDACTED&other=1 at 2400 baud 8E1"
        )

        with caplog.at_level(logging.DEBUG):
            protocol.connection_made(transport)  # type: ignore[arg-type]
            protocol.connection_lost(ConnectionResetError("reset"))

        assert [record.getMessage() for record in caplog.records] == [
            f"{name}: Smart meter connected to {port}",
            f"{name}: Connection to {port} lost: reset",
            f"{name}: Error when closing transport {port} for lost connection: "
            "close failed",
        ]
        assert "pass-word" not in caplog.text
        assert "user" not in "".join(record.getMessage() for record in caplog.records)

    async def test_url_of_pyserial_is_logged_as_it_is(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Only the URLs of serialx are known to carry secrets."""
        serial = pytest.importorskip("serial")
        url = "socket://192.0.2.1:2001?logging=debug"
        transport = FakeSerialTransport()
        transport.serial = serial.serial_for_url(url, baudrate=2400, do_not_open=True)
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())

        with caplog.at_level(logging.INFO):
            protocol.connection_made(transport)  # type: ignore[arg-type]

        assert [record.getMessage() for record in caplog.records] == [
            f"SmartMeterMessageProtocol[{protocol.instance_id}]: "
            f"Smart meter connected to serial port {url} at 2400 baud 8N1"
        ]

    async def test_eof_closes_transport(self) -> None:
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        assert protocol.eof_received() is False

    async def test_instances_get_increasing_ids(self) -> None:
        first = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        second = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        assert second.instance_id == first.instance_id + 1


class TestSmartMeterMessagePayloadProtocol:
    """SmartMeterMessagePayloadProtocol."""

    async def test_payload_of_valid_message_is_queued(self) -> None:
        queue: asyncio.Queue[bytes] = asyncio.Queue()
        protocol = SmartMeterMessagePayloadProtocol(queue, hdlc_readers())
        protocol.connection_made(FakeTransport())  # type: ignore[arg-type]

        protocol.data_received(FRAME)

        assert queue.get_nowait() == INFORMATION

    async def test_empty_and_invalid_messages_are_not_queued(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        queue: asyncio.Queue[bytes] = asyncio.Queue()
        protocol = SmartMeterMessagePayloadProtocol(queue, hdlc_readers())
        protocol.connection_made(FakeTransport())  # type: ignore[arg-type]
        protocol.data_received(FRAME)
        queue.get_nowait()

        broken = bytearray(FRAME)
        broken[-3] ^= 0xFF
        with caplog.at_level(logging.DEBUG):
            protocol.data_received(frames.hdlc_frame(b""))
            protocol.data_received(bytes(broken))

        assert queue.empty()
        assert "Got empty message." in caplog.text
        assert "Got invalid message" in caplog.text


BROKEN_FRAME = FRAME[:-3] + bytes([FRAME[-3] ^ 0xFF]) + FRAME[-2:]
READOUT = frames.p1_readout("ABC5TEST", ["1-0:1.7.0(00.500*kW)"])
BAD_CRC_READOUT = READOUT[: READOUT.rindex(b"!") + 1] + b"0000\r\n"


@pytest.mark.parametrize(
    ("readers", "data"),
    [(hdlc_readers, BROKEN_FRAME), (lambda: [ModeDReader()], BAD_CRC_READOUT)],
    ids=["hdlc", "p1"],
)
async def test_invalid_message_is_logged_at_debug_level(
    caplog: pytest.LogCaptureFixture, readers: Any, data: bytes
) -> None:
    queue: asyncio.Queue[bytes] = asyncio.Queue()
    protocol = SmartMeterMessagePayloadProtocol(queue, readers())
    protocol.connection_made(FakeTransport())  # type: ignore[arg-type]
    protocol.data_received(READOUT if data is BAD_CRC_READOUT else FRAME)
    queue.get_nowait()

    with caplog.at_level(logging.DEBUG):
        protocol.data_received(data)

    assert queue.empty()
    assert caplog.text.count("Got invalid message") == 1
    assert [r.getMessage() for r in caplog.records if r.levelno > logging.DEBUG] == []


@pytest.fixture(autouse=True)
async def no_connection_manager_tasks_left() -> Any:
    """Fail a test that leaves a ConnectionManager coroutine (such as connect_loop) running."""
    yield
    await asyncio.sleep(0)
    left = [
        t
        for t in asyncio.all_tasks()
        if not t.done()
        and "ConnectionManager." in getattr(t.get_coro(), "__qualname__", "")
    ]
    assert left == []


async def ended(task: asyncio.Task[Any]) -> Any:
    """Wait for a task to end by itself, and return its result.

    Unlike wait_for(), this does not cancel the task on timeout: a ConnectionManager
    that is closed takes a cancel as a normal end, which would hide that it never ended.
    """
    done, _ = await asyncio.wait((task,), timeout=2)
    assert done, "the task did not end"
    return task.result()


class FakeConnections:
    """Connection factory returning protocols with fake transports."""

    def __init__(self, failures: int = 0) -> None:
        self.failures = failures
        self.calls = 0
        self.protocols: list[SmartMeterMessageProtocol] = []
        self.transports: list[FakeTransport] = []
        self.connected = asyncio.Event()

    async def factory(self) -> Any:
        self.calls += 1
        if self.calls <= self.failures:
            raise ConnectionRefusedError("refused")
        transport = FakeTransport()
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        protocol.connection_made(transport)  # type: ignore[arg-type]
        self.transports.append(transport)
        self.protocols.append(protocol)
        self.connected.set()
        return transport, protocol

    async def wait_connected(self) -> SmartMeterMessageProtocol:
        await asyncio.wait_for(self.connected.wait(), 2)
        self.connected.clear()
        return self.protocols[-1]


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record back-off sleeps instead of waiting."""
    recorded: list[float] = []
    real_sleep = asyncio.sleep

    async def fake_sleep(delay: float) -> None:
        recorded.append(delay)
        await real_sleep(0)

    monkeypatch.setattr(meter_connection, "sleep", fake_sleep)
    return recorded


class HeldSleep:
    """Back-off sleep that is recorded and held until wake_up is set."""

    def __init__(self) -> None:
        self.delays: list[float] = []
        self.sleeping = asyncio.Event()
        self.wake_up = asyncio.Event()

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)
        self.sleeping.set()
        await self.wake_up.wait()


@pytest.fixture
def held_sleep(monkeypatch: pytest.MonkeyPatch) -> HeldSleep:
    """Hold back-off sleeps, so that a test can act while the loop sleeps."""
    held = HeldSleep()
    monkeypatch.setattr(meter_connection, "sleep", held)
    return held


class TestConnectionManager:
    """ConnectionManager."""

    def test_factory_must_be_coroutine_function(self) -> None:
        with pytest.raises(ValueError, match="awaitable"):
            ConnectionManager(lambda: None)  # type: ignore[arg-type,return-value]

    def test_a_function_that_returns_a_coroutine_is_told_what_is_needed(self) -> None:
        connections = FakeConnections()

        # A lambda that returns the coroutine is an easy mistake: the result can be
        # awaited, but the factory itself is not a coroutine function.
        with pytest.raises(ValueError) as error:
            ConnectionManager(lambda: connections.factory())  # noqa: PLW0108 - the lambda is tested

        assert "coroutine function" in str(error.value)
        assert "functools.partial" in str(error.value)

    def test_a_callable_object_is_told_what_is_needed(self) -> None:
        class Factory:
            async def __call__(self) -> Any:
                return None

        # inspect.iscoroutinefunction is False for an object with an async __call__.
        with pytest.raises(ValueError) as error:
            ConnectionManager(Factory())

        assert "callable object" in str(error.value)
        assert "inspect.iscoroutinefunction" in str(error.value)

    def test_a_partial_of_a_coroutine_function_is_accepted(self) -> None:
        connections = FakeConnections()

        ConnectionManager(functools.partial(connections.factory))
        ConnectionManager(functools.partial(type(connections).factory, connections))

    async def test_close_stops_loop_and_closes_transport(
        self, sleeps: list[float]
    ) -> None:
        connections = FakeConnections()
        manager = ConnectionManager(connections.factory)
        loop_task = asyncio.create_task(manager.connect_loop())

        await connections.wait_connected()
        manager.close()
        await ended(loop_task)

        assert connections.calls == 1
        assert connections.transports[0].closed == 1
        assert sleeps == []

    async def test_reconnects_when_connection_is_lost(
        self, sleeps: list[float]
    ) -> None:
        connections = FakeConnections()
        manager = ConnectionManager(connections.factory)
        loop_task = asyncio.create_task(manager.connect_loop())

        protocol = await connections.wait_connected()
        protocol.connection_lost(ConnectionResetError())
        await connections.wait_connected()

        manager.close()
        await ended(loop_task)
        assert connections.calls == 2
        assert sleeps == []

    async def test_backs_off_exponentially_after_connect_errors(
        self, sleeps: list[float]
    ) -> None:
        connections = FakeConnections(failures=3)
        manager = ConnectionManager(connections.factory)
        loop_task = asyncio.create_task(manager.connect_loop())

        await connections.wait_connected()
        manager.close()
        await ended(loop_task)

        assert connections.calls == 4
        assert sleeps == [1, 2, 4]
        assert manager.back_off_connect_error.current_delay_sec == 0

    async def test_sleeps_when_connection_is_lost_twice_quickly(
        self, sleeps: list[float]
    ) -> None:
        connections = FakeConnections()
        manager = ConnectionManager(connections.factory)
        loop_task = asyncio.create_task(manager.connect_loop())

        (await connections.wait_connected()).connection_lost(None)
        (await connections.wait_connected()).connection_lost(None)
        await connections.wait_connected()

        manager.close()
        await ended(loop_task)
        assert sleeps == [manager.connection_lost_back_off_sleep_sec]

    @pytest.mark.parametrize(
        ("ticks", "threshold", "backs_off"),
        [
            pytest.param(range(0, 1000, 100), 5, False, id="far apart"),
            pytest.param([0, 1], 5, True, id="close together from 0"),
            pytest.param([0, 5], 5, False, id="just the threshold apart"),
            pytest.param([0, 10], 50, True, id="within a threshold of 50"),
            pytest.param([0, 3], 1, False, id="beyond a threshold of 1"),
        ],
    )
    async def test_time_between_losses_is_measured_with_the_monotonic_clock(
        self,
        ticks: typing.Iterable[int],
        threshold: int,
        backs_off: bool,
        sleeps: list[float],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # time.monotonic() at each loss; 0 is a time like any other.
        clock = iter(ticks)
        monkeypatch.setattr(meter_connection, "monotonic", lambda: next(clock))
        connections = FakeConnections()
        manager = ConnectionManager(connections.factory)
        manager.connection_lost_back_off_threshold = threshold
        loop_task = asyncio.create_task(manager.connect_loop())

        (await connections.wait_connected()).connection_lost(None)
        (await connections.wait_connected()).connection_lost(None)
        await connections.wait_connected()

        manager.close()
        await ended(loop_task)
        expected = [manager.connection_lost_back_off_sleep_sec] if backs_off else []
        assert sleeps == expected

    def test_measuring_a_loss_gives_no_deprecation_warning(self) -> None:
        manager = ConnectionManager(FakeConnections().factory)

        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            manager._update_connection_lost_circuit_breaker()

    @pytest.mark.filterwarnings("error::DeprecationWarning")
    def test_creating_a_manager_gives_no_deprecation_warning(self) -> None:
        ConnectionManager(FakeConnections().factory)

    def test_threshold_is_set_from_its_own_constant(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            ConnectionManager, "DEFAULT_CONNECTION_LOST_BACK_OFF_THRESHOLD", 7
        )

        manager = ConnectionManager(FakeConnections().factory)

        assert manager.connection_lost_back_off_threshold == 7

    async def test_close_while_waiting_for_back_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        connections = FakeConnections(failures=100)
        manager = ConnectionManager(connections.factory)
        sleeping = asyncio.Event()

        async def slow_sleep(_delay: float) -> None:
            sleeping.set()
            await asyncio.sleep(3600)

        monkeypatch.setattr(meter_connection, "sleep", slow_sleep)
        loop_task = asyncio.create_task(manager.connect_loop())

        await asyncio.wait_for(sleeping.wait(), 2)
        manager.close()
        await ended(loop_task)

        assert connections.calls == 1

    @pytest.mark.usefixtures("sleeps")
    async def test_closed_manager_does_not_connect_again(self) -> None:
        connections = FakeConnections()
        manager = ConnectionManager(connections.factory)
        loop_task = asyncio.create_task(manager.connect_loop())
        await connections.wait_connected()
        manager.close()
        await ended(loop_task)

        await ended(asyncio.create_task(manager.connect_loop()))

        assert connections.calls == 1


@pytest.mark.parametrize("phase", ["connecting", "back-off"])
async def test_close_stops_a_connect_attempt_in_progress(
    phase: str, held_sleep: HeldSleep
) -> None:
    calls = 0
    in_progress = asyncio.Event()
    cancelled = False

    async def factory() -> None:
        nonlocal calls, cancelled
        calls += 1
        if phase == "back-off" and calls == 1:
            raise ConnectionRefusedError
        in_progress.set()
        try:
            await asyncio.Event().wait()  # connection attempt in progress
        except asyncio.CancelledError:
            cancelled = True
            raise

    manager = meter_connection.ConnectionManager(factory)  # type: ignore[arg-type]
    loop_task = asyncio.create_task(manager.connect_loop())
    started = held_sleep.sleeping if phase == "back-off" else in_progress
    await asyncio.wait_for(started.wait(), 2)

    manager.close()
    await ended(loop_task)

    assert not loop_task.cancelled(), "close() ends the loop normally"
    assert calls == 1
    assert cancelled is (phase == "connecting")


# A register value with the bytes "/" (P1 start character), 0xFF and line feed.
INFORMATION_LIKE_P1_START = frames.data_notification(
    frames.aidon_list(
        frames.aidon_register(
            "1.0.1.8.0.255", frames.double_long_unsigned(0x2FFF0A00), 0, 30
        )
    )
)
FRAME_LIKE_P1_START = frames.hdlc_frame(INFORMATION_LIKE_P1_START)

P1_GOOD = frames.p1_readout("LGF5E360", ["1-0:1.7.0(00.123*kW)"])
P1_BAD_END_LINE = P1_GOOD[: P1_GOOD.index(b"!")] + b"!12G4\r\n"


def drain(queue: asyncio.Queue[Any]) -> list[Any]:
    return [queue.get_nowait() for _ in range(queue.qsize())]


def hdlc_and_p1_readers() -> list[Any]:
    return [HdlcFrameReader(use_octet_stuffing=False), ModeDReader()]


async def test_hdlc_frame_with_p1_start_character_in_chunks_is_queued() -> None:
    # Until the first frame is complete, every reader candidate gets the bytes.
    start = FRAME_LIKE_P1_START.index(b"\x2f\xff\x0a")
    assert b"\x2f" not in FRAME_LIKE_P1_START[:start], "test setup"
    queue: asyncio.Queue[Any] = asyncio.Queue()
    protocol = SmartMeterMessageProtocol(queue, hdlc_and_p1_readers())

    protocol.data_received(FRAME_LIKE_P1_START[:-4])
    protocol.data_received(FRAME_LIKE_P1_START[-4:])
    protocol.data_received(FRAME)

    assert [m.payload for m in drain(queue)] == [INFORMATION_LIKE_P1_START, INFORMATION]


@pytest.mark.parametrize(
    "preceding", [b"", P1_GOOD], ids=["before-reader-selected", "reader-selected"]
)
async def test_p1_readout_with_bad_end_line_does_not_stop_other_readouts(
    preceding: bytes,
) -> None:
    queue: asyncio.Queue[bytes] = asyncio.Queue()
    protocol = SmartMeterMessagePayloadProtocol(queue, hdlc_and_p1_readers())
    protocol.data_received(preceding)
    drain(queue)

    protocol.data_received(P1_BAD_END_LINE + P1_GOOD)

    assert drain(queue) == [DataReadout(P1_GOOD).payload]


class SlowClosingTransport(FakeTransport):
    """Transport that reports the connection lost only when the test lets it.

    serialx closes the port in an executor and calls connection_lost afterwards, so the
    port is still locked for a while after close() returns.
    """

    def __init__(self) -> None:
        super().__init__()
        self.protocol: SmartMeterMessageProtocol | None = None
        self.release = asyncio.Event()

    def close(self) -> None:
        super().close()
        if self.closed == 1:  # the protocol closes the transport again when lost
            asyncio.get_running_loop().create_task(self._lose_connection())

    async def _lose_connection(self) -> None:
        await self.release.wait()
        assert self.protocol is not None
        self.protocol.connection_lost(None)


async def test_no_connection_is_made_after_close_during_back_off(
    held_sleep: HeldSleep,
) -> None:
    connections = FakeConnections(failures=1)
    manager = meter_connection.ConnectionManager(connections.factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.wait_for(held_sleep.sleeping.wait(), 2)

    manager.close()
    await ended(loop_task)
    held_sleep.wake_up.set()
    await asyncio.sleep(0)

    assert connections.calls == 1


def other_tasks() -> list[asyncio.Task[Any]]:
    """Return the tasks that are not done, other than the one running the test."""
    return [
        t
        for t in asyncio.all_tasks()
        if not t.done() and t is not asyncio.current_task()
    ]


async def test_connect_attempt_after_close_is_cancelled_not_kept() -> None:
    started = asyncio.Event()
    finish = asyncio.Event()
    completed = False

    async def factory() -> Any:
        nonlocal completed
        started.set()
        await finish.wait()  # like serialx, which opens the port in an executor
        completed = True
        raise AssertionError("not reached")

    manager = meter_connection.ConnectionManager(factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.wait_for(started.wait(), 2)

    manager.close()
    await ended(loop_task)
    finish.set()
    await asyncio.sleep(0)

    assert not completed
    assert other_tasks() == []


async def test_close_waits_for_a_cancelled_factory_to_release_the_port() -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    async def factory() -> Any:
        # Like serialx, which closes the port and waits until it is closed before it
        # lets the cancellation through.
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()
            raise

    manager = meter_connection.ConnectionManager(factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.wait_for(started.wait(), 2)

    manager.close()
    waiting = asyncio.create_task(manager.wait_closed())
    await asyncio.sleep(0)
    assert not loop_task.done(), "the factory is still releasing the port"
    assert not waiting.done()

    release.set()
    await ended(loop_task)
    await asyncio.wait_for(waiting, 2)


async def test_cancelling_connect_loop_cancels_the_attempt() -> None:
    started = asyncio.Event()
    cancelled = False

    async def factory() -> Any:
        nonlocal cancelled
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled = True
            raise

    manager = meter_connection.ConnectionManager(factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.wait_for(started.wait(), 2)

    loop_task.cancel()
    await asyncio.gather(loop_task, return_exceptions=True)

    assert loop_task.cancelled(), "a cancel from outside is let through"
    assert cancelled
    assert other_tasks() == []


@pytest.mark.usefixtures("sleeps")
async def test_reconnecting_does_not_pile_up_tasks() -> None:
    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)
    loop_task = asyncio.create_task(manager.connect_loop())

    counts = []
    for _ in range(5):
        protocol = await connections.wait_connected()
        await asyncio.sleep(0)
        counts.append(len(other_tasks()))
        protocol.connection_lost(None)
    await connections.wait_connected()

    try:
        assert counts == [counts[0]] * 5
    finally:
        manager.close()
        await ended(loop_task)


def slow_closing_factory(
    transport: SlowClosingTransport, connected: asyncio.Event
) -> Any:
    async def factory() -> Any:
        connection = connect(transport)
        connected.set()
        return connection

    return factory


def connect(
    transport: SlowClosingTransport,
) -> tuple[SlowClosingTransport, SmartMeterMessageProtocol]:
    """Connect a protocol to the transport, as the transport functions of asyncio do."""
    protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
    protocol.connection_made(transport)  # type: ignore[arg-type]
    transport.protocol = protocol
    return transport, protocol


async def test_wait_closed_returns_when_the_port_is_closed() -> None:
    transport = SlowClosingTransport()
    connected = asyncio.Event()
    manager = meter_connection.ConnectionManager(
        slow_closing_factory(transport, connected)
    )
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.wait_for(connected.wait(), 2)

    manager.close()
    waiting = asyncio.create_task(manager.wait_closed())
    await ended(loop_task)
    await asyncio.sleep(0)
    assert not waiting.done(), "the loop has ended, but the port is not closed yet"

    transport.release.set()
    await asyncio.wait_for(waiting, 2)
    assert transport.closed == 2  # by close(), and by the protocol when lost


async def test_a_cancelled_wait_closed_does_not_stop_a_later_one_waiting() -> None:
    transport = SlowClosingTransport()
    connected = asyncio.Event()
    manager = meter_connection.ConnectionManager(
        slow_closing_factory(transport, connected)
    )
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.wait_for(connected.wait(), 2)
    manager.close()
    await ended(loop_task)

    waiting = asyncio.create_task(manager.wait_closed())
    await asyncio.sleep(0)
    waiting.cancel()
    await asyncio.gather(waiting, return_exceptions=True)

    waiting = asyncio.create_task(manager.wait_closed())
    await asyncio.sleep(0)
    assert not waiting.done(), "the port is still closing"
    transport.release.set()
    await asyncio.wait_for(waiting, 2)


async def test_cancelling_connect_loop_while_connected_closes_the_connection() -> None:
    transport = SlowClosingTransport()
    connected = asyncio.Event()
    manager = meter_connection.ConnectionManager(
        slow_closing_factory(transport, connected)
    )
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.wait_for(connected.wait(), 2)

    loop_task.cancel()
    await asyncio.gather(loop_task, return_exceptions=True)
    assert loop_task.cancelled()
    assert transport.closed == 1
    waiting = asyncio.create_task(manager.wait_closed())
    await asyncio.sleep(0)
    assert not waiting.done()

    transport.release.set()
    await asyncio.wait_for(waiting, 2)
    assert other_tasks() == []


async def test_connection_made_while_closing_is_closed() -> None:
    transport = FakeTransport()
    manager: meter_connection.ConnectionManager

    async def factory() -> Any:
        # Like pyserial-asyncio, which opens the port without awaiting.
        manager.close()
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        protocol.connection_made(transport)  # type: ignore[arg-type]
        return transport, protocol

    manager = meter_connection.ConnectionManager(factory)
    await ended(asyncio.create_task(manager.connect_loop()))

    assert transport.closed == 1


async def test_wait_closed_returns_after_the_connection_was_lost_by_itself(
    held_sleep: HeldSleep,
) -> None:
    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)
    manager.connection_lost_back_off_threshold = 3600
    loop_task = asyncio.create_task(manager.connect_loop())
    for _ in range(2):
        protocol = await connections.wait_connected()
        protocol.connection_lost(None)
    await asyncio.wait_for(held_sleep.sleeping.wait(), 2)

    manager.close()
    await asyncio.wait_for(manager.wait_closed(), 2)
    await ended(loop_task)


async def test_wait_closed_returns_at_once_when_the_loop_never_ran() -> None:
    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)

    await asyncio.wait_for(manager.wait_closed(), 0.1)


async def test_close_before_connect_loop_stops_it_from_connecting() -> None:
    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)

    manager.close()
    await ended(asyncio.create_task(manager.connect_loop()))
    await asyncio.wait_for(manager.wait_closed(), 0.1)

    assert connections.calls == 0


@pytest.mark.parametrize("stop", ["close", "cancel"])
async def test_transport_that_can_be_neither_closed_nor_aborted_is_logged(
    stop: str, caplog: pytest.LogCaptureFixture
) -> None:
    connections = FakeConnections()  # its transports have no abort()
    manager = meter_connection.ConnectionManager(connections.factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await connections.wait_connected()
    connections.transports[-1].fail_on_close = True

    if stop == "close":
        manager.close()  # does not raise
    else:
        loop_task.cancel()
    await asyncio.gather(loop_task, return_exceptions=True)

    assert loop_task.cancelled() is (stop == "cancel")
    await asyncio.wait_for(manager.wait_closed(), 0.1)
    assert "close failed" in caplog.text
    assert [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR] == [
        "The connection cannot be aborted, it may still be open"
    ]


async def test_transport_whose_abort_fails_too_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class FailingAbortTransport(FakeTransport):
        def abort(self) -> None:
            raise OSError("abort failed")

    transport = FailingAbortTransport()
    transport.fail_on_close = True

    async def factory() -> Any:
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        protocol.connection_made(transport)  # type: ignore[arg-type]
        return transport, protocol

    manager = meter_connection.ConnectionManager(factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.sleep(0)
    manager.close()
    await ended(loop_task)

    await asyncio.wait_for(manager.wait_closed(), 0.1)
    assert "abort failed" in caplog.text
    assert "Error aborting the connection" in caplog.text


async def test_error_in_the_back_off_strategy_ends_the_loop() -> None:
    class FailingBackOff(meter_connection.ExponentialBackOff):
        @property
        def current_delay_sec(self) -> int:
            raise RuntimeError("back-off failed")

    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)
    manager.back_off_connect_error = FailingBackOff()

    with pytest.raises(RuntimeError, match="back-off failed"):
        await ended(asyncio.create_task(manager.connect_loop()))

    assert connections.calls == 0
    await asyncio.wait_for(manager.wait_closed(), 0.1)


async def test_second_connect_loop_at_the_same_time_is_refused() -> None:
    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await connections.wait_connected()

    try:
        with pytest.raises(RuntimeError, match="already running"):
            await ended(asyncio.create_task(manager.connect_loop()))
    finally:
        manager.close()
        await ended(loop_task)


async def test_connection_lost_twice_is_harmless() -> None:
    protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
    protocol.connection_made(FakeTransport())  # type: ignore[arg-type]

    protocol.connection_lost(None)
    protocol.connection_lost(OSError("lost again"))

    await asyncio.wait_for(protocol.done, 0.1)


def test_done_is_typed_as_an_awaitable_as_before() -> None:
    hints = typing.get_type_hints(vars(SmartMeterBaseProtocol)["done"].fget)

    assert hints["return"] == Awaitable[None]


async def test_a_wait_for_done_that_times_out_does_not_cancel_it() -> None:
    protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
    protocol.connection_made(FakeTransport())  # type: ignore[arg-type]

    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0):
            await protocol.done
    protocol.connection_lost(None)

    await asyncio.wait_for(protocol.done, 0.1)


async def test_cancelled_error_raised_by_the_factory_is_a_failed_attempt(
    sleeps: list[float], caplog: pytest.LogCaptureFixture
) -> None:
    connections = FakeConnections()
    calls = 0

    async def factory() -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise asyncio.CancelledError  # not a cancel of the loop
        return await connections.factory()

    manager = meter_connection.ConnectionManager(factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await connections.wait_connected()
    manager.close()
    await ended(loop_task)

    assert calls == 2
    assert sleeps == [1], "the back-off after a failed attempt"
    assert "cancelled by the factory" in caplog.text


async def test_failed_connect_attempt_is_logged_with_the_type_of_the_error(
    sleeps: list[float], caplog: pytest.LogCaptureFixture
) -> None:
    """The text of an error does not always say what kind of error it is."""
    connections = FakeConnections(failures=1)

    manager = meter_connection.ConnectionManager(connections.factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await connections.wait_connected()
    manager.close()
    await ended(loop_task)

    assert sleeps == [1]
    assert [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING] == [
        "Error connecting: ConnectionRefusedError: refused"
    ]


class AbortableTransport(SlowClosingTransport):
    """Transport whose close() fails, but which can be aborted."""

    def __init__(self) -> None:
        super().__init__()
        self.fail_on_close = True
        self.aborted = 0

    def abort(self) -> None:
        self.aborted += 1
        asyncio.get_running_loop().create_task(self._lose_connection())


async def test_a_transport_that_fails_to_close_is_aborted_and_waited_for(
    caplog: pytest.LogCaptureFixture,
) -> None:
    transport = AbortableTransport()
    connected = asyncio.Event()
    manager = meter_connection.ConnectionManager(
        slow_closing_factory(transport, connected)
    )
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.wait_for(connected.wait(), 2)

    manager.close()
    await ended(loop_task)
    waiting = asyncio.create_task(manager.wait_closed())
    await asyncio.sleep(0)
    assert transport.aborted == 1
    assert not waiting.done(), "until the aborted connection is lost"

    transport.release.set()
    await asyncio.wait_for(waiting, 2)
    assert "aborting it" in caplog.text


async def test_a_back_off_strategy_failing_after_a_connect_does_not_leak_the_connection() -> (
    None
):
    class FailingBackOff(meter_connection.ExponentialBackOff):
        def reset(self) -> None:
            raise RuntimeError("reset failed")

    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)
    manager.back_off_connect_error = FailingBackOff()

    with pytest.raises(RuntimeError, match="reset failed"):
        await ended(asyncio.create_task(manager.connect_loop()))

    assert connections.calls == 1
    assert connections.transports[0].closed == 1


async def test_close_twice_ends_the_loop_normally() -> None:
    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await connections.wait_connected()

    manager.close()
    manager.close()  # such as a second Ctrl-C before the loop has run
    await ended(loop_task)

    assert connections.transports[0].closed == 1


async def test_a_factory_that_ignores_the_cancel_of_close_is_not_kept() -> None:
    transport = FakeTransport()
    started = asyncio.Event()

    async def factory() -> Any:
        started.set()
        with contextlib.suppress(asyncio.CancelledError):  # it connects all the same
            await asyncio.Event().wait()
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        protocol.connection_made(transport)  # type: ignore[arg-type]
        return transport, protocol

    async def caller() -> int:
        await manager.connect_loop()
        return asyncio.current_task().cancelling()  # type: ignore[union-attr]

    manager = meter_connection.ConnectionManager(factory)
    caller_task = asyncio.create_task(caller())
    await asyncio.wait_for(started.wait(), 2)

    manager.close()
    assert await ended(caller_task) == 0, (
        "the spent cancel of close() is not left behind"
    )
    assert transport.closed == 1


async def test_a_cancel_from_outside_after_close_is_let_through() -> None:
    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await connections.wait_connected()

    manager.close()
    loop_task.cancel()  # such as Home Assistant stopping while it unloads

    with pytest.raises(asyncio.CancelledError):
        await ended(loop_task)


async def test_close_ends_a_connect_loop_awaited_in_a_task_that_goes_on() -> None:
    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)
    went_on = False

    async def caller() -> None:
        nonlocal went_on
        await manager.connect_loop()
        assert asyncio.current_task().cancelling() == 0  # type: ignore[union-attr]
        await asyncio.sleep(0)  # not cancelled by a cancel left behind
        went_on = True

    caller_task = asyncio.create_task(caller())
    await connections.wait_connected()
    manager.close()
    await ended(caller_task)

    assert went_on


@pytest.mark.parametrize("first", [0, 1])
async def test_wait_closed_waits_for_every_connection_still_closing(first: int) -> None:
    transports = [SlowClosingTransport(), SlowClosingTransport()]
    connected = asyncio.Event()

    async def factory() -> Any:
        return await slow_closing_factory(transports[calls.pop(0)], connected)()

    calls = [0, 1]
    manager = meter_connection.ConnectionManager(factory)
    for _ in transports:  # each loop is cancelled from outside, so it may run again
        loop_task = asyncio.create_task(manager.connect_loop())
        await asyncio.wait_for(connected.wait(), 2)
        connected.clear()
        loop_task.cancel()
        await asyncio.gather(loop_task, return_exceptions=True)

    waiting = asyncio.create_task(manager.wait_closed())
    transports[first].release.set()
    done, _ = await asyncio.wait((waiting,), timeout=0.05)
    assert not done, "the other connection is still closing"

    transports[1 - first].release.set()
    await asyncio.wait_for(waiting, 2)


def in_a_task_cancelled_before(coro: Any) -> asyncio.Task[int]:
    """Run coro in a task that took a cancel before, without uncancel.

    The task returns how many cancels it has left when coro is done.
    """

    async def run() -> int:
        task = asyncio.current_task()
        assert task is not None
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.sleep(0)
        await coro
        return task.cancelling()

    return asyncio.create_task(run())


async def test_close_ends_a_connect_loop_awaited_in_a_task_cancelled_before() -> None:
    connections = FakeConnections()
    manager = meter_connection.ConnectionManager(connections.factory)
    caller = in_a_task_cancelled_before(manager.connect_loop())
    await connections.wait_connected()

    manager.close()

    assert await ended(caller) == 1, "the earlier cancel is left as it was"


async def test_close_by_the_factory_in_a_task_cancelled_before() -> None:
    transport = FakeTransport()
    manager: meter_connection.ConnectionManager

    async def factory() -> Any:
        manager.close()
        protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
        protocol.connection_made(transport)  # type: ignore[arg-type]
        return transport, protocol

    manager = meter_connection.ConnectionManager(factory)

    assert await ended(in_a_task_cancelled_before(manager.connect_loop())) == 1
    assert transport.closed == 1


@pytest.mark.usefixtures("sleeps")
async def test_cancelled_error_raised_by_the_factory_in_a_task_cancelled_before() -> (
    None
):
    connections = FakeConnections()
    calls = 0

    async def factory() -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise asyncio.CancelledError  # not a cancel of the loop
        return await connections.factory()

    manager = meter_connection.ConnectionManager(factory)
    caller = in_a_task_cancelled_before(manager.connect_loop())
    await connections.wait_connected()
    manager.close()

    assert await ended(caller) == 1
    assert calls == 2


async def test_a_cancel_from_outside_after_the_factory_closed_is_let_through() -> None:
    started = asyncio.Event()
    manager: meter_connection.ConnectionManager

    async def factory() -> Any:
        manager.close()  # in the loop's own task: close() does not cancel it
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("not reached")

    manager = meter_connection.ConnectionManager(factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.wait_for(started.wait(), 2)

    loop_task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await ended(loop_task)


async def test_connect_loop_returns_at_once_while_the_closed_loop_ends() -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    async def factory() -> Any:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()  # releasing the port, like serialx
            raise

    manager = meter_connection.ConnectionManager(factory)
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.wait_for(started.wait(), 2)
    manager.close()
    await asyncio.sleep(0)

    try:
        await ended(asyncio.create_task(manager.connect_loop()))
    finally:
        release.set()
        await ended(loop_task)


async def test_wait_closed_waits_for_a_loop_started_again_while_it_waits() -> None:
    transports = [SlowClosingTransport(), SlowClosingTransport()]
    connected = asyncio.Event()

    async def factory() -> Any:
        return await slow_closing_factory(transports[calls.pop(0)], connected)()

    async def run_and_cancel_a_loop() -> None:
        loop_task = asyncio.create_task(manager.connect_loop())
        await asyncio.wait_for(connected.wait(), 2)
        connected.clear()
        loop_task.cancel()
        await asyncio.gather(loop_task, return_exceptions=True)

    calls = [0, 1]
    manager = meter_connection.ConnectionManager(factory)
    await run_and_cancel_a_loop()
    waiting = asyncio.create_task(manager.wait_closed())
    await asyncio.sleep(0)  # waiting for the first connection

    await run_and_cancel_a_loop()
    transports[0].release.set()
    done, _ = await asyncio.wait((waiting,), timeout=0.05)
    assert not done, "the second connection is still closing"

    transports[1].release.set()
    await asyncio.wait_for(waiting, 2)


async def test_a_transport_that_reports_the_loss_from_close_is_closed_once() -> None:
    class ReportingTransport(FakeTransport):
        """Transport that calls connection_lost from close(), the first time."""

        protocol: SmartMeterMessageProtocol

        def close(self) -> None:
            super().close()
            if self.closed == 1:
                self.protocol.connection_lost(None)

    transport = ReportingTransport()
    protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
    protocol.connection_made(transport)  # type: ignore[arg-type]
    transport.protocol = protocol

    protocol.connection_lost(OSError("lost"))  # the protocol then closes the transport

    assert transport.closed == 1
    await asyncio.wait_for(protocol.done, 0.1)


def test_a_subclass_can_set_the_connection_lost_defaults() -> None:
    class PatientManager(ConnectionManager):
        DEFAULT_CONNECTION_LOST_BACK_OFF_THRESHOLD = 60
        DEFAULT_CONNECTION_LOST_BACK_OFF_SLEEP_SEC = 30

    manager = PatientManager(FakeConnections().factory)

    assert manager.connection_lost_back_off_threshold == 60
    assert manager.connection_lost_back_off_sleep_sec == 30


def test_a_subclass_can_set_the_maximum_delay_of_exponential_back_off() -> None:
    class SlowBackOff(ExponentialBackOff):
        DEFAULT_MAX_DELAY_SEC = 300

    back_off = SlowBackOff()
    assert back_off.max_delay == 300

    for _ in range(10):
        back_off.failure()
    assert back_off.current_delay_sec == 300


def given_connection() -> tuple[
    FakeConnections, SlowClosingTransport, SmartMeterMessageProtocol, ConnectionManager
]:
    """Return a manager given a connection opened before it, as a setup that checks the
    port opens it, with the factory of the next connections."""
    connections = FakeConnections()
    transport, protocol = connect(SlowClosingTransport())
    manager = ConnectionManager(connections.factory, connection=(transport, protocol))  # type: ignore[arg-type]
    return connections, transport, protocol, manager


async def test_a_given_connection_is_used_before_the_factory() -> None:
    connections, _, protocol, manager = given_connection()
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.sleep(0)

    assert connections.calls == 0

    # When it is lost, the factory makes the next one
    protocol.connection_lost(None)
    await connections.wait_connected()
    assert connections.calls == 1

    manager.close()
    await ended(loop_task)


async def test_a_given_connection_is_closed_by_close_before_the_loop() -> None:
    connections, transport, _, manager = given_connection()

    manager.close()
    assert transport.closed == 1

    # Waited for until it is lost, as the port is held until then
    waiting = asyncio.create_task(manager.wait_closed())
    await asyncio.sleep(0)
    assert not waiting.done()
    transport.release.set()
    await asyncio.wait_for(waiting, 1)

    await ended(asyncio.create_task(manager.connect_loop()))
    assert connections.calls == 0


async def test_a_given_connection_already_lost_is_replaced() -> None:
    connections, _, protocol, manager = given_connection()
    protocol.connection_lost(None)
    loop_task = asyncio.create_task(manager.connect_loop())

    await connections.wait_connected()
    assert connections.calls == 1

    manager.close()
    await ended(loop_task)


async def test_a_loop_started_again_after_a_cancel_does_not_use_it_again() -> None:
    connections, transport, _, manager = given_connection()
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.sleep(0)
    loop_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await ended(loop_task)
    assert transport.closed == 1

    # Started again while the given connection is still closing
    loop_task = asyncio.create_task(manager.connect_loop())
    await connections.wait_connected()
    assert connections.calls == 1

    # The given connection is still waited for, with the new one
    manager.close()
    await ended(loop_task)
    waiting = asyncio.create_task(manager.wait_closed())
    await asyncio.sleep(0)
    assert not waiting.done()
    connections.protocols[-1].connection_lost(None)
    await asyncio.sleep(0)
    assert not waiting.done()
    transport.release.set()
    await asyncio.wait_for(waiting, 1)


async def test_close_ends_a_loop_that_reads_the_given_connection() -> None:
    connections, transport, _, manager = given_connection()
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.sleep(0)

    manager.close()

    await ended(loop_task)
    assert transport.closed == 1
    assert connections.calls == 0


async def test_losing_the_given_connection_counts_in_the_circuit_breaker(
    sleeps: list[float],
) -> None:
    connections, _, protocol, manager = given_connection()
    loop_task = asyncio.create_task(manager.connect_loop())
    await asyncio.sleep(0)

    # Lost, and the next one soon after: the second loss waits before reconnecting
    protocol.connection_lost(None)
    (await connections.wait_connected()).connection_lost(None)
    await connections.wait_connected()

    assert sleeps == [manager.connection_lost_back_off_sleep_sec]
    manager.close()
    await ended(loop_task)
