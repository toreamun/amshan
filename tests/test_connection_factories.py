"""Tests for the TCP and serial connection factories."""

from __future__ import annotations

import asyncio
import errno
import linecache
import logging
import os
import socket
import sys
import tomllib
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass
from importlib import import_module, reload
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from packaging.requirements import Requirement

from han import serial_connection_factory, tcp_connection_factory
from han.meter_connection import (
    SmartMeterMessagePayloadProtocol,
    SmartMeterMessageProtocol,
)
from tests import frames

if TYPE_CHECKING:
    from types import ModuleType

INFORMATION = frames.data_notification(
    frames.aidon_list(
        frames.aidon_register("1.0.1.7.0.255", frames.double_long_unsigned(500), 0, 27)
    )
)
FRAME = frames.hdlc_frame(INFORMATION)
READOUT = frames.p1_readout("ABC5TEST", ["1-0:1.7.0(00.500*kW)"])


@pytest.fixture
async def meter_server() -> AsyncIterator[tuple[str, int, list[bytes]]]:
    """Local TCP server that sends the queued data to each client.

    The connection is kept open until the client closes it.
    """
    to_send: list[bytes] = []
    handlers: list[asyncio.Task[None]] = []

    async def handle(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        handlers.append(asyncio.current_task())  # type: ignore[arg-type]
        try:
            for data in to_send:
                writer.write(data)
            await writer.drain()
            await reader.read()  # wait until the client closes
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    host, port = server.sockets[0].getsockname()[:2]
    async with server:
        yield host, port, to_send
        await asyncio.wait_for(asyncio.gather(*handlers), 2)


async def _get(queue: asyncio.Queue[Any]) -> Any:
    return await asyncio.wait_for(queue.get(), 2)


@pytest.mark.parametrize("data", [FRAME, READOUT], ids=["hdlc", "p1"])
async def test_tcp_message_connection_with_default_readers(
    meter_server: tuple[str, int, list[bytes]], data: bytes
) -> None:
    host, port, to_send = meter_server
    to_send.append(data)
    queue: asyncio.Queue[Any] = asyncio.Queue()

    transport, protocol = await tcp_connection_factory.create_tcp_message_connection(
        queue, host=host, port=port
    )
    try:
        assert isinstance(protocol, SmartMeterMessageProtocol)
        message = await _get(queue)
        assert message.is_valid
        assert message.as_bytes.strip(b"~") in data
    finally:
        transport.close()


async def test_tcp_payload_connection(
    meter_server: tuple[str, int, list[bytes]],
) -> None:
    host, port, to_send = meter_server
    to_send.append(FRAME)
    queue: asyncio.Queue[bytes] = asyncio.Queue()

    (
        transport,
        protocol,
    ) = await tcp_connection_factory.create_tcp_message_payload_connection(
        queue, host=host, port=port
    )
    try:
        assert isinstance(protocol, SmartMeterMessagePayloadProtocol)
        assert await _get(queue) == INFORMATION
    finally:
        transport.close()


async def test_tcp_connection_refused() -> None:
    # Keep the port bound but not listening, so no other process can take it.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

        with pytest.raises(OSError):
            await tcp_connection_factory.create_tcp_message_connection(
                asyncio.Queue(), host="127.0.0.1", port=port
            )


# The packages that give serial transports, and the module of each.
SERIAL_MODULES = {"serialx": "serialx", "pyserial-asyncio": "serial_asyncio"}

SERIAL_FACTORIES = [
    serial_connection_factory.create_serial_message_connection,
    serial_connection_factory.create_serial_message_payload_connection,
]


def use_serial_package(monkeypatch: pytest.MonkeyPatch, package: str) -> ModuleType:
    """Let the serial factories use package, as when no other is installed.

    Returns the module of the package. The test is skipped when the package is not
    installed.
    """
    module: ModuleType = pytest.importorskip(SERIAL_MODULES[package])
    is_serialx = package == "serialx"
    monkeypatch.setattr(
        serial_connection_factory, "_serialx", module if is_serialx else None
    )
    monkeypatch.setattr(
        serial_connection_factory, "_serial_asyncio", None if is_serialx else module
    )
    return module


@pytest.fixture(params=list(SERIAL_MODULES))
def serial_package(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> str:
    """Run the test with each serial package as the only one installed."""
    package: str = request.param
    use_serial_package(monkeypatch, package)
    return package


@pytest.fixture
def serialx_only(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Let serialx be the only serial package, and return its module."""
    return use_serial_package(monkeypatch, "serialx")


@pytest.fixture
def pyserial_asyncio_only(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Let pyserial-asyncio be the only serial package, and return its module."""
    return use_serial_package(monkeypatch, "pyserial-asyncio")


class FakeSerialPackages:
    """Fake create_serial_connection() of the serial packages that can be imported."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[dict[str, Any]] = []
        for package, module_name in SERIAL_MODULES.items():
            try:
                module = import_module(module_name)
            except ImportError:
                continue
            monkeypatch.setattr(
                module, "create_serial_connection", self._fake_create(package)
            )

    def _fake_create(self, package: str) -> Any:
        async def fake_create(
            loop: Any, protocol_factory: Any, *args: Any, **kwargs: Any
        ) -> Any:
            protocol = protocol_factory()
            self.calls.append(
                {
                    "package": package,
                    "loop": loop,
                    "protocol": protocol,
                    "args": args,
                    "kwargs": kwargs,
                }
            )
            return "transport", protocol

        return fake_create


@pytest.fixture
def fake_serial_packages(monkeypatch: pytest.MonkeyPatch) -> FakeSerialPackages:
    return FakeSerialPackages(monkeypatch)


@pytest.mark.parametrize("factory", SERIAL_FACTORIES)
async def test_serialx_is_used_when_both_packages_are_installed(
    fake_serial_packages: FakeSerialPackages,
    caplog: pytest.LogCaptureFixture,
    factory: Any,
) -> None:
    pytest.importorskip("serialx")
    pytest.importorskip("serial_asyncio")
    caplog.set_level(logging.DEBUG, logger="han.serial_connection_factory")

    await factory(asyncio.Queue(), url="/dev/ttyUSB0", baudrate=2400)

    assert [call["package"] for call in fake_serial_packages.calls] == ["serialx"]
    assert caplog.records == []  # the package is logged once, at import


@pytest.mark.parametrize("factory", SERIAL_FACTORIES)
@pytest.mark.usefixtures("pyserial_asyncio_only")
async def test_pyserial_asyncio_is_used_when_serialx_is_not_installed(
    fake_serial_packages: FakeSerialPackages, factory: Any
) -> None:
    await factory(asyncio.Queue(), url="/dev/ttyUSB0", baudrate=2400)

    assert [call["package"] for call in fake_serial_packages.calls] == [
        "pyserial-asyncio"
    ]


@pytest.fixture
def import_factory_module(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Callable[[], ModuleType]]:
    """Return a function that imports the serial factory module again.

    The module chooses the serial package when it is imported. After the test it is
    imported once more, with the packages that are installed.

    reload() runs the module again in the namespace it has. The factories that this
    file got before are then other objects than those of the module, but they read the
    same globals and so use the package that the last import chose. A test must not
    compare the factories by identity, or patch them in the module.
    """
    yield lambda: reload(serial_connection_factory)
    monkeypatch.undo()  # the test may have hidden or broken a package
    reload(serial_connection_factory)


def _hide(monkeypatch: pytest.MonkeyPatch, *module_names: str) -> None:
    """Let import of the modules fail as when they are not installed."""
    for module_name in module_names:
        monkeypatch.setitem(sys.modules, module_name, None)


def _break(monkeypatch: pytest.MonkeyPatch, module_name: str, missing: str) -> None:
    """Let import of the module fail as when it is installed without missing."""

    class Finder:
        @staticmethod
        def find_spec(name: str, *_: object) -> None:
            if name == module_name:
                msg = f"No module named {missing!r}"
                raise ModuleNotFoundError(msg, name=missing)

    monkeypatch.delitem(sys.modules, module_name, raising=False)
    monkeypatch.setattr(sys, "meta_path", [Finder, *sys.meta_path])


def _import_log(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == "han.serial_connection_factory"
    ]


@pytest.mark.parametrize("factory_name", [f.__name__ for f in SERIAL_FACTORIES])
async def test_module_is_imported_without_a_serial_package_and_factory_gives_import_error(
    monkeypatch: pytest.MonkeyPatch,
    import_factory_module: Callable[[], ModuleType],
    caplog: pytest.LogCaptureFixture,
    factory_name: str,
) -> None:
    """The ImportError of a factory names the extras that give a serial package."""
    _hide(monkeypatch, *SERIAL_MODULES.values())
    caplog.set_level(logging.DEBUG, logger="han.serial_connection_factory")

    module = import_factory_module()

    assert _import_log(caplog) == ["No serial package is installed"]
    with pytest.raises(ImportError) as raised:
        await getattr(module, factory_name)(
            asyncio.Queue(), url="/dev/ttyUSB0", baudrate=2400
        )
    assert "amshan[serialx]" in str(raised.value)
    assert "amshan[serial]" in str(raised.value)
    assert f"{factory_name}()" in str(raised.value)
    # Installing a package while the program runs does not help.
    assert "restart" in str(raised.value)


async def test_module_imported_without_serialx_uses_pyserial_asyncio(
    monkeypatch: pytest.MonkeyPatch,
    import_factory_module: Callable[[], ModuleType],
    fake_serial_packages: FakeSerialPackages,
    caplog: pytest.LogCaptureFixture,
) -> None:
    pytest.importorskip("serial_asyncio")
    _hide(monkeypatch, "serialx")
    caplog.set_level(logging.DEBUG, logger="han.serial_connection_factory")

    module = import_factory_module()
    await module.create_serial_message_connection(asyncio.Queue(), url="/dev/ttyUSB0")

    assert [call["package"] for call in fake_serial_packages.calls] == [
        "pyserial-asyncio"
    ]
    # Logged once, at import, and not for each connection.
    assert _import_log(caplog) == ["Serial connections are made with pyserial-asyncio"]


def test_module_imported_with_serialx_does_not_import_pyserial_asyncio(
    monkeypatch: pytest.MonkeyPatch,
    import_factory_module: Callable[[], ModuleType],
    caplog: pytest.LogCaptureFixture,
) -> None:
    pytest.importorskip("serialx")
    monkeypatch.delitem(sys.modules, "serial_asyncio", raising=False)
    caplog.set_level(logging.DEBUG, logger="han.serial_connection_factory")

    import_factory_module()

    assert "serial_asyncio" not in sys.modules
    assert _import_log(caplog) == ["Serial connections are made with serialx"]


def test_serialx_that_cannot_be_imported_is_not_taken_as_not_installed(
    monkeypatch: pytest.MonkeyPatch,
    import_factory_module: Callable[[], ModuleType],
) -> None:
    """An installed serialx that lacks one of its own dependencies is an error.

    pyserial-asyncio is not used in its place.
    """
    _break(monkeypatch, "serialx", missing="a_dependency")

    with pytest.raises(ModuleNotFoundError) as raised:
        import_factory_module()

    assert raised.value.name == "a_dependency"
    [note] = raised.value.__notes__
    assert "serialx is installed" in note
    assert "han.serial_connection_factory" in note


def test_pyserial_asyncio_that_cannot_be_imported_is_not_taken_as_not_installed(
    monkeypatch: pytest.MonkeyPatch,
    import_factory_module: Callable[[], ModuleType],
) -> None:
    """An installed pyserial-asyncio without pyserial is an error.

    It is not taken as no serial package installed.
    """
    _hide(monkeypatch, "serialx")
    _break(monkeypatch, "serial_asyncio", missing="serial")

    with pytest.raises(ModuleNotFoundError) as raised:
        import_factory_module()

    assert raised.value.name == "serial"
    [note] = raised.value.__notes__
    assert "pyserial-asyncio is installed" in note
    assert "han.serial_connection_factory" in note


@pytest.mark.parametrize("factory", SERIAL_FACTORIES)
@pytest.mark.usefixtures("serialx_only")
async def test_serialx_gets_baudrate_9600_when_none_is_given(
    fake_serial_packages: FakeSerialPackages, factory: Any
) -> None:
    """serialx requires a baudrate; 9600 is the default of pyserial.

    A baudrate given is passed on as it is, also None.
    """
    await factory(asyncio.Queue(), url="/dev/ttyUSB0")
    await factory(asyncio.Queue(), url="/dev/ttyUSB0", baudrate=2400)
    await factory(asyncio.Queue(), url="/dev/ttyUSB0", baudrate=None)

    assert [call["kwargs"] for call in fake_serial_packages.calls] == [
        {"url": "/dev/ttyUSB0", "baudrate": 9600},
        {"url": "/dev/ttyUSB0", "baudrate": 2400},
        {"url": "/dev/ttyUSB0", "baudrate": None},
    ]
    assert [call["args"] for call in fake_serial_packages.calls] == [(), (), ()]


@pytest.mark.parametrize("factory", SERIAL_FACTORIES)
@pytest.mark.usefixtures("pyserial_asyncio_only")
async def test_pyserial_asyncio_gets_the_settings_as_given(
    fake_serial_packages: FakeSerialPackages, factory: Any
) -> None:
    await factory(asyncio.Queue(), url="/dev/ttyUSB0")

    assert [call["kwargs"] for call in fake_serial_packages.calls] == [
        {"url": "/dev/ttyUSB0"}
    ]


@pytest.mark.parametrize("factory", SERIAL_FACTORIES)
@pytest.mark.parametrize(
    ("by_position", "keywords"),
    [
        (("/dev/ttyUSB0",), {"baudrate": 2400}),
        (("/dev/ttyUSB0", 2400), {}),
    ],
    ids=["url", "url-and-baudrate"],
)
@pytest.mark.usefixtures("serialx_only")
async def test_serialx_takes_transport_settings_as_keywords_only(
    fake_serial_packages: FakeSerialPackages,
    recwarn: pytest.WarningsRecorder,
    factory: Any,
    by_position: tuple[Any, ...],
    keywords: dict[str, Any],
) -> None:
    """Settings by position are rejected: serialx has another order than pyserial."""
    with pytest.raises(TypeError, match="by position") as raised:
        await factory(asyncio.Queue(), None, None, *by_position, **keywords)

    assert f"{factory.__name__}()" in str(raised.value)
    assert "keywords" in str(raised.value)
    assert fake_serial_packages.calls == []
    assert [str(w.message) for w in recwarn] == []


@pytest.mark.parametrize(
    ("factory", "protocol_type", "expected"),
    [
        (
            serial_connection_factory.create_serial_message_connection,
            SmartMeterMessageProtocol,
            None,
        ),
        (
            serial_connection_factory.create_serial_message_payload_connection,
            SmartMeterMessagePayloadProtocol,
            INFORMATION,
        ),
    ],
    ids=["message", "payload"],
)
@pytest.mark.usefixtures("serial_package")
async def test_serial_connection_over_socket_url(
    meter_server: tuple[str, int, list[bytes]],
    caplog: pytest.LogCaptureFixture,
    factory: Any,
    protocol_type: type,
    expected: bytes | None,
) -> None:
    """Serial factories pass url and settings on to the serial transport."""
    host, port, to_send = meter_server
    to_send.append(FRAME)
    queue: asyncio.Queue[Any] = asyncio.Queue()
    caplog.set_level(logging.INFO, logger="han.meter_connection")

    transport, protocol = await factory(
        queue, url=f"socket://{host}:{port}", baudrate=2400
    )
    try:
        assert isinstance(protocol, protocol_type)
        assert transport.serial.baudrate == 2400
        received = await _get(queue)
        if expected is None:
            assert received.is_valid
        else:
            assert received == expected
        assert (
            f"connected to serial port socket://{host}:{port} at 2400 baud"
            in caplog.text
        )
    finally:
        transport.close()


@pytest.mark.usefixtures("serial_package")
async def test_serial_connection_without_baudrate_has_9600(
    meter_server: tuple[str, int, list[bytes]],
) -> None:
    host, port, to_send = meter_server
    to_send.append(FRAME)
    queue: asyncio.Queue[Any] = asyncio.Queue()

    transport: Any
    transport, _ = await serial_connection_factory.create_serial_message_connection(
        queue, url=f"socket://{host}:{port}"
    )
    try:
        assert transport.serial.baudrate == 9600
        assert (await _get(queue)).is_valid
    finally:
        transport.close()


@pytest.mark.usefixtures("serial_package")
async def test_serial_connection_reads_p1_with_default_readers(
    meter_server: tuple[str, int, list[bytes]],
) -> None:
    host, port, to_send = meter_server
    to_send.append(READOUT)
    queue: asyncio.Queue[Any] = asyncio.Queue()

    transport, _ = await serial_connection_factory.create_serial_message_connection(
        queue, url=f"socket://{host}:{port}", baudrate=115200
    )
    try:
        message = await _get(queue)
        assert message.is_valid
        assert message.as_bytes in READOUT
    finally:
        transport.close()


@pytest.mark.usefixtures("serial_package")
async def test_serial_connection_uses_given_readers(
    fake_serial_packages: FakeSerialPackages,
) -> None:
    """Explicit readers are passed to the protocol, and the settings to the transport."""
    readers: list[Any] = [object()]

    await serial_connection_factory.create_serial_message_connection(
        asyncio.Queue(), readers=readers, url="/dev/ttyUSB0", baudrate=2400, parity="E"
    )

    [call] = fake_serial_packages.calls
    assert call["loop"] is asyncio.get_running_loop()
    assert call["protocol"]._reader_candidates == readers
    assert call["args"] == ()
    assert call["kwargs"] == {"url": "/dev/ttyUSB0", "baudrate": 2400, "parity": "E"}


@pytest.mark.usefixtures("pyserial_asyncio_only")
async def test_pyserial_asyncio_connection_with_loop_and_settings_by_position(
    fake_serial_packages: FakeSerialPackages,
) -> None:
    """The old form still works with pyserial-asyncio until 3.0."""
    readers: list[Any] = [object()]
    loop = asyncio.get_running_loop()

    with pytest.warns(DeprecationWarning):
        await serial_connection_factory.create_serial_message_connection(
            asyncio.Queue(),
            loop,
            readers,
            "/dev/ttyUSB0",
            baudrate=2400,
        )

    [call] = fake_serial_packages.calls
    assert call["loop"] is loop
    assert call["protocol"]._reader_candidates == readers
    assert call["args"] == ("/dev/ttyUSB0",)
    assert call["kwargs"] == {"baudrate": 2400}


# A valid frame where the last FCS octet is 0x7D (HDLC control escape).
FRAME_FCS_7D = frames.aidon_frame_with_last_octet(0x7D)


async def test_tcp_factory_keeps_valid_frame_ending_with_control_escape(
    meter_server: tuple[str, int, list[bytes]],
) -> None:
    host, port, to_send = meter_server
    to_send.extend([FRAME_FCS_7D, FRAME])
    queue: asyncio.Queue[Any] = asyncio.Queue()

    transport, _ = await tcp_connection_factory.create_tcp_message_connection(
        queue, host=host, port=port
    )
    try:
        first = await _get(queue)
        assert first.is_valid
        assert first.as_bytes == FRAME_FCS_7D[1:-1]
    finally:
        transport.close()


@pytest.mark.usefixtures("serial_package")
async def test_serial_factory_keeps_valid_frame_ending_with_control_escape(
    meter_server: tuple[str, int, list[bytes]],
) -> None:
    host, port, to_send = meter_server
    to_send.extend([FRAME_FCS_7D, FRAME])
    queue: asyncio.Queue[Any] = asyncio.Queue()

    transport, _ = await serial_connection_factory.create_serial_message_connection(
        queue, url=f"socket://{host}:{port}", baudrate=2400
    )
    try:
        first = await _get(queue)
        assert first.is_valid
        assert first.as_bytes == FRAME_FCS_7D[1:-1]
    finally:
        transport.close()


@dataclass(frozen=True)
class FactoryCase:
    """A connection factory, and for a serial factory the serial package it uses."""

    create: Any
    serial_package: str | None = None

    @property
    def added_settings(self) -> dict[str, Any]:
        """Transport settings the factory adds to the ones it is given."""
        return {"baudrate": 9600} if self.serial_package == "serialx" else {}

    def __str__(self) -> str:
        name: str = self.create.__name__
        return f"{name}-{self.serial_package}" if self.serial_package else name


FACTORY_CASES = [
    FactoryCase(tcp_connection_factory.create_tcp_message_connection),
    FactoryCase(tcp_connection_factory.create_tcp_message_payload_connection),
    *(
        FactoryCase(factory, package)
        for factory in SERIAL_FACTORIES
        for package in SERIAL_MODULES
    ),
]


class RecordingLoop:
    """Loop that records the connection a factory makes."""

    def __init__(self) -> None:
        self.connections: list[tuple[Any, ...]] = []

    async def create_connection(
        self, protocol_factory: Any, *args: Any, **kwargs: Any
    ) -> Any:
        self.connections.append((args, kwargs))
        return "transport", protocol_factory()


@pytest.fixture
def running_loop(monkeypatch: pytest.MonkeyPatch) -> RecordingLoop:
    """Let the factories find a recording loop as the running loop.

    create_serial_connection() of the serial packages is replaced by a fake that
    connects with the loop it is given, so that serial and TCP factories are recorded
    alike.
    """
    loop = RecordingLoop()
    monkeypatch.setattr("han._deprecation.get_running_loop", lambda: loop)

    async def fake_create(
        loop: Any, protocol_factory: Any, *args: Any, **kwargs: Any
    ) -> Any:
        return await loop.create_connection(protocol_factory, *args, **kwargs)

    for module_name in SERIAL_MODULES.values():
        try:
            module = import_module(module_name)
        except ImportError:
            continue
        monkeypatch.setattr(module, "create_serial_connection", fake_create)
    return loop


@pytest.fixture(params=FACTORY_CASES, ids=str)
def factory_case(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> FactoryCase:
    """Each factory, the serial ones with each serial package as the only one."""
    case: FactoryCase = request.param
    if case.serial_package:
        use_serial_package(monkeypatch, case.serial_package)
    return case


async def test_factory_default_readers_give_no_warning(
    running_loop: RecordingLoop,
    recwarn: pytest.WarningsRecorder,
    factory_case: FactoryCase,
) -> None:
    """The default HDLC reader is made without settings that only warn."""
    await factory_case.create(asyncio.Queue(), host="host")

    assert len(running_loop.connections) == 1
    assert [str(w.message) for w in recwarn] == []


@pytest.mark.filterwarnings("error::DeprecationWarning")
async def test_factory_with_keywords_only_gives_no_warning(
    running_loop: RecordingLoop, factory_case: FactoryCase
) -> None:
    await factory_case.create(asyncio.Queue(), readers=None, host="host", port=1)

    assert running_loop.connections == [
        ((), {"host": "host", "port": 1} | factory_case.added_settings)
    ]


async def _check_deprecated_call(
    running_loop: RecordingLoop,
    factory_case: FactoryCase,
    call: Any,
    warned: set[str],
    used: str,
    connection: tuple[tuple[Any, ...], dict[str, Any]],
) -> None:
    """Check that call warns of what is deprecated, and still connects as before."""
    factory = factory_case.create
    given = RecordingLoop()

    with pytest.warns(DeprecationWarning) as record:
        await call(factory, asyncio.Queue(), given)

    kinds = {
        "by position" if "by position" in str(w.message) else "loop" for w in record
    }
    assert kinds == warned
    assert all(f"{factory.__name__}()" in str(w.message) for w in record)
    # The warnings point at the line that awaits the factory, which is the line of
    # the call when the call is awaited at once.
    assert {w.filename for w in record} == {__file__}
    assert {linecache.getline(__file__, w.lineno).strip() for w in record} == {
        "await call(factory, asyncio.Queue(), given)"
    }

    # A loop given is used.
    args, kwargs = connection
    loops = {"given": given, "running": running_loop}
    assert loops[used].connections == [(args, kwargs | factory_case.added_settings)]
    assert sum(len(lp.connections) for lp in loops.values()) == 1


@pytest.mark.parametrize(
    ("call", "used"),
    [
        pytest.param(lambda f, q, _: f(q, None, None, host="h"), "running", id="None"),
        pytest.param(lambda f, q, lp: f(q, lp, None, host="h"), "given", id="loop"),
        pytest.param(lambda f, q, lp: f(q, loop=lp, host="h"), "given", id="loop="),
    ],
)
async def test_loop_argument_of_a_factory_is_deprecated(
    running_loop: RecordingLoop, factory_case: FactoryCase, call: Any, used: str
) -> None:
    await _check_deprecated_call(
        running_loop, factory_case, call, {"loop"}, used, ((), {"host": "h"})
    )


@pytest.mark.parametrize(
    "factory_case",
    [case for case in FACTORY_CASES if case.serial_package != "serialx"],
    ids=str,
    indirect=True,
)
async def test_transport_settings_by_position_are_deprecated(
    running_loop: RecordingLoop, factory_case: FactoryCase
) -> None:
    """serialx is not here: it takes keywords only, which has a test of its own."""
    await _check_deprecated_call(
        running_loop,
        factory_case,
        lambda f, q, _: f(q, None, None, "h"),
        {"loop", "by position"},
        "running",
        (("h",), {}),
    )


@pytest.fixture
def pseudoterminal() -> Iterator[tuple[int, str]]:
    """Return the controlling end of a pseudoterminal and the path of its port."""
    if not sys.platform.startswith("linux"):
        pytest.skip("needs a Linux pseudoterminal")
    controller, port = os.openpty()
    try:
        yield controller, os.ttyname(port)
    finally:
        os.close(port)
        os.close(controller)


async def _closed(transport: Any, protocol: Any) -> None:
    """Close the transport and wait until the port is released."""
    transport.close()
    await asyncio.wait_for(protocol.done, 2)


@pytest.mark.usefixtures("serialx_only")
async def test_serialx_reads_from_a_port(
    pseudoterminal: tuple[int, str], caplog: pytest.LogCaptureFixture
) -> None:
    controller, path = pseudoterminal
    queue: asyncio.Queue[bytes] = asyncio.Queue()
    caplog.set_level(logging.INFO, logger="han.meter_connection")

    (
        transport,
        protocol,
    ) = await serial_connection_factory.create_serial_message_payload_connection(
        queue, url=path, baudrate=2400
    )
    try:
        os.write(controller, FRAME)
        assert await _get(queue) == INFORMATION
        assert f"connected to serial port {path} at 2400 baud" in caplog.text
    finally:
        await _closed(transport, protocol)


@pytest.mark.usefixtures("serialx_only")
async def test_serialx_port_that_is_locked_gives_oserror_with_ebusy(
    pseudoterminal: tuple[int, str],
) -> None:
    """serialx locks the port it opens, unless exclusive=False is given."""
    _, path = pseudoterminal
    create = serial_connection_factory.create_serial_message_connection

    transport, protocol = await create(asyncio.Queue(), url=path, baudrate=2400)
    try:
        with pytest.raises(OSError) as raised:
            await create(asyncio.Queue(), url=path, baudrate=2400)
        assert raised.value.errno == errno.EBUSY
    finally:
        await _closed(transport, protocol)


@pytest.mark.usefixtures("serialx_only")
async def test_serialx_missing_device_gives_file_not_found_error(
    tmp_path: Path,
) -> None:
    if not sys.platform.startswith("linux"):
        pytest.skip("the error of a missing device is checked on Linux only")

    with pytest.raises(FileNotFoundError):
        await serial_connection_factory.create_serial_message_connection(
            asyncio.Queue(), url=str(tmp_path / "no_such_device"), baudrate=2400
        )


@pytest.mark.usefixtures("serialx_only")
async def test_serialx_port_without_access_gives_permission_error(
    tmp_path: Path,
) -> None:
    if not sys.platform.startswith("linux") or os.geteuid() == 0:
        pytest.skip("needs Linux and a user that file permissions apply to")
    port = tmp_path / "port"
    port.touch(mode=0)

    with pytest.raises(PermissionError) as raised:
        await serial_connection_factory.create_serial_message_connection(
            asyncio.Queue(), url=str(port), baudrate=2400
        )

    assert raised.value.errno == errno.EACCES


async def test_serialx_unknown_url_scheme_gives_serial_exception_not_oserror(
    serialx_only: ModuleType,
) -> None:
    """pyserial has URL schemes, like hwgrep://, that serialx does not know."""
    with pytest.raises(serialx_only.SerialException) as raised:
        await serial_connection_factory.create_serial_message_connection(
            asyncio.Queue(), url="hwgrep://0403:6001", baudrate=2400
        )

    assert type(raised.value).__name__ == "UnknownUriScheme"
    assert not isinstance(raised.value, OSError)


def _extra_requirement(extra: str) -> Requirement:
    pyproject = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )
    [requirement] = [
        Requirement(text)
        for text in pyproject["project"]["optional-dependencies"][extra]
    ]
    return requirement


def test_serial_extra_stays_below_pyserial_asyncio_1() -> None:
    """The serial extra does not allow pyserial-asyncio 1.0.

    The serial factories pass the event loop to
    serial_asyncio.create_serial_connection() by position. pyserial-asyncio 1.0
    removes that parameter, so every serial connection would fail with
    TypeError.
    """
    requirement = _extra_requirement("serial")

    assert requirement.name == "pyserial-asyncio"
    assert requirement.specifier.contains("0.6")
    for version in ("1.0.0rc1", "1.0.0", "1.1"):
        assert not requirement.specifier.contains(version, prereleases=True), version


def test_serialx_extra_allows_serialx_1_from_1_15_1() -> None:
    """The serialx extra allows serialx from 1.15.1, which is tested, and not 2.0."""
    requirement = _extra_requirement("serialx")

    assert requirement.name == "serialx"
    assert requirement.specifier.contains("1.15.1")
    assert requirement.specifier.contains("1.99")
    assert not requirement.specifier.contains("1.15.0")
    for version in ("2.0.0rc1", "2.0.0", "2.1"):
        assert not requirement.specifier.contains(version, prereleases=True), version
