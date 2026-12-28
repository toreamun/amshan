"""Read protected (encrypted or authenticated) messages with the keys of the meter.

A meter that encrypts its push lists sends each data-notification inside a
general-glo-ciphering APDU (tag 0xDB; DLMS UA Green Book Ed. 11, 9.2.7.2.4)::

    DB  08 <system title>  <length>  <security control> <invocation counter> <body>

The system title is 8 octets, the first 3 of them the manufacturer (KAM for Kamstrup,
KFM for Kaifa, LGZ for Landis+Gyr), or none (00 in place of 08), as in the encrypted
P1 readouts of Elgama and Kaifa meters of Stoen (Poland). The length is A-XDR: one
octet below 128, else 0x80 + the number of octets that follow.

The security control octet (Green Book Ed. 11, table 45) has the security suite in
bits 0-3, authentication in bit 4, encryption in bit 5, the key set in bit 6 (0 for the
unicast key, 1 for the broadcast key) and compression in bit 7. Suites 0 and 1 cipher
with AES-GCM-128, suite 2 with AES-GCM-256 (table 27). Suites 0 and 1 are read, with
either key set: the key set only says which global key the meter used, and the key
given is used. Suite 2, the reserved suites and compression are refused.

The initialization vector is the system title (8 zero octets when it has none) and the
invocation counter. An
authenticated APDU ends with a tag of 12 octets, over the security control octet, the
authentication key and the text: the ciphertext when encrypted, else the APDU itself.
An APDU that is only encrypted has no tag. Without the authentication key the tag is
not checked, as some grid companies give only the encryption key. With it, an APDU
that is not authenticated is refused.

is_protected tells whether a message is protected, describe_protection tells, without
keys, how it is protected and whether han can read it, and unprotect takes the
protection off with the keys and tells whether the content was verified. They take the
payload of a message, with or without the LLC header. Errors are ProtectionErrors, a
ValueError: an AuthenticationError for a tag that does not match (one of the keys is
wrong, or the message was changed), a NotAuthenticatedError, an AuthenticationError
too, for a message that is not authenticated when the authentication key is given, an
UnsupportedProtectionError for protection that han does not read, and a
MalformedProtectionError for a message that is not protected as it says.

A wrong key is found only when the message is authenticated and the authentication
key is given: else the content is not verified, and a wrong encryption key gives noise
(a message only authenticated is read without it). One layer of protection is taken off: no meter is known to protect
its messages twice, and content that is not verified may begin as protection by
chance. The invocation counter is not checked against earlier messages.

unprotect needs cryptography, the optional extra amshan[crypto]; without it,
ModuleNotFoundError is raised. describe_protection does not need it. The traceback of
an error from unprotect has the keys in its locals: log only the text of the error.
"""

from __future__ import annotations

import dataclasses
import enum

__all__ = [
    "AuthenticationError",
    "KeySet",
    "MalformedProtectionError",
    "NotAuthenticatedError",
    "ProtectionError",
    "ProtectionInfo",
    "ProtectionMethod",
    "SecurityKeys",
    "UnprotectedMessage",
    "UnsupportedProtectionError",
    "describe_protection",
    "is_protected",
    "unprotect",
]

# The tag of a general-glo-ciphering APDU, [219] (Green Book Ed. 11, 9.5). Kamstrup
# meters may send their push lists this way (Kamstrup 5512-2584, 6).
_GENERAL_GLO_CIPHERING_TAG = 0xDB

# The LLC headers of a command and of a response (E6 E6 00 and E6 E7 00; Green Book
# Ed. 9, 8.3.2), as in an HDLC frame. A payload may begin with one of them or with
# none.
_LLC_HEADERS = (b"\xe6\xe6\x00", b"\xe6\xe7\x00")
_LLC_HEADER_LENGTH = 3

# How a protected payload begins: the decoders check neither the tag nor the LLC
# header, so this is where a protected message is told apart
_PROTECTED_STARTS = tuple(
    llc + bytes((_GENERAL_GLO_CIPHERING_TAG,)) for llc in (*_LLC_HEADERS, b"")
)

_SYSTEM_TITLE_LENGTH = 8
_MANUFACTURER_ID_LENGTH = 3
_AES_128_KEY_LENGTH = 16
_AUTHENTICATION_TAG_LENGTH = 12
_INVOCATION_COUNTER_LENGTH = 4

# The fields of the security control octet (Green Book Ed. 11, table 45)
_SC_SECURITY_SUITE_MASK = 0x0F
_SC_AUTHENTICATED = 0x10
_SC_ENCRYPTED = 0x20
_SC_BROADCAST_KEY = 0x40
_SC_COMPRESSED = 0x80

