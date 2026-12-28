"""Async meter connection module."""

from __future__ import annotations

import inspect
import logging
import re
from abc import ABCMeta, abstractmethod
from asyncio import (
    BaseTransport,
    CancelledError,
    Event,
    Future,
    Protocol,
    Queue,
    Task,
    current_task,
    ensure_future,
    shield,
    sleep,
    wait,
)
from collections.abc import Awaitable, Callable, Sequence
from time import monotonic
from typing import Any, ClassVar

from han.common import MeterMessageBase, MeterReaderBase

__all__ = [
    "AsyncConnectionFactory",
    "BackOffStrategy",
    "ConnectionManager",
    "ExponentialBackOff",
    "MeterTransportProtocol",
    "SmartMeterBaseProtocol",
    "SmartMeterMessagePayloadProtocol",
    "SmartMeterMessageProtocol",
]


_LOGGER = logging.getLogger(__name__)


class BackOffStrategy(metaclass=ABCMeta):
    """
    Back-off strategy base class.

    Create sub-classes to implement different strategies.
    """

    DEFAULT_MAX_DELAY_SEC: int = 60

    @abstractmethod
    def failure(self) -> None:
        """Call this after a failure."""

    @abstractmethod
    def reset(self) -> None:
        """Call this after success to reset."""

    @property
    @abstractmethod
    def current_delay_sec(self) -> int:
        """Return current back-off delay in seconds."""


class ExponentialBackOff(BackOffStrategy):
    """Exponential back-off strategy."""

    def __init__(self) -> None:
        """Initialize ExponentialBackOff."""
        self._delay: int = 0
        self.max_delay: int = self.DEFAULT_MAX_DELAY_SEC

    def failure(self) -> None:
        """Call this after a failure."""
        self._delay = self._delay * 2
        if self._delay == 0:
            self._delay = 1

    def reset(self) -> None:
        """Call this after success to reset."""
        self._delay = 0

    @property
    def current_delay_sec(self) -> int:
        """Return current back-off delay in seconds."""
        return self._delay if self._delay < self.max_delay else self.max_delay


# The user part of the authority of a URL: user:password@ in scheme://user:password@host.
_URL_USER = re.compile(r"^([a-z][a-z0-9+.-]*://)[^/?#]*@", re.IGNORECASE)


def _is_from_serialx(serial: object) -> bool:
    """Return whether the class of the serial port object, or a base of it, is of serialx."""
    return any(
        cls.__module__.partition(".")[0] == "serialx" for cls in type(serial).__mro__
    )


def _frame_format(serial: object) -> str:
    """Return data bits, parity and stop bits in the short form, like 8E1, or "".

    It is "" unless the serial port object has all three. Those of serialx are enums,
    and those of pyserial plain values.
    """
    bytesize = getattr(serial, "bytesize", None)
    parity = getattr(serial, "parity", None)
    stopbits = getattr(serial, "stopbits", None)
    if not bytesize or not parity or not isinstance(stopbits, (int, float)):
        return ""
    return f"{bytesize}{getattr(parity, 'value', parity)}{float(stopbits):g}"


def _serial_info(serial: object) -> str:
    """Return the port of the serial port object, with what is known of its settings.

    The settings are the baudrate and the frame format: "serial port /dev/ttyUSB0 at
    2400 baud 8E1". The object of serialx has path, and that of pyserial has port. The
    text of the object itself is used when it has neither; that of serialx is only its
    type and address.

    serialx takes secrets, like password, as parameters of the URL. For its objects
    their values and the user part of the URL are replaced by REDACTED. The port of
    pyserial is returned as it is.
    """
    port = getattr(serial, "path", None) or getattr(serial, "port", None)
    if not port:
        return str(serial)
    if _is_from_serialx(serial):
        # The class is of serialx, so serialx is imported and this import cannot fail.
        from serialx import redact_uri  # noqa: PLC0415

        port = _URL_USER.sub(r"\1REDACTED@", redact_uri(str(port)))
    info = f"serial port {port}"
    if baudrate := getattr(serial, "baudrate", None):
        info += f" at {baudrate} baud"
    if frame_format := _frame_format(serial):
        info += f" {frame_format}"
    return info


