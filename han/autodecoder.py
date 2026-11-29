"""Use this module to easily decode any supported meter message format."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import ClassVar

import construct

from han import aidon, dlde, kaifa, kamstrup
from han.common import MeterMessageBase

_LOGGER = logging.getLogger(__name__)


class AutoDecoder:
    """
    Use this class to easily decode any supported meter message formats into a common dictionary format.

    The class tries all decoders until success or no more decoders.
    The successful decoder is stored and tried as the first decoder next time.
    """

    payload_decoder_functions: ClassVar[
        list[tuple[str, Callable[[bytes], dict[str, str | int | float | datetime]]]]
    ] = [
        ("Aidon_frame", aidon.decode_frame_content),
        ("Kaifa_frame", kaifa.decode_frame_content),
        ("Kamstrup_frame", kamstrup.decode_frame_content),
        ("P1", dlde.decode_p1_readout_content),
        ("Aidon_notification_body", aidon.decode_notification_body),
        ("Kaifa_notification_body", kaifa.decode_notification_body),
        ("Kamstrup_notification_body", kamstrup.decode_notification_body),
    ]

    def __init__(self) -> None:
        """Initialize AutoDecoder."""
        self.__previous_success: int | None = None
        # Unexpected errors already logged as a warning, by decoder and error type.
        self.__reported_errors: set[tuple[str, type[Exception]]] = set()

    @property
    def previous_success_decoder(self) -> str | None:
        """Return the name of the previous successful decoder function, or None if none previous success."""
        if self.__previous_success is not None:
            decoder_name, _ = AutoDecoder.payload_decoder_functions[
                self.__previous_success
            ]
            return decoder_name
        return None

    def decode_message_payload(
        self, payload: bytes
    ) -> dict[str, str | int | float | datetime] | None:
        """
        Decode meter message payload as a dictionary.

        The previous meter decoder used with success is used first. Then other meter decoders are tried.
        :rtype: dictionary or None if none of the decoders worked.
        """
        return self._decode(payload, None)

    def decode_message(
        self, message: MeterMessageBase
    ) -> dict[str, str | int | float | datetime] | None:
        """
        Decode meter message as a dictionary.

        The previous meter decoder used with success is used first. Then other meter decoders are tried.
        :rtype: dictionary or None if none of the decoders worked.
        """
        if not message.payload:
            return None
        return self._decode(message.payload, message)

    def _decode(
        self, payload: bytes, message: MeterMessageBase | None
    ) -> dict[str, str | int | float | datetime] | None:
        previous_success_index = (
            self.__previous_success if self.__previous_success else 0
        )

        for i in range(len(AutoDecoder.payload_decoder_functions)):
            index = (i + previous_success_index) % len(
                AutoDecoder.payload_decoder_functions
            )
            name, decoder = AutoDecoder.payload_decoder_functions[index]
            try:
                decoded = (
                    dlde.decode_p1_readout(message)
                    if name == "P1" and isinstance(message, dlde.DataReadout)
                    else decoder(payload)
                )
            except (construct.ConstructError, ValueError):
                pass
            except (MemoryError, RecursionError):
                raise
            except Exception as ex:  # noqa: BLE001 - a decoder must never break the caller
                self._log_unexpected_error(name, ex)
            else:
                self.__previous_success = index
                return decoded

        return None

    def _log_unexpected_error(self, name: str, ex: Exception) -> None:
        """Log an error that is a bug in a decoder: a warning the first time, then debug."""
        key = (name, type(ex))
        level = logging.DEBUG if key in self.__reported_errors else logging.WARNING
        self.__reported_errors.add(key)
        _LOGGER.log(level, "Unexpected error in decoder %s", name, exc_info=True)
