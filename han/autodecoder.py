"""Use this module to easily decode any supported meter message format."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any, ClassVar

import construct

from han import aidon, dlde, kaifa, kamstrup
from han.common import MeterMessageBase

_LOGGER = logging.getLogger(__name__)


class AutoDecoder:
    """
    Use this class to easily decode any supported meter message formats into a common dictionary format.

    Every decoder is tried on each message that is not empty. When exactly one decodes it, that result
    is used. When more than one does, the result from the decoder of the same family
    as the last unambiguous message is used; if there is no such message yet, or none
    of the accepting decoders is of that family, the first accepting decoder in
    ``payload_decoder_functions`` is used. This is logged: a warning the first time
    for each set of decoders and decoder used, then at debug level. The result does
    not depend on which messages came before, except for such ambiguous messages.
    A message no decoder accepts is logged at debug level, with why each rejected it.

    A decoder rejects a message by raising ``construct.ConstructError`` or
    ``ValueError``. Any other error from a decoder is taken as a rejection too, and
    logged with its traceback: a warning the first time for each decoder and error
    type, then at debug level. ``MemoryError`` and ``RecursionError`` are raised.
    Errors inside ``construct.Select`` and ``construct.GreedyRange`` are caught by
    construct itself and end up as rejections.

    ``decode_message`` logs an empty message at debug level. A payload that cannot be
    read because of invalid data is logged at debug level; any other error reading it
    is logged with its traceback, a warning the first time for each message class.
    """

    # The family of a decoder (the manufacturer, or the format for P1) is the part of
    # its name before the first "_", or the whole name. Ambiguous messages are decided
    # by it, so renaming a decoder changes behaviour.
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
        self.__previous_success: str | None = None
        # Manufacturer of the last message only one decoder could decode.
        self.__known_family: str | None = None
        # What has already been logged as a warning (an unexpected error by decoder and
        # error type, an error reading the payload by message class, or a set of
        # decoders that accepted the same message).
        self.__warned: set[tuple[object, ...]] = set()

    @property
    def previous_success_decoder(self) -> str | None:
        """Return the name of the decoder of the last decoded message, or None if none was decoded.

        It is not reset when later messages are not decoded.
        """
        return self.__previous_success

    def decode_message_payload(
        self, payload: bytes
    ) -> dict[str, str | int | float | datetime] | None:
        """
        Decode meter message payload as a dictionary.

        Every decoder is tried; see the class docstring for which result is used.
        :rtype: dictionary or None if none of the decoders worked.
        """
        return self._decode(payload, None)

    def decode_message(
        self, message: MeterMessageBase
    ) -> dict[str, str | int | float | datetime] | None:
        """
        Decode meter message as a dictionary.

        Every decoder is tried; see the class docstring for which result is used.
        :rtype: dictionary, or None if the message is empty, its payload cannot be read,
            or none of the decoders worked.
        """
        try:
            payload = message.payload
        except (MemoryError, RecursionError):
            raise
        except (construct.ConstructError, ValueError) as ex:
            _LOGGER.debug(
                "Payload of %s cannot be read: %s", type(message).__name__, ex
            )
            return None
        except Exception:  # noqa: BLE001 - an error in a message class must not stop the caller
            self._warn_first_time(
                ("payload", type(message).__name__),
                "Unexpected error reading the payload of %s",
                type(message).__name__,
                exc_info=True,
            )
            return None
        if not payload:
            _LOGGER.debug("Empty %s, not decoded", type(message).__name__)
            return None
        return self._decode(payload, message)

    def _decode(
        self, payload: bytes, message: MeterMessageBase | None
    ) -> dict[str, str | int | float | datetime] | None:
        accepted: list[tuple[str, dict[str, str | int | float | datetime]]] = []
        # Why each decoder rejected the message, kept as text (and only for debug
        # logging): an exception would keep this frame alive through its traceback.
        debug = _LOGGER.isEnabledFor(logging.DEBUG)
        rejected: list[str] = []
        for name, decoder in AutoDecoder.payload_decoder_functions:
            try:
                decoded = (
                    dlde.decode_p1_readout(message)
                    if name == "P1" and isinstance(message, dlde.DataReadout)
                    else decoder(payload)
                )
            except (construct.ConstructError, ValueError) as ex:
                if debug:
                    rejected.append(f"{name}: {type(ex).__name__}: {ex}")
                continue
            except (MemoryError, RecursionError):
                raise
            except Exception as ex:  # noqa: BLE001 - an unexpected error in one decoder must not stop the others
                self._warn_first_time(
                    ("error", name, type(ex)),
                    "Unexpected error in decoder %s",
                    name,
                    exc_info=True,
                )
                if debug:
                    rejected.append(f"{name}: {type(ex).__name__}: {ex}")
                continue
            accepted.append((name, decoded))

        if not accepted:
            if debug:
                _LOGGER.debug(
                    "No decoder accepted message of %d bytes: %s",
                    len(payload),
                    "; ".join(rejected),
                )
            return None
        if len(accepted) == 1:
            name, decoded = accepted[0]
            self.__known_family = _family(name)
        else:
            names = tuple(name for name, _ in accepted)
            name, decoded = next(
                (a for a in accepted if _family(a[0]) == self.__known_family),
                accepted[0],
            )
            self._warn_first_time(
                ("ambiguity", names, name),
                "Message decoded by several decoders %s, using %s",
                names,
                name,
            )
        self.__previous_success = name
        return decoded

    def _warn_first_time(
        self, key: tuple[object, ...], msg: str, *args: object, **kwargs: Any
    ) -> None:
        """Log as a warning the first time for this key in this AutoDecoder, then at debug level."""
        level = logging.DEBUG if key in self.__warned else logging.WARNING
        self.__warned.add(key)
        _LOGGER.log(level, msg, *args, **kwargs)


def _family(decoder_name: str) -> str:
    """Return the family of a decoder, the part of its name before the first _."""
    return decoder_name.split("_", 1)[0]