class SmartMeterBaseProtocol(Protocol, metaclass=ABCMeta):
    """
    Network protocol base class that reads smart meter messages from a stream.

    Sub classes must implement message_received().
    """

    # Total number of this class that has been created.
    # The number is used when initializing trace id for new instances.
    total_instance_counter: ClassVar[int] = 0

    def __init__(
        self,
        reader_candidates: Sequence[MeterReaderBase[Any]],
    ) -> None:
        """
        Initialize SmartMeterProtocol.

        :param reader_candidates: message reader candidates.
        """
        super().__init__()
        self._done: Future[None] = Future()
        self.instance_id: int = SmartMeterBaseProtocol.total_instance_counter
        self._reader_candidates = list(reader_candidates)
        self._selected_reader: MeterReaderBase[Any] | None = None
        self._transport: BaseTransport | None = None
        self._transport_info: str | None = None
        SmartMeterBaseProtocol.total_instance_counter += 1

    @property
    def done(self) -> Awaitable[None]:
        """Return Awaitable that can be used to wait for connection to be lost or closed.

        Cancelling a wait for it does not cancel it for others.
        """
        # A wait that is cancelled cancels the future it awaits, and connection_lost()
        # could then not set it. Each call gives a new shield, so a waiter cancels only
        # its own; once done, shield() gives the inner future itself. The type promises
        # only an Awaitable, as before; it could be Future[None].
        return shield(self._done)

    def _set_transport_info(self) -> None:
        if self._transport:
            if hasattr(self._transport, "serial"):
                self._transport_info = _serial_info(self._transport.serial)
            else:
                peer_name = self._transport.get_extra_info("peername")
                if peer_name:
                    host, port, *_ = peer_name
                    self._transport_info = f"host {host} and port {port}"

            if not self._transport_info:
                self._transport_info = str(self._transport)

    def connection_made(self, transport: BaseTransport) -> None:
        """
        Connect the transport with this protocol instance.

        Called when a connection is made.
        The argument is the transport representing the connection.
        To receive data, wait for data_received() calls.
        When the connection is closed, connection_lost() is called.
        """
        self._transport = transport
        self._set_transport_info()
        _LOGGER.info(
            "%s: Smart meter connected to %s", self._instance_id(), self._transport_info
        )

    def connection_lost(self, exc: Exception | None) -> None:
        """
        Signal that the transport connected to this protocol instance has been lost or closed.

        Called when the connection is lost or closed.
        The argument is an exception object or None (the latter
        meaning a regular EOF is received or the connection was
        aborted or closed).

        This method set the Done property.
        """
        if exc:
            _LOGGER.warning(
                "%s: Connection to %s lost: %s",
                self._instance_id(),
                self._transport_info,
                exc,
            )
        else:
            _LOGGER.debug(
                "%s: Connection to %s closed",
                self._instance_id(),
                self._transport_info,
            )

        # Forget the transport first: closing it may report the loss again, at once.
        if transport := self._transport:
            self._transport = None
            try:
                transport.close()
            except Exception as ex:  # noqa: BLE001 - a failing close must not stop done from being set
                _LOGGER.warning(
                    "%s: Error when closing transport %s for %s connection: %s",
                    self._instance_id(),
                    self._transport_info,
                    "lost" if exc else "closed",
                    ex,
                )

        if not self._done.done():  # a transport may report the loss more than once
            self._done.set_result(None)

    def data_received(self, data: bytes) -> None:
        """Receive data from the transport and put messages(s) on the queue if messages(s) are ready."""
        if self._selected_reader:
            messages = self._selected_reader.read(data)
            for msg in messages:
                self.message_received(msg)
        else:
            for reader in self._reader_candidates:
                messages = reader.read(data)
                for msg in messages:
                    if msg.is_valid:
                        self._selected_reader = reader
                        self._reader_candidates.clear()
                        _LOGGER.info("Reader %s selected.", reader)
                        break
                if self._selected_reader:
                    for msg in messages:
                        self.message_received(msg)
                    break

    @abstractmethod
    def message_received(self, message: MeterMessageBase) -> None:
        """Message is received from the transport."""

    def eof_received(self) -> bool:
        """
        Return False to close the transport.

        Called when the other end signals it won't send any more data.
        """
        _LOGGER.debug(
            "%s: eof_received - the other end (%s) signaled it won't send any more data. Close transport",
            self._instance_id(),
            self._transport_info,
        )

        # return false to close transport.
        return False

    def _instance_id(self) -> str:
        return f"{self.__class__.__name__}[{self.instance_id}]"


