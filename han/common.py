"""Common types use dby other modules."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum, auto
from typing import TYPE_CHECKING, Generic, TypeVar

from han._deprecation import renamed_names
from han.protection import ProtectionInfo, describe_protection

__all__ = [
    "DlmsMessage",
    "MeterMessageBase",
    "MeterMessageType",
    "MeterReaderBase",
]


class MeterMessageType(Enum):
    """Meter message type."""

    UNKNOWN = auto()
    HDLC_DLMS = auto()
    DLMS = auto()
    P1 = auto()


class MeterMessageBase(ABC):
    """Abstract base class for meter messages."""

    @property
    @abstractmethod
    def message_type(self) -> MeterMessageType:
        """Return MeterMessageType of message."""

    @property
    @abstractmethod
    def is_valid(self) -> bool:
        """Return True when valitation (checksum etc.) is successfull."""

    @property
    @abstractmethod
    def as_bytes(self) -> bytes | None:
        """Message as data."""

    @property
    @abstractmethod
    def payload(self) -> bytes | None:
        """Payload field."""

    def describe_protection(self) -> ProtectionInfo | None:
        """Return how the payload is protected, or None if it is not or there is none.

        As han.protection.describe_protection() of payload; needs neither keys nor
        cryptography, and does not check is_valid. Raise MalformedProtectionError if the
        payload is protected but its structure is not whole; neither the keys nor
        whether han reads the protection are checked here.
        """
        payload = self.payload
        return describe_protection(payload) if payload else None


class DlmsMessage(MeterMessageBase):
    """Message containing DLMS (binary) message without HDLC framing."""

    # Messages shorter than this are rejected by is_valid. The origin of the limit is not
    # documented.
    _MIN_LENGTH = 5

    def __init__(self, binary: bytes) -> None:
        """Initialize DlmsMessage."""
        super().__init__()
        self._binary: bytes = binary

    @property
    def message_type(self) -> MeterMessageType:
        """Return MeterMessageType (DLMS) of message."""
        return MeterMessageType.DLMS

    @property
    def is_valid(self) -> bool:
        """Return True when minimum length is fulfilled."""
        return len(self._binary) >= self._MIN_LENGTH

    @property
    def as_bytes(self) -> bytes | None:
        """Message as data."""
        return self._binary

    @property
    def payload(self) -> bytes | None:
        """Return None for stop message."""
        return self._binary


_TMessage = TypeVar("_TMessage", bound=MeterMessageBase)


class MeterReaderBase(ABC, Generic[_TMessage]):  # noqa: UP046 - the deprecated TMessage needs a module-level TypeVar until 3.0
    """Abstract base class for meter reader types."""

    @property
    @abstractmethod
    def is_in_hunt_mode(self) -> bool:
        """Return True when reader is hunting for start of message."""

    @abstractmethod
    def read(self, data_chunk: bytes) -> list[_TMessage]:
        """
        Call this function feed reader with chunks of bytes.

        :param data_chunk: next bytes to parsed.
        :return: complete messages received
        """


# Deprecated: 3.0 declares the type parameter with the class (PEP 695).
if TYPE_CHECKING:
    TMessage = TypeVar("TMessage", bound=MeterMessageBase)
else:
    __getattr__ = renamed_names(
        __name__,
        {
            "TMessage": (
                "a TypeVar of your own, or MeterReaderBase[MeterMessageBase]",
                _TMessage,
            )
        },
    )