# Security suites 0 and 1 cipher with AES-GCM-128 (Green Book Ed. 11, table 27)
_AES_128_SUITES = frozenset({0, 1})

# GCM ciphers the text from counter block 2: block 1 is for the tag (NIST SP 800-38D,
# 7.1), and the counter is the last 4 octets of the block after the 12-octet IV
_GCM_FIRST_TEXT_COUNTER = 2
_GCM_COUNTER_LENGTH = 4

_MISSING_CRYPTOGRAPHY = (
    "cryptography is needed for encrypted messages, and is missing or cannot be "
    "imported: install amshan[crypto]"
)


class ProtectionError(ValueError):
    """A protected message cannot be read."""


class AuthenticationError(ProtectionError):
    """The tag does not match: one of the keys is wrong, or the message was changed.

    Also, as NotAuthenticatedError, when the authentication key is given and the
    message is not authenticated.
    """


class NotAuthenticatedError(AuthenticationError):
    """The authentication key is given, and the message is not authenticated.

    Leave the key out if the meter does not authenticate its messages. Refused, as an
    authenticated message could else be sent changed, without its tag.
    """


class UnsupportedProtectionError(ProtectionError):
    """The message is protected in a way that han does not read."""


class MalformedProtectionError(ProtectionError):
    """The message is not protected as it says, as when it is cut short."""


class ProtectionMethod(enum.StrEnum):
    """How a message is protected. New members may come."""

    GENERAL_GLO_CIPHERING = "general-glo-ciphering"


class KeySet(enum.StrEnum):
    """Which of the global encryption keys the meter used."""

    UNICAST = "unicast"
    BROADCAST = "broadcast"


@dataclasses.dataclass(frozen=True, kw_only=True)
class ProtectionInfo:
    """How a message is protected, as it says itself; nothing of it is verified.

    The fields of the security control octet are None for protection without it.
    manufacturer_id is the first 3 octets of the system title, when they are letters
    (KAM, KFM, LGZ), else None. An encrypted P1 readout has a system title of no
    octets: DataReadout.describe_protection() takes it from the identification line.
    supported tells whether this version of han reads the protection, whatever the
    keys. Fields may be added; making one is not part of the API.
    """

    method: ProtectionMethod
    system_title: bytes | None
    manufacturer_id: str | None
    invocation_counter: int | None
    security_suite: int | None
    authenticated: bool | None
    encrypted: bool | None
    key_set: KeySet | None
    compressed: bool | None
    supported: bool


@dataclasses.dataclass(frozen=True, kw_only=True)
class UnprotectedMessage:
    """The content of a protected message, with how it was protected.

    content is what was protected, without LLC header: an APDU, or the text of a P1
    telegram. verified is true when the tag was checked and matched. Fields may be
    added; making one is not part of the API.
    """

    content: bytes
    verified: bool
    protection: ProtectionInfo


@dataclasses.dataclass(frozen=True)
class SecurityKeys:
    """The global keys of a meter, from the grid company.

    The encryption key is needed: the unicast key (GUEK), or the broadcast key (GBEK)
    for a meter that encrypts with it (bit 6 of the security control octet). The
    authentication key (GAK) is needed for the tag to be checked. Neither is shown by
    repr or str.
    """

    encryption_key: bytes = dataclasses.field(repr=False)
    authentication_key: bytes | None = dataclasses.field(
        default=None, repr=False, kw_only=True
    )

    def __post_init__(self) -> None:
        """Check that each key is 16 octets; only the authentication key may be None."""
        _check_key("encryption key", self.encryption_key)
        if self.authentication_key is not None:
            _check_key("authentication key", self.authentication_key)

    @classmethod
    def from_hex(
        cls, encryption_key: str, *, authentication_key: str | None = None
    ) -> SecurityKeys:
        """Return the keys from hex text, as grid companies give them.

        Blanks between the octets are skipped, and either case is taken. A ValueError
        names the key.
        """
        return cls(
            _from_hex("encryption key", encryption_key),
            authentication_key=None
            if authentication_key is None
            else _from_hex("authentication key", authentication_key),
        )


def _check_key(name: str, key: object) -> None:
    if not isinstance(key, bytes):
        msg = f"The {name} must be bytes (see SecurityKeys.from_hex)"
        raise TypeError(msg)
    if len(key) != _AES_128_KEY_LENGTH:
        msg = f"The {name} must have {_AES_128_KEY_LENGTH} octets, not {len(key)}"
        raise ValueError(msg)