class SmartMeterMessageProtocol(SmartMeterBaseProtocol):
    """
    Network protocol that reads smart meter messages from a stream and forwards them to a queue.

    When the user wants to request a transport to use with this protocol,
    they pass a SmartMeterMessageProtocol factory to a utility function (e.g.,
    EventLoop.create_connection(), or create_serial_connection() of serialx or
    pyserial-asyncio).

    Example:
        await serialx.create_serial_connection(loop, lambda: SmartMeterMessageProtocol(queue, [ModeDReader()]), url="/dev/tty01", baudrate=115200)
    """

    def __init__(
        self,
        destination_queue: Queue[MeterMessageBase],
        reader_candidates: Sequence[MeterReaderBase[Any]],
    ) -> None:
        """
        Initialize SmartMeterMessageProtocol.

        :param destination_queue: destination queue for received messages.
        :param reader_candidates: message reader candidates.
        """
        super().__init__(reader_candidates)
        self.queue: Queue[MeterMessageBase] = destination_queue

    def message_received(self, message: MeterMessageBase) -> None:
        """Received message is passed on to the queue."""
        self.queue.put_nowait(message)


class SmartMeterMessagePayloadProtocol(SmartMeterBaseProtocol):
    """
    Network protocol that reads smart meter messages from a stream and forwards their payload to a queue.

    When the user wants to request a transport to use with this protocol,
    they pass a SmartMeterMessagePayloadProtocol factory to a utility function (e.g.,
    EventLoop.create_connection(), or create_serial_connection() of serialx or
    pyserial-asyncio).

    Example:
        await serialx.create_serial_connection(loop, lambda: SmartMeterMessagePayloadProtocol(queue, [ModeDReader()]), url="/dev/tty01", baudrate=115200)
    """

    def __init__(
        self,
        destination_queue: Queue[bytes],
        reader_candidates: Sequence[MeterReaderBase[Any]],
    ) -> None:
        """
        Initialize SmartMeterMessagePayloadProtocol.

        :param destination_queue: destination queue for received messages payloads.
        :param reader_candidates: message reader candidates.
        """
        super().__init__(reader_candidates)
        self.queue: Queue[bytes] = destination_queue

    def message_received(self, message: MeterMessageBase) -> None:
        """
        Message is received and its payload is passed on to the queue.

        Only payload from non empty payloads of valid messages (check sum etc.) is passed on
        """
        payload = message.payload
        if message.is_valid:
            if payload is not None and len(payload) > 0:
                self.queue.put_nowait(payload)
            else:
                _LOGGER.debug("Got empty message.")
        elif _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug(
                "Got invalid message: %s",
                message.as_bytes.hex() if message.as_bytes else "<empty>",
            )


MeterTransportProtocol = tuple[BaseTransport, SmartMeterBaseProtocol]

AsyncConnectionFactory = Callable[[], Awaitable[MeterTransportProtocol]]


