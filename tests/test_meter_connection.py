"""Tests for han.meter_connection."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest

from han import meter_connection
from han.dlde import DataReadout, ModeDReader
from han.hdlc import HdlcFrameReader
from han.meter_connection import (
    ConnectionManager,
    ExponentialBackOff,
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
    """Transport with a serial attribute, like serial_asyncio.SerialTransport."""

    serial = "Serial<port='/dev/ttyUSB0'>"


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
            (FakeSerialTransport(), "Serial<port='/dev/ttyUSB0'>"),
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


class TestConnectionManager:
    """ConnectionManager."""

    def test_factory_must_be_coroutine_function(self) -> None:
        with pytest.raises(ValueError, match="awaitable"):
            ConnectionManager(lambda: None)  # type: ignore[arg-type,return-value]

    async def test_close_stops_loop_and_closes_transport(
        self, sleeps: list[float]
    ) -> None:
        connections = FakeConnections()
        manager = ConnectionManager(connections.factory)
        loop_task = asyncio.create_task(manager.connect_loop())

        await connections.wait_connected()
        manager.close()
        await asyncio.wait_for(loop_task, 2)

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
        await asyncio.wait_for(loop_task, 2)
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
        await asyncio.wait_for(loop_task, 2)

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
        await asyncio.wait_for(loop_task, 2)
        assert sleeps == [manager.connection_lost_back_off_sleep_sec]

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
        await asyncio.wait_for(loop_task, 2)

        assert connections.calls == 1

    @pytest.mark.usefixtures("sleeps")
    async def test_loop_can_be_started_again_after_close(self) -> None:
        connections = FakeConnections()
        manager = ConnectionManager(connections.factory)

        for _ in range(2):
            loop_task = asyncio.create_task(manager.connect_loop())
            await connections.wait_connected()
            manager.close()
            await asyncio.wait_for(loop_task, 2)

        assert connections.calls == 2


def pending_try_connect_tasks() -> list[asyncio.Task[Any]]:
    return [
        t
        for t in asyncio.all_tasks()
        if not t.done()
        and getattr(t.get_coro(), "__qualname__", "").endswith("._try_connect")
    ]


@pytest.mark.xfail(
    reason="ConnectionManager leaves its connect task running after close()",
    strict=True,
    raises=AssertionError,
)
@pytest.mark.parametrize("phase", ["connecting", "back-off"])
async def test_connection_manager_close_stops_connect_task(phase: str) -> None:
    calls = 0
    never = asyncio.Event()

    async def factory() -> None:
        nonlocal calls
        calls += 1
        if phase == "back-off" and calls == 1:
            raise ConnectionRefusedError
        await never.wait()  # connection attempt in progress

    manager = meter_connection.ConnectionManager(factory)  # type: ignore[arg-type]
    loop_task = asyncio.create_task(manager.connect_loop())
    for _ in range(100):
        await asyncio.sleep(0)
        if calls == 1 and pending_try_connect_tasks():
            break
    tasks = pending_try_connect_tasks()
    assert len(tasks) == 1, "test setup: expected one connect attempt in progress"

    manager.close()
    await asyncio.wait_for(loop_task, 2)
    await asyncio.sleep(0)

    try:
        assert tasks[0].done()
    finally:
        tasks[0].cancel()
        await asyncio.gather(tasks[0], return_exceptions=True)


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


async def ended(task: asyncio.Task[Any]) -> Any:
    """Wait for a task to end by itself, and return its result.

    Unlike wait_for(), this does not cancel the task on timeout: a ConnectionManager
    that is closed takes a cancel as a normal end, which would hide that it never ended.
    """
    done, _ = await asyncio.wait((task,), timeout=2)
    assert done, "the task did not end"
    return task.result()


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


def other_tasks() -> list[asyncio.Task[Any]]:
    """Return the tasks that are not done, other than the one running the test."""
    return [
        t
        for t in asyncio.all_tasks()
        if not t.done() and t is not asyncio.current_task()
    ]


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="close() does not stop a back-off in progress",
)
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


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="close() does not stop a connect attempt in progress",
)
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


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="cancelling connect_loop leaves its connect attempt running",
)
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


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="each connection leaves a task waiting for close()",
)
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


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="a CancelledError from the factory is retried without back-off",
)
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


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="an error from the back-off strategy after a connect drops the connection unclosed",
)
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


@pytest.mark.xfail(
    strict=True,
    raises=asyncio.InvalidStateError,
    reason="a second connection_lost() raises",
)
async def test_connection_lost_twice_is_harmless() -> None:
    protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
    protocol.connection_made(FakeTransport())  # type: ignore[arg-type]

    protocol.connection_lost(None)
    protocol.connection_lost(OSError("lost again"))

    await asyncio.wait_for(protocol.done, 0.1)


@pytest.mark.xfail(
    strict=True,
    raises=asyncio.InvalidStateError,
    reason="a wait for done that is cancelled cancels done",
)
async def test_a_wait_for_done_that_times_out_does_not_cancel_it() -> None:
    protocol = SmartMeterMessageProtocol(asyncio.Queue(), hdlc_readers())
    protocol.connection_made(FakeTransport())  # type: ignore[arg-type]

    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0):
            await protocol.done
    protocol.connection_lost(None)

    await asyncio.wait_for(protocol.done, 0.1)


@pytest.mark.xfail(
    strict=True,
    raises=asyncio.InvalidStateError,
    reason="connection_lost() closes the transport again when the transport reports the loss from close()",
)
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