def _from_hex(name: str, text: str) -> bytes:
    try:
        key = bytes.fromhex(text)
    except ValueError:
        msg = f"The {name} must be hex digits"
        raise ValueError(msg) from None
    _check_key(name, key)
    return key


def _require_cryptography() -> None:
    """Raise ModuleNotFoundError, naming the extra, if cryptography is missing."""
    try:
        import cryptography.hazmat.primitives.ciphers  # noqa: F401, PLC0415
    except ImportError as ex:
        raise ModuleNotFoundError(_MISSING_CRYPTOGRAPHY) from ex


def is_protected(payload: bytes) -> bool:
    """Return whether a payload is protected, with or without the LLC header.

    It begins with the tag of a protected APDU. Needs no keys and no cryptography.
    """
    return payload.startswith(_PROTECTED_STARTS)


def _protected_apdu(payload: bytes) -> bytes | None:
    """Return the protected APDU of a payload, without LLC header, or None."""
    if not is_protected(payload):
        return None
    if payload[0] == _GENERAL_GLO_CIPHERING_TAG:
        return payload
    return payload[_LLC_HEADER_LENGTH:]


@dataclasses.dataclass(frozen=True)
class _Parsed:
    protection: ProtectionInfo
    security_control: int
    initialization_vector: bytes
    body: bytes
    not_read: str | None


def _parse(apdu: bytes) -> _Parsed:
    """Parse a general-glo-ciphering APDU, or raise MalformedProtectionError."""
    if len(apdu) < 2:  # noqa: PLR2004 - tag and title length
        msg = "The APDU ends before its system title"
        raise MalformedProtectionError(msg)
    title_length = apdu[1]
    if title_length not in (0, _SYSTEM_TITLE_LENGTH):
        msg = (
            f"A system title of {title_length} octets, not 0 or {_SYSTEM_TITLE_LENGTH}"
        )
        raise MalformedProtectionError(msg)
    position = 2 + title_length
    system_title = bytes(apdu[2:position])
    length, position = _axdr_length(apdu, position)
    content = apdu[position:]
    if len(content) != length:
        msg = f"The APDU has {len(content)} octets after its length of {length}"
        raise MalformedProtectionError(msg)
    if length < 1 + _INVOCATION_COUNTER_LENGTH:
        msg = "The APDU has no security header"
        raise MalformedProtectionError(msg)
    security_control = content[0]
    counter_end = 1 + _INVOCATION_COUNTER_LENGTH
    counter = bytes(content[1:counter_end])
    body = bytes(content[counter_end:])
    if security_control & _SC_AUTHENTICATED and len(body) < _AUTHENTICATION_TAG_LENGTH:
        msg = "The APDU is shorter than its tag"
        raise MalformedProtectionError(msg)
    not_read = _not_read(security_control)
    manufacturer_id = system_title[:_MANUFACTURER_ID_LENGTH].decode("ascii", "replace")
    protection = ProtectionInfo(
        method=ProtectionMethod.GENERAL_GLO_CIPHERING,
        system_title=system_title,
        manufacturer_id=manufacturer_id if manufacturer_id.isalpha() else None,
        invocation_counter=int.from_bytes(counter, "big"),
        security_suite=security_control & _SC_SECURITY_SUITE_MASK,
        authenticated=bool(security_control & _SC_AUTHENTICATED),
        encrypted=bool(security_control & _SC_ENCRYPTED),
        key_set=KeySet.BROADCAST
        if security_control & _SC_BROADCAST_KEY
        else KeySet.UNICAST,
        compressed=bool(security_control & _SC_COMPRESSED),
        supported=not_read is None,
    )
    iv_title = system_title or bytes(_SYSTEM_TITLE_LENGTH)
    return _Parsed(protection, security_control, iv_title + counter, body, not_read)


def _not_read(security_control: int) -> str | None:
    """Return why protection with this security control octet is not read, or None."""
    if security_control & _SC_COMPRESSED:
        return "compressed"
    suite = security_control & _SC_SECURITY_SUITE_MASK
    if suite not in _AES_128_SUITES:
        return f"security suite {suite}"
    if not security_control & (_SC_AUTHENTICATED | _SC_ENCRYPTED):
        return "neither authenticated nor encrypted"
    return None


def _axdr_length(data: bytes | bytearray, position: int) -> tuple[int, int]:
    """Return an A-XDR length at position, and the position after it."""
    if position >= len(data):
        msg = "The APDU ends before its length"
        raise MalformedProtectionError(msg)
    first = data[position]
    if first < 0x80:  # noqa: PLR2004 - one octet
        return first, position + 1
    count = first & 0x7F

    # Up to 3 octets, an APDU of less than 16 MiB
    if not 1 <= count <= 3:  # noqa: PLR2004
        msg = f"A length of {count} octets"
        raise MalformedProtectionError(msg)
    end = position + 1 + count
    if end > len(data):
        msg = "The APDU ends inside its length"
        raise MalformedProtectionError(msg)
    return int.from_bytes(data[position + 1 : end], "big"), end