class ConnectionManager:
    """
    Maintain connection and reconnect if connection is lost.

    Reconnecting uses a back-off retry strategy, and has a simple circuit breaker for connection lost.
    """

    # How the loop ends, in short:
    # - close() is synchronous, like asyncio.Server.close(), so that a signal handler
    #   or a synchronous unload can call it; wait_closed() waits for the result.
    # - close() cancels the task running connect_loop() and sets _cancelled_by_close.
    #   The loop then takes that cancel back with Task.uncancel() (since Python 3.11),
    #   counted from the cancels the task had when the loop started, as
    #   asyncio.timeout() counts them. Any other cancel is let through.
    # - _try_connect() uses Task.cancelling() to tell a cancel of the task from a
    #   CancelledError the factory raises of its own.
    # - The loop also checks _closed after each attempt, for a factory that does not
    #   let the cancel through, or that calls close() itself.

    DEFAULT_CONNECTION_LOST_BACK_OFF_THRESHOLD: int = 5
    DEFAULT_CONNECTION_LOST_BACK_OFF_SLEEP_SEC: int = 5

    def __init__(
        self,
        connection_factory: AsyncConnectionFactory,
        *,
        connection: MeterTransportProtocol | None = None,
    ) -> None:
        """
        Initialize class.

        :param connection_factory: A coroutine function that returns a Transport and SmartMeterProtocol tuple.
        :param connection: A connection already open, as the factory returns it, such
            as one a setup opened to check the port. The manager takes it over: the
            first connect_loop() uses it, and calls the factory when it is lost (which
            counts as a lost connection). close() closes it also when the loop has not
            run, and so does a loop cancelled from outside once it runs; a loop started
            again does not use it.
        """
        if not inspect.iscoroutinefunction(connection_factory):
            raise ValueError(
                "The connection factory must be a coroutine function, as checked by "
                "inspect.iscoroutinefunction, such as an async def function or a functools.partial "
                "of one. A function or callable object that returns an awaitable is not enough."
            )

        self._connection_factory: AsyncConnectionFactory = connection_factory
        self._connection: MeterTransportProtocol | None = connection

        # Set by close(), for good: a closed manager does not connect again. And whether
        # close() cancelled the loop's task to end it; it does not when the factory
        # calls it, in that task.
        self._closed: bool = False
        self._cancelled_by_close: bool = False

        # The task running connect_loop(), which close() cancels, and how many cancels
        # it had when the loop started (as asyncio.timeout() counts them).
        self._loop_task: Task[None] | None = None
        self._cancels_before: int = 0

        # For wait_closed(): set while connect_loop() is not running (not the task's
        # end: a caller may await connect_loop() in a task that goes on), and the done
        # futures of the connections closed and not yet lost.
        self._loop_done: Event = Event()
        self._loop_done.set()
        self._closing: list[Future[None]] = []

        self.back_off_connect_error: BackOffStrategy = ExponentialBackOff()

        self.connection_lost_back_off_threshold: int = (
            self.DEFAULT_CONNECTION_LOST_BACK_OFF_THRESHOLD
        )
        self.connection_lost_back_off_sleep_sec: int = (
            self.DEFAULT_CONNECTION_LOST_BACK_OFF_SLEEP_SEC
        )
        self._connection_lost_last_time: float | None = None
        self._connection_lost_sleep_before_reconnect: bool = False

    def close(self) -> None:
        """Close the connection, if any, and stop connecting, for good.

        A connect attempt in progress is cancelled, and an error from the transport
        when closing is logged, not raised. The connection may still be open when this
        returns; await wait_closed() to know when it is closed. A closed manager does
        not connect again: once the loop has ended, connect_loop() returns at once.
        Calling close() again does nothing.
        """
        if self._closed:
            return  # a second cancel would get through connect_loop()
        self._closed = True

        # Called by the factory, in the loop's own task, close() does not cancel: the
        # loop sees _closed when the factory returns. A factory that returns without
        # awaiting again would leave the cancel pending, and on Python 3.12 uncancel()
        # does not take a pending cancel back, so the task would end cancelled. From
        # 3.13 uncancel() takes it back, but only when no other cancels are left
        # (Task.uncancel() in asyncio/tasks.py). So when 3.12 is dropped, close() could
        # cancel always, if connect_loop() also handles a task that had cancels when
        # it started.
        if self._loop_task is not None and self._loop_task is not current_task():
            self._loop_task.cancel()
            self._cancelled_by_close = True
        self._close_connection()

    async def wait_closed(self) -> None:
        """Wait until connect_loop() has ended and the connections closed are lost.

        A connection that could neither be closed nor aborted (which is logged) is not
        waited for. A lock on a serial port is held until its transport has closed it, which
        happens after close() returns; a new connection to the same port should wait
        for this. It returns at once if connect_loop() is not running and no connection
        is closing.

        It waits until the transport reports the connection lost, so a caller that
        must not wait without end should use asyncio.timeout(). Awaited in the task
        running connect_loop(), such as from the factory, it would wait for itself.
        """
        # Look again after each wait: a loop cancelled from outside may have been
        # started again meanwhile, and closed more connections.
        while True:
            await self._loop_done.wait()
            if not (pending := [done for done in self._closing if not done.done()]):
                return

            # wait() leaves the futures alone if this is cancelled. Awaiting would
            # cancel them, and a later wait_closed() would then not wait for them.
            await wait(pending)

    async def connect_loop(self) -> None:
        """
        Connect to meter using connection factory (after the connection given, if any), and keep reconnecting if connection is lost.

        close() ends the loop: it returns normally and closes its connection. Cancelled
        otherwise, it closes its connection and lets the cancellation through. It
        returns at once if the manager is closed, and raises RuntimeError if it is
        already running. An error from the back-off strategy ends it with that error.

        The cancels its task has when it starts are not its own; they are counted as
        asyncio.timeout() counts them. A cancel requested before, and not yet
        delivered, is therefore taken as such an old one: delivered in the factory, it
        is then taken as a CancelledError the factory raised, a failed attempt.
        """
        if self._closed:
            _LOGGER.debug("Connection manager is closed, not connecting")
            return
        if self._loop_task is not None:
            msg = "connect_loop() is already running"
            raise RuntimeError(msg)

        task = self._loop_task = current_task()
        self._cancels_before = task.cancelling() if task is not None else 0
        self._loop_done.clear()
        try:
            while True:
                # A connection given to the manager is used before the factory is called
                if self._connection is None:
                    await self._try_connect()
                if self._closed:
                    # close() was called by the factory, or the factory went on after
                    # the cancel of close(); if close() cancelled, that cancel is spent.
                    if task is not None and self._cancelled_by_close:
                        task.uncancel()
                    return
                if self._connection is not None:
                    _, protocol = self._connection
                    await protocol.done
                    _LOGGER.warning("Connection lost")
                    self._update_connection_lost_circuit_breaker()
                    self._connection = None
        except CancelledError:
            # close() cancels this task to end it; that is a normal end.
            if (
                not self._cancelled_by_close
                or task is None
                or task.uncancel() > self._cancels_before
            ):
                raise
        finally:
            self._close_connection()
            self._loop_task = None
            self._loop_done.set()
            _LOGGER.info("Connect loop done")

    def _close_connection(self) -> None:
        if self._connection is not None:
            _LOGGER.info("Close connection")
            (transport, protocol), self._connection = self._connection, None
            if self._close_transport(transport):
                # More than one only if a loop cancelled from outside is started again
                # before its connection is lost; those lost are dropped here.
                self._closing = [done for done in self._closing if not done.done()]

                # done is a future already; ensure_future() gives it the type wait()
                # takes, for the type checker, and does nothing else.
                self._closing.append(ensure_future(protocol.done))

    @staticmethod
    def _close_transport(transport: BaseTransport) -> bool:
        """Close the transport, or abort it if closing fails.

        Return whether either did, that is whether the connection can be expected to be
        reported lost. If not, it is not waited for.
        """
        try:
            transport.close()
        except Exception as ex:  # a failing close must not stop the cleanup
            _LOGGER.warning(
                "Error closing the connection, aborting it: %s", ex, exc_info=True
            )
        else:
            return True

        # BaseTransport has no abort(), but asyncio's Transport and DatagramTransport,
        # pyserial-asyncio and serialx have.
        abort = getattr(transport, "abort", None)
        if abort is None:
            _LOGGER.error("The connection cannot be aborted, it may still be open")
            return False
        try:
            abort()
        except Exception:
            _LOGGER.exception("Error aborting the connection, it may still be open")
            return False
        return True

    def _update_connection_lost_circuit_breaker(self) -> None:
        # A monotonic clock: the wall clock may jump, such as when NTP sets it.
        now = monotonic()
        if self._connection_lost_last_time is not None:
            self._connection_lost_sleep_before_reconnect = (
                now - self._connection_lost_last_time
                < self.connection_lost_back_off_threshold
            )
        self._connection_lost_last_time = now

    def _get_back_off_time(self) -> int:
        sleep_time = 0
        current_connect_error_delay = self.back_off_connect_error.current_delay_sec
        if (
            current_connect_error_delay > 0
            or self._connection_lost_sleep_before_reconnect
        ):
            reconnect_sleep = (
                self.connection_lost_back_off_sleep_sec
                if self._connection_lost_sleep_before_reconnect
                else 0
            )
            sleep_time = max(current_connect_error_delay, reconnect_sleep)

            _LOGGER.info(
                "Back-off for %d sec before reconnecting",
                sleep_time,
            )
        return sleep_time

    async def _try_connect(self) -> None:
        # A cancel in the back-off sleep is always a cancel of this task, so the sleep
        # is outside the try: only the factory can raise a CancelledError of its own.
        sleep_time = self._get_back_off_time()
        if sleep_time > 0:
            await sleep(sleep_time)
        try:
            _LOGGER.debug("Try to connect")
            self._connection = await self._connection_factory()
        except CancelledError:
            # A cancel of this task counts in cancelling(); one the factory raises, such
            # as when a future it awaits is cancelled by someone else, does not.
            task = current_task()
            if task is not None and task.cancelling() > self._cancels_before:
                raise  # this task is cancelled

            # The factory raised it of its own: a failed attempt like any other.
            self._failed_attempt("Connect attempt cancelled by the factory")
        except Exception as ex:  # noqa: BLE001 - keep the connection loop alive
            self._failed_attempt("Error connecting: %s: %s", type(ex).__name__, ex)
        else:
            self.back_off_connect_error.reset()

    def _failed_attempt(self, message: str, *args: object) -> None:
        self._connection = None
        self.back_off_connect_error.failure()
        _LOGGER.warning(message, *args)
