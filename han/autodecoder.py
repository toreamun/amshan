"""Use this module to easily decode any supported meter message format."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any, ClassVar, cast

import construct

from han import aidon, dlde, kaifa, kamstrup, protection
from han._deprecation import warn_deprecation
from han.common import MeterMessageBase

__all__ = [
    "AutoDecoder",
]


_NamedDecoder = tuple[str, Callable[[bytes], dict[str, str | int | float | datetime]]]


class _DeprecatedDecoderList:
    """AutoDecoder.payload_decoder_functions: the decoder list, with a warning."""

    def __get__(
        self, instance: object, owner: type[AutoDecoder]
    ) -> list[_NamedDecoder]:
        warn_deprecation(
            "AutoDecoder.payload_decoder_functions is deprecated and becomes private"
            " in amshan 3.0, with no replacement; please open an issue at"
            " https://github.com/toreamun/amshan/issues if you need it."
        )
        return owner._decoder_list()


_LOGGER = logging.getLogger(__name__)

_NOT_UNPROTECTED_LOG_TEXT = "Encrypted message not decrypted (%s)"

# What is logged when a protected message cannot be unprotected, by error; else
# _NOT_UNPROTECTED_LOG_TEXT
_NOT_UNPROTECTED_LOG_TEXTS: dict[type[protection.ProtectionError], str] = {
    protection.AuthenticationError: (
        "Encrypted message not decrypted (%s). Check the keys of the meter"
    ),
    protection.NotAuthenticatedError: _NOT_UNPROTECTED_LOG_TEXT,
    protection.MalformedProtectionError: (
        "Encrypted message not decrypted, as it is malformed (%s)"
    ),
}

# The decoders read past the three octets of an LLC header before the APDU, and
# check none of them
_LLC_HEADER = b"\xe6\xe7\x00"

# A P1 telegram begins with its identification line (EN 62056-21)
_P1_START = bytes((dlde.START_CHARACTER_HEX,))

# AutoDecoder warns once for each run of this many messages in a row that could not be
# decoded. The class docstring gives the number too.
_NOT_DECODED_IN_A_ROW_TO_WARN = 10


class AutoDecoder:
    """
    Use this class to easily decode any supported meter message formats into a common dictionary format.

    Every decoder is tried on each message, except an encrypted one (see below);
    ``decode_message`` skips an empty one.
    When exactly one decodes it, that result is used. When more than one does, the result from the decoder of the same family
    as the last unambiguous message is used; if there is no such message yet, or none
    of the accepting decoders is of that family, the first accepting decoder in
    the decoder list is used. This is logged: a warning the first time
    for each set of decoders and decoder used, then at debug level. The result does
    not depend on which messages came before, except for such ambiguous messages.
    A message no decoder accepts is logged at debug level, with why each rejected it.

    A decoder rejects a message by raising ``construct.ConstructError`` or
    ``ValueError``. Any other error from a decoder is taken as a rejection too, and
    logged with its traceback: a warning the first time for each decoder and error
    type, then at debug level. ``MemoryError`` and ``RecursionError`` are raised.
    Errors inside ``construct.Select`` and ``construct.GreedyRange`` are caught by
    construct itself: Select tries its next alternative and GreedyRange ends the list,
    which usually ends as a rejection.

    ``decode_message`` logs an empty message at debug level. An error reading the
    payload of a message is logged with its traceback, a warning the first time for each
    message class, then at debug level; ``MemoryError`` and ``RecursionError`` are
    raised.

    An encrypted message (a general-glo-ciphering APDU, with or without the LLC header)
    is decrypted with the keys given to the AutoDecoder, and then decoded as any other
    (see han.protection for what is read). So is an encrypted P1 readout (see
    dlde.DataReadout.is_protected): decode_message decodes its data lines with its
    identification line, decode_message_payload without, so without the manufacturer
    and meter type. One that cannot be decrypted, as with a wrong
    key, is logged as a warning the first time for each kind of error, then at debug
    level. So is one decrypted without being verified (the authentication key is not
    given, or the message is not authenticated) that no decoder accepts: the
    encryption key may be wrong. A message only authenticated is read without the
    encryption key, so this is not said of it. A message that is not encrypted is
    decoded also with keys: the keys do not make the AutoDecoder refuse it. Without keys an encrypted
    message is not decoded: this is logged at info level the first time in each
    AutoDecoder, then at debug level. Errors from decrypting other than those of
    han.protection are raised. After 10 messages in a row that could not be decoded
    (encrypted, empty, unreadable or accepted by no decoder), a warning is logged, once
    for each such run, saying how many of them were encrypted, if any; when a message
    is decoded again after the warning, this is logged at info level and the count
    starts over.
    """

    # The decoders, in the order they are tried. The family of a decoder (the
    # manufacturer, or the format for P1) is the part of its name before the first
    # "_", or the whole name. Ambiguous messages are decided by it, so renaming a
    # decoder changes behaviour.
    _decoders: ClassVar[list[_NamedDecoder]] = [
        ("Aidon_frame", aidon.decode_frame_content),
        ("Kaifa_frame", kaifa.decode_frame_content),
        ("Kamstrup_frame", kamstrup.decode_frame_content),
        ("P1", dlde.decode_p1_readout_content),
        ("Aidon_notification_body", aidon.decode_notification_body),
        ("Kaifa_notification_body", kaifa.decode_notification_body),
        ("Kamstrup_notification_body", kamstrup.decode_notification_body),
    ]

    # Deprecated, and private in 3.0. No replacement: the decoders are a detail. The
    # type checker sees a plain list, so that setting one is still allowed.
    if TYPE_CHECKING:
        payload_decoder_functions: ClassVar[list[_NamedDecoder]]
    else:
        payload_decoder_functions = _DeprecatedDecoderList()

    @classmethod
    def _decoder_list(cls) -> list[_NamedDecoder]:
        # A list set in place of payload_decoder_functions is still used until 3.0,
        # also one set by a subclass; looked up on the class of the decoder, as the
        # private list is.
        replaced = inspect.getattr_static(cls, "payload_decoder_functions")
        if isinstance(replaced, _DeprecatedDecoderList):
            return cls._decoders
        return cast("list[_NamedDecoder]", replaced)

    def __init__(self, *, security_keys: protection.SecurityKeys | None = None) -> None:
        """Initialize AutoDecoder.

        With ``security_keys``, an encrypted message is decrypted with them and then
        decoded; this needs cryptography, the extra amshan[crypto].
        """
        if security_keys is not None:
            protection._require_cryptography()
        self.__security_keys = security_keys
        self.__previous_success: str | None = None

        # Family of the last message only one decoder could decode.
        self.__known_family: str | None = None

        # What has already been logged above debug level (an unexpected error by decoder
        # and error type, an error reading the payload by message class, a set of
        # decoders that accepted the same message, or that a message was encrypted).
        self.__logged_once: set[tuple[object, ...]] = set()

        # Messages in a row that could not be decoded, and how many of them were
        # encrypted.
        self.__not_decoded_in_a_row = 0
        self.__encrypted_in_a_row = 0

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

        The decoders are tried; see the class docstring for which result is used.
        :rtype: dictionary, or None if the payload is encrypted and cannot be
            decrypted, or none of the decoders worked.
        """
        return self._decode(payload, None)

    def decode_message(
        self, message: MeterMessageBase
    ) -> dict[str, str | int | float | datetime] | None:
        """
        Decode meter message as a dictionary.

        The decoders are tried; see the class docstring for which result is used.
        :rtype: dictionary, or None if the message is empty, its payload cannot be read,
            it is encrypted, or none of the decoders worked.
        """
        try:
            payload = message.payload
        except (MemoryError, RecursionError):
            raise
        except Exception:  # noqa: BLE001 - an error in a message class must not stop the caller
            self._log_first_time(
                ("payload", type(message)),
                "Unexpected error reading the payload of %s",
                type(message).__name__,
                exc_info=True,
            )
            self._not_decoded()
            return None
        if not payload:
            _LOGGER.debug("Empty %s, not decoded", type(message).__name__)
            self._not_decoded()
            return None
        return self._decode(payload, message)

    def _decode(
        self, payload: bytes, message: MeterMessageBase | None
    ) -> dict[str, str | int | float | datetime] | None:
        # Decrypted with a key that was not verified, as noise from a wrong key may be
        key_not_verified = False
        # An encrypted P1 readout: its payload decrypts to its data lines, decoded
        # with the identification line of the readout
        protected_readout = (
            isinstance(message, dlde.DataReadout) and message.is_protected
        )
        # The content for the P1 decoder, which reads no LLC header
        text = payload
        if protection.is_protected(payload):
            unprotected = self._unprotect(payload)
            if unprotected is None:
                self._not_decoded(encrypted=True)
                return None
            text, key_not_verified = unprotected
            # An APDU gets an LLC header, as the decoders read past one before it;
            # the text of a P1 telegram gets none
            plain = text.startswith(_P1_START)
            payload = text if plain else _LLC_HEADER + text
        accepted: list[tuple[str, dict[str, str | int | float | datetime]]] = []
        # Why each decoder rejected the message, kept as text (and only for debug
        # logging): an exception would keep this frame alive through its traceback.
        debug = _LOGGER.isEnabledFor(logging.DEBUG)
        rejected: list[str] = []
        for name, decoder in self._decoder_list():
            try:
                decoded = (
                    dlde.decode_p1_readout(message, text if protected_readout else None)
                    if name == "P1" and isinstance(message, dlde.DataReadout)
                    else decoder(text if name == "P1" else payload)
                )
            except (construct.ConstructError, ValueError) as ex:
                if debug:
                    rejected.append(f"{name}: {type(ex).__name__}: {ex}")
                continue
            except (MemoryError, RecursionError):
                raise
            except Exception as ex:  # noqa: BLE001 - an unexpected error in one decoder must not stop the others
                self._log_first_time(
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
            self._not_accepted(key_not_verified=key_not_verified)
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
            self._log_first_time(
                ("ambiguity", names, name),
                "Message decoded by several decoders %s, using %s",
                names,
                name,
            )
        self.__previous_success = name
        self._decoded()
        return decoded

    def _not_accepted(self, *, key_not_verified: bool) -> None:
        """Count a message no decoder accepted; one decrypted with a key not verified
        may have been decrypted with a wrong key."""
        if key_not_verified:
            self._log_first_time(
                ("not verified",),
                "Decrypted message not decoded: its content could not be verified, so "
                "the encryption key may be wrong (or no decoder knows the list)",
            )
        self._not_decoded(encrypted=key_not_verified)

    def _decoded(self) -> None:
        """Note a decoded message, and say so if there was a warning before it."""
        if self.__not_decoded_in_a_row >= _NOT_DECODED_IN_A_ROW_TO_WARN:
            _LOGGER.info(
                "Messages are decoded again, after %d in a row that could not be decoded",
                self.__not_decoded_in_a_row,
            )
        self.__not_decoded_in_a_row = 0
        self.__encrypted_in_a_row = 0

    def _not_decoded(self, *, encrypted: bool = False) -> None:
        """Count a message that could not be decoded, and warn when there are enough in a row."""
        self.__not_decoded_in_a_row += 1
        self.__encrypted_in_a_row += encrypted
        if self.__not_decoded_in_a_row == _NOT_DECODED_IN_A_ROW_TO_WARN:
            _LOGGER.warning(
                "%d messages in a row could not be decoded%s; debug logging for "
                "han.autodecoder shows why",
                self.__not_decoded_in_a_row,
                f", {self.__encrypted_in_a_row} of them encrypted"
                if self.__encrypted_in_a_row
                else "",
            )

    def _unprotect(self, payload: bytes) -> tuple[bytes, bool] | None:
        """Return the content of the protected payload, and whether it was decrypted
        with a key that was not verified, or None.

        None without keys, or when the protection cannot be taken off. Why a payload cannot be unprotected is logged
        as a warning the first time for each kind of error, then at debug level. Only
        the text of the error is logged, and it has no key.
        """
        keys = self.__security_keys
        if keys is None:
            self._log_first_time(
                ("encrypted",),
                "Message is encrypted (general-glo-ciphering), and no keys are given "
                "to decrypt it",
                level=logging.INFO,
            )
            return None
        try:
            unprotected = protection.unprotect(payload, keys)
        except protection.ProtectionError as ex:
            # The text only: the traceback of the error has the keys in its locals
            self._log_first_time(
                ("decrypt", type(ex)),
                _NOT_UNPROTECTED_LOG_TEXTS.get(type(ex), _NOT_UNPROTECTED_LOG_TEXT),
                str(ex),
            )
            return None
        decrypted = unprotected.protection.encrypted is True
        return unprotected.content, decrypted and not unprotected.verified

    def _log_first_time(
        self,
        key: tuple[object, ...],
        msg: str,
        *args: object,
        level: int = logging.WARNING,
        **kwargs: Any,
    ) -> None:
        """Log at ``level`` (a warning by default) the first time for this key in this AutoDecoder, then at debug level."""
        if key in self.__logged_once:
            level = logging.DEBUG
        self.__logged_once.add(key)
        _LOGGER.log(level, msg, *args, **kwargs)


def _family(decoder_name: str) -> str:
    """Return the family of a decoder, the part of its name before the first _."""
    return decoder_name.split("_", 1)[0]