def describe_protection(payload: bytes) -> ProtectionInfo | None:
    """Return how a payload is protected, or None if it is not protected.

    Takes the payload with or without the LLC header. Raise MalformedProtectionError
    if it is not protected as it says. Needs no keys and no cryptography.
    """
    apdu = _protected_apdu(payload)
    if apdu is None:
        return None
    return _parse(apdu).protection


def unprotect(payload: bytes, security_keys: SecurityKeys) -> UnprotectedMessage:
    """Take the protection off a payload with the keys of the meter.

    Takes the payload with or without the LLC header. One layer is taken off (see the
    module). Raise AuthenticationError (NotAuthenticatedError among them),
    UnsupportedProtectionError or MalformedProtectionError (see the module),
    MalformedProtectionError also when the payload is not protected, and
    ModuleNotFoundError without cryptography.
    """
    _require_cryptography()
    apdu = _protected_apdu(payload)
    if apdu is None:
        msg = "The payload is not protected"
        raise MalformedProtectionError(msg)
    parsed = _parse(apdu)
    content, verified = _content(parsed, security_keys)

    # As when the meter protects the LLC header with the APDU
    if content[:_LLC_HEADER_LENGTH] in _LLC_HEADERS:
        content = content[_LLC_HEADER_LENGTH:]
    return UnprotectedMessage(
        content=content, verified=verified, protection=parsed.protection
    )


def _content(parsed: _Parsed, keys: SecurityKeys) -> tuple[bytes, bool]:
    """Return the content of a general-glo-ciphering APDU, and whether it was verified."""
    if parsed.not_read is not None:
        msg = f"Protection not read by han: {parsed.not_read}"
        raise UnsupportedProtectionError(msg)
    protection = parsed.protection
    iv = parsed.initialization_vector
    body = parsed.body
    if not protection.authenticated:
        if keys.authentication_key is not None:
            # Else an authenticated message could be sent changed, without its tag:
            # encryption only is GCM without the tag, so the ciphertext reads the same
            msg = (
                "The message is not authenticated, but an authentication key is "
                "given: leave it out if the meter does not authenticate"
            )
            raise NotAuthenticatedError(msg)
        return _ctr(keys.encryption_key, iv, body), False
    text, tag = body[:-_AUTHENTICATION_TAG_LENGTH], body[-_AUTHENTICATION_TAG_LENGTH:]
    if keys.authentication_key is None:
        # The tag cannot be checked: only the text is read
        plain = _ctr(keys.encryption_key, iv, text) if protection.encrypted else text
        return plain, False

    aad = bytes([parsed.security_control]) + keys.authentication_key
    if not protection.encrypted:
        _gcm(keys.encryption_key, iv, aad + text, b"", tag)
        return text, True
    return _gcm(keys.encryption_key, iv, aad, text, tag), True


def _ctr(key: bytes, iv: bytes, text: bytes) -> bytes:
    """Return the text deciphered as GCM without tag: AES-CTR from counter 2."""
    from cryptography.hazmat.primitives.ciphers import (  # noqa: PLC0415
        Cipher,
        algorithms,
        modes,
    )

    counter = iv + _GCM_FIRST_TEXT_COUNTER.to_bytes(_GCM_COUNTER_LENGTH, "big")
    decryptor = Cipher(algorithms.AES(key), modes.CTR(counter)).decryptor()
    return decryptor.update(text) + decryptor.finalize()


def _gcm(key: bytes, iv: bytes, aad: bytes, text: bytes, tag: bytes) -> bytes:
    """Return the text deciphered with AES-GCM, after checking its tag."""
    from cryptography.exceptions import InvalidTag  # noqa: PLC0415
    from cryptography.hazmat.primitives.ciphers import (  # noqa: PLC0415
        Cipher,
        algorithms,
        modes,
    )

    mode = modes.GCM(iv, tag, min_tag_length=_AUTHENTICATION_TAG_LENGTH)
    decryptor = Cipher(algorithms.AES(key), mode).decryptor()
    decryptor.authenticate_additional_data(aad)
    plain = decryptor.update(text)
    try:
        return plain + decryptor.finalize()
    except InvalidTag:
        msg = "The tag does not match: a wrong key, or a changed message"
        raise AuthenticationError(msg) from None
