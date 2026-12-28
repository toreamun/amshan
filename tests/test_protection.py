"""Read protected (encrypted or authenticated) messages with the keys of the meter."""

import sys

import pytest

# The messages of the tests are built with cryptography
pytest.importorskip("cryptography")

from han import protection
from han.protection import (
    AuthenticationError,
    KeySet,
    MalformedProtectionError,
    NotAuthenticatedError,
    ProtectionError,
    ProtectionInfo,
    ProtectionMethod,
    SecurityKeys,
    UnsupportedProtectionError,
    describe_protection,
    unprotect,
)

from . import frames

KEYS = SecurityKeys(frames.ENCRYPTION_KEY, authentication_key=frames.AUTHENTICATION_KEY)
ONLY_ENCRYPTION_KEY = SecurityKeys(frames.ENCRYPTION_KEY)
OTHER_KEY = bytes(range(16, 32))

# A data-notification, as a meter pushes it
APDU = frames.data_notification(frames.double_long_unsigned(1234))[3:]
LLC_HEADERS = [
    pytest.param(frames.LLC, id="LLC E6 E7 00"),
    pytest.param(b"\xe6\xe6\x00", id="LLC E6 E6 00"),
    pytest.param(b"", id="without LLC"),
]


def _apdu(content: bytes) -> bytes:
    """Return a general-glo-ciphering APDU with the content after its length."""
    return (
        b"\xdb\x08" + frames.SYSTEM_TITLE + frames.axdr_length(len(content)) + content
    )


def _with_security_control(apdu: bytes, security_control: int) -> bytes:
    """Return the APDU with another security control octet (a short length)."""
    return apdu[:11] + bytes([security_control]) + apdu[12:]


# describe_protection


@pytest.mark.parametrize("llc", LLC_HEADERS)
def test_protection_is_described_without_keys(llc: bytes) -> None:
    payload = llc + frames.ciphered(APDU, invocation_counter=7)

    assert describe_protection(payload) == ProtectionInfo(
        method=ProtectionMethod.GENERAL_GLO_CIPHERING,
        system_title=frames.SYSTEM_TITLE,
        manufacturer_id="KAM",
        invocation_counter=7,
        security_suite=0,
        authenticated=True,
        encrypted=True,
        key_set=KeySet.UNICAST,
        compressed=False,
        supported=True,
    )


def test_enums_of_the_description_are_enums() -> None:
    """A StrEnum compares equal to its text: the type is checked on its own."""
    info = describe_protection(frames.ciphered(APDU, security_control=0x70))

    assert info is not None
    assert type(info.method) is ProtectionMethod
    assert type(info.key_set) is KeySet


@pytest.mark.parametrize(
    ("security_control", "fields"),
    [
        (0x20, {"authenticated": False, "encrypted": True}),
        (0x10, {"authenticated": True, "encrypted": False}),
        (0x71, {"security_suite": 1, "key_set": KeySet.BROADCAST}),
    ],
)
def test_security_control_is_described(
    security_control: int, fields: dict[str, object]
) -> None:
    info = describe_protection(frames.ciphered(APDU, security_control=security_control))

    assert info is not None
    for name, value in fields.items():
        assert getattr(info, name) == value
    assert info.supported


@pytest.mark.parametrize(
    "security_control",
    [
        pytest.param(0x32, id="suite 2, AES-GCM-256"),
        pytest.param(0x3F, id="reserved suite"),
        pytest.param(0x39, id="suite 9"),
        pytest.param(0x3D, id="suite 13"),
        pytest.param(0xB0, id="compressed"),
        pytest.param(0x00, id="neither authenticated nor encrypted"),
    ],
)
def test_protection_that_is_not_read_is_described_as_not_readable(
    security_control: int,
) -> None:
    apdu = _with_security_control(frames.ciphered(APDU), security_control)

    info = describe_protection(apdu)

    assert info is not None
    assert not info.supported
    assert info.compressed == bool(security_control & 0x80)
    assert info.security_suite == security_control & 0x0F


def test_system_title_is_bytes_also_from_a_bytearray() -> None:
    """ProtectionInfo is frozen: a field must not change with the payload."""
    payload = bytearray(frames.ciphered(APDU))  # as from a reader that builds frames

    info = describe_protection(payload)  # type: ignore[arg-type]

    assert info is not None
    assert type(info.system_title) is bytes


def test_manufacturer_is_none_when_the_title_has_no_letters() -> None:
    info = describe_protection(frames.ciphered(APDU, system_title=bytes(8)))

    assert info is not None
    assert info.manufacturer_id is None


def test_system_title_of_no_octets_is_read() -> None:
    # As in the encrypted P1 readouts of Stoen: the initialization vector has 8 zero
    # octets in place of the title
    payload = frames.ciphered(APDU, system_title=b"")

    info = describe_protection(payload)
    unprotected = unprotect(payload, KEYS)

    assert info is not None
    assert info.system_title == b""
    assert info.manufacturer_id is None
    assert info.supported
    assert unprotected.verified
    assert unprotected.content == APDU


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(b"", id="empty"),
        pytest.param(APDU, id="data-notification"),
        pytest.param(frames.LLC + APDU, id="data-notification with LLC"),
        pytest.param(b"/KFM5KAIFA-METER\r\n", id="P1"),
    ],
)
def test_message_that_is_not_protected_is_not_described(payload: bytes) -> None:
    assert describe_protection(payload) is None


# unprotect


@pytest.mark.parametrize("llc", LLC_HEADERS)
@pytest.mark.parametrize(
    "security_control",
    [
        pytest.param(0x30, id="authenticated and encrypted"),
        pytest.param(0x10, id="authenticated"),
        # Security suite 1 ciphers with AES-GCM-128, as suite 0
        pytest.param(0x31, id="suite 1"),
        # Bit 6 says the broadcast key is used: the key given is used all the same
        pytest.param(0x70, id="broadcast key, authenticated and encrypted"),
        pytest.param(0x50, id="broadcast key, authenticated"),
    ],
)
def test_authenticated_content_is_given_back_verified(
    llc: bytes, security_control: int
) -> None:
    payload = llc + frames.ciphered(APDU, security_control=security_control)

    unprotected = unprotect(payload, KEYS)

    assert unprotected.content == APDU
    assert unprotected.verified
    assert unprotected.protection == describe_protection(payload)


@pytest.mark.parametrize("security_control", [0x20, 0x21, 0x60])
def test_content_only_encrypted_is_given_back_not_verified(
    security_control: int,
) -> None:
    ciphered = frames.ciphered(APDU, security_control=security_control)

    unprotected = unprotect(ciphered, ONLY_ENCRYPTION_KEY)

    assert unprotected.content == APDU
    assert not unprotected.verified


@pytest.mark.parametrize("security_control", [0x30, 0x10])
def test_tag_is_not_checked_without_the_authentication_key(
    security_control: int,
) -> None:
    """Some grid companies give only the encryption key."""
    ciphered = frames.ciphered(
        APDU, security_control=security_control, authentication_key=OTHER_KEY
    )

    unprotected = unprotect(ciphered, ONLY_ENCRYPTION_KEY)

    assert unprotected.content == APDU
    assert not unprotected.verified


@pytest.mark.parametrize("llc", [frames.LLC, b"\xe6\xe6\x00"])
def test_content_is_given_back_without_an_llc_header(llc: bytes) -> None:
    unprotected = unprotect(frames.ciphered(llc + APDU), KEYS)

    assert unprotected.content == APDU


def test_content_that_is_not_an_apdu_is_given_back() -> None:
    """Luxembourg meters send their P1 telegram encrypted as general-glo-ciphering."""
    telegram = b"/Lux5\\253663629_D\r\n\r\n1-0:1.7.0(01.193*kW)\r\n!"

    unprotected = unprotect(frames.ciphered(telegram), KEYS)

    assert unprotected.content == telegram


def test_protection_inside_the_content_is_given_back() -> None:
    """One layer is taken off: no meter is known to protect its messages twice."""
    inner = frames.ciphered(APDU, invocation_counter=2)

    unprotected = unprotect(frames.ciphered(inner, invocation_counter=3), KEYS)

    assert unprotected.content == inner
    assert unprotected.verified


def test_content_not_verified_is_given_back_when_it_begins_as_protection() -> None:
    """With a wrong key and no authentication key the content is noise, and noise may
    begin as a protected APDU: it is not taken for a malformed one."""
    content = b"\xdb\x07noise"

    unprotected = unprotect(
        frames.ciphered(content, security_control=0x20), ONLY_ENCRYPTION_KEY
    )

    assert unprotected.content == content
    assert not unprotected.verified


# Green Book Ed. 11, 9.2.7.2.4.10, table 48, with the keys of the tests. The example is
# a glo-get-request: here the same security header and text in a general-glo-ciphering
# APDU, with the system title of the example.
GREEN_BOOK_SYSTEM_TITLE = bytes.fromhex("4D4D4D0000BC614E")
GREEN_BOOK_PLAINTEXT = bytes.fromhex("C0010000080000010000FF0200")


@pytest.mark.parametrize(
    ("security_header_and_text", "verified"),
    [
        pytest.param(
            "10 01234567 C0010000080000010000FF0200 06725D910F9221D263877516",
            True,
            id="authenticated",
        ),
        pytest.param("20 01234567 411312FF935A47566827C467BC", False, id="encrypted"),
        pytest.param(
            "30 01234567 411312FF935A47566827C467BC 7D825C3BE4A77C3FCC056B6B",
            True,
            id="authenticated and encrypted",
        ),
    ],
)
def test_example_of_the_green_book_is_read(
    security_header_and_text: str, verified: bool
) -> None:
    """Checked against the standard, not only against messages built by the tests."""
    content = bytes.fromhex(security_header_and_text)
    apdu = b"\xdb\x08" + GREEN_BOOK_SYSTEM_TITLE + bytes([len(content)]) + content
    keys = KEYS if verified else ONLY_ENCRYPTION_KEY

    unprotected = unprotect(apdu, keys)

    assert unprotected.content == GREEN_BOOK_PLAINTEXT
    assert unprotected.verified is verified


@pytest.mark.parametrize("security_control", [0x30, 0x10])
@pytest.mark.parametrize(
    "keys",
    [
        pytest.param(
            SecurityKeys(frames.ENCRYPTION_KEY, authentication_key=OTHER_KEY),
            id="other AK",
        ),
        pytest.param(
            SecurityKeys(OTHER_KEY, authentication_key=frames.AUTHENTICATION_KEY),
            id="other EK",
        ),
    ],
)
def test_wrong_key_fails_the_tag(security_control: int, keys: SecurityKeys) -> None:
    ciphered = frames.ciphered(APDU, security_control=security_control)

    with pytest.raises(AuthenticationError):
        unprotect(ciphered, keys)


def test_changed_ciphertext_fails_the_tag() -> None:
    ciphered = bytearray(frames.ciphered(APDU))
    ciphered[-14] ^= 0x01

    with pytest.raises(AuthenticationError):
        unprotect(bytes(ciphered), KEYS)


@pytest.mark.parametrize("bit", [0x40, 0x01])
def test_changed_security_control_fails_the_tag(bit: int) -> None:
    """The security control octet is authenticated, also the key set and the suite."""
    ciphered = bytearray(frames.ciphered(APDU))
    ciphered[11] ^= bit

    with pytest.raises(AuthenticationError):
        unprotect(bytes(ciphered), KEYS)


@pytest.mark.parametrize("security_control", [0x20, 0x21])
def test_message_without_tag_fails_when_the_authentication_key_is_given(
    security_control: int,
) -> None:
    """Else a message could be changed and sent without its tag, which is not checked.

    Encryption only is GCM without the tag, so the ciphertext of an authenticated
    message is read the same with the security control octet changed.
    """
    authenticated = frames.ciphered(APDU)
    stripped = (
        authenticated[:10]
        + bytes([authenticated[10] - 12, security_control])
        + authenticated[12:-12]
    )

    with pytest.raises(NotAuthenticatedError, match="authentication key"):
        unprotect(stripped, KEYS)
    assert unprotect(stripped, ONLY_ENCRYPTION_KEY).content == APDU


def test_long_content_has_a_long_length() -> None:
    """A length of 128 octets or more has its octet count first (A-XDR)."""
    apdu = frames.data_notification(
        frames.structure(frames.octet_string("x" * 200), frames.octet_string("y" * 200))
    )[3:]
    ciphered = frames.ciphered(apdu)
    assert ciphered[10] == 0x82

    assert unprotect(ciphered, KEYS).content == apdu


@pytest.mark.parametrize(
    "security_control",
    [
        pytest.param(0x32, id="suite 2, AES-GCM-256"),
        pytest.param(0x3F, id="reserved suite"),
        pytest.param(0x39, id="suite 9"),
        pytest.param(0xB0, id="compressed"),
        pytest.param(0x00, id="neither authenticated nor encrypted"),
    ],
)
def test_protection_that_is_not_read_is_unsupported(security_control: int) -> None:
    apdu = _with_security_control(frames.ciphered(APDU), security_control)

    with pytest.raises(UnsupportedProtectionError):
        unprotect(apdu, KEYS)


def _with_title_length(length: int) -> bytes:
    """Return a protected APDU, consistent but for the length of its system title."""
    apdu = bytearray(frames.ciphered(APDU))
    apdu[1] = length
    return bytes(apdu)


# Each with a word of the error, so that it is refused for the reason named
MALFORMED = [
    pytest.param(
        frames.ciphered(APDU)[:-1], "after its length", id="shorter than its length"
    ),
    pytest.param(
        frames.ciphered(APDU) + b"\x00", "after its length", id="longer than its length"
    ),
    pytest.param(frames.ciphered(APDU)[:12], "after its length", id="only the header"),
    pytest.param(_with_title_length(7), "system title of 7", id="title of 7"),
    pytest.param(_with_title_length(16), "system title of 16", id="title of 16"),
    pytest.param(
        b"\xdb\x08" + bytes(8) + b"\x84\x00\x00\x00\x05\x20" + bytes(4),
        "length of 4 octets",
        id="length of 4 octets",
    ),
    pytest.param(
        b"\xdb\x08" + bytes(8) + b"\x80" + bytes(128),
        "length of 0 octets",
        id="length of 0 octets",
    ),
    pytest.param(
        _apdu(b"\x30" + bytes(4) + bytes(11)),
        "shorter than its tag",
        id="shorter than the tag",
    ),
    pytest.param(
        _apdu(b"\x20" + bytes(3)), "no security header", id="no invocation counter"
    ),
    pytest.param(b"\xdb\x08" + bytes(8), "before its length", id="no length"),
    pytest.param(
        b"\xdb\x08" + bytes(8) + b"\x82\x01",
        "inside its length",
        id="ends in the length",
    ),
    pytest.param(b"\xdb", "before its system title", id="only the tag"),
    pytest.param(
        b"\xdb\x08" + bytes(4), "before its length", id="ends in the system title"
    ),
]


@pytest.mark.parametrize(("payload", "says"), MALFORMED)
def test_malformed_protection_is_refused(payload: bytes, says: str) -> None:
    with pytest.raises(MalformedProtectionError, match=says):
        unprotect(payload, KEYS)
    with pytest.raises(MalformedProtectionError, match=says):
        describe_protection(payload)


@pytest.mark.parametrize("payload", [b"", APDU, frames.LLC + APDU])
def test_message_that_is_not_protected_is_malformed_protection(payload: bytes) -> None:
    with pytest.raises(MalformedProtectionError, match="not protected"):
        unprotect(payload, KEYS)


def test_errors_are_value_errors() -> None:
    """A caller that takes ValueError as a message it cannot read can go on doing so."""
    assert issubclass(ProtectionError, ValueError)
    for error in (
        AuthenticationError,
        UnsupportedProtectionError,
        MalformedProtectionError,
    ):
        assert issubclass(error, ProtectionError)
    # A caller that takes AuthenticationError as wrong keys can go on doing so
    assert issubclass(NotAuthenticatedError, AuthenticationError)


# SecurityKeys


@pytest.mark.parametrize("length", [0, 15, 17, 32])
def test_key_of_another_length_is_refused(length: int) -> None:
    with pytest.raises(ValueError, match=r"encryption key.*16"):
        SecurityKeys(bytes(length))
    with pytest.raises(ValueError, match=r"authentication key.*16"):
        SecurityKeys(frames.ENCRYPTION_KEY, authentication_key=bytes(length))


@pytest.mark.parametrize("encryption_key", [None, "000102030405060708090a0b0c0d0e0f"])
def test_encryption_key_that_is_not_bytes_is_refused(encryption_key: object) -> None:
    """Only the authentication key may be left out, and a key in hex has from_hex."""
    with pytest.raises(TypeError, match="encryption key"):
        SecurityKeys(encryption_key)  # type: ignore[arg-type]


def test_authentication_key_is_given_by_keyword() -> None:
    with pytest.raises(TypeError):
        SecurityKeys(frames.ENCRYPTION_KEY, frames.AUTHENTICATION_KEY)  # type: ignore[call-arg]


def test_keys_from_hex_take_blanks_and_either_case() -> None:
    keys = SecurityKeys.from_hex(
        "00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F",
        authentication_key="d0d1d2d3d4d5d6d7d8d9dadbdcdddedf",
    )

    assert keys == KEYS
    assert SecurityKeys.from_hex("000102030405060708090a0b0c0d0e0f") == (
        ONLY_ENCRYPTION_KEY
    )


@pytest.mark.parametrize("text", ["", "xyz", "00" * 15, "0" * 31])
def test_keys_from_hex_say_which_key_is_no_key(text: str) -> None:
    with pytest.raises(ValueError, match="encryption key"):
        SecurityKeys.from_hex(text)
    with pytest.raises(ValueError, match="authentication key"):
        SecurityKeys.from_hex(frames.ENCRYPTION_KEY.hex(), authentication_key=text)


def test_keys_are_not_shown_in_repr() -> None:
    """A key in a log or a traceback would give the meter's data to whoever reads it."""
    text = repr(KEYS) + str(KEYS)

    for key in (frames.ENCRYPTION_KEY, frames.AUTHENTICATION_KEY):
        assert key.hex() not in text.lower()
        assert repr(key) not in text
        assert str(list(key)) not in text


def test_public_names() -> None:
    assert set(protection.__all__) == {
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
    }


@pytest.mark.parametrize(
    ("security_control", "keys"),
    [
        (0x30, KEYS),
        # Only authenticated, the tag not checked: no cipher would be needed
        (0x10, ONLY_ENCRYPTION_KEY),
    ],
)
def test_unprotect_tells_which_extra_has_cryptography(
    security_control: int, keys: SecurityKeys, monkeypatch: pytest.MonkeyPatch
) -> None:
    ciphered = frames.ciphered(APDU, security_control=security_control)
    monkeypatch.setitem(sys.modules, "cryptography", None)
    monkeypatch.setitem(sys.modules, "cryptography.hazmat.primitives.ciphers", None)

    with pytest.raises(ModuleNotFoundError, match=r"amshan\[crypto\]"):
        unprotect(ciphered, keys)
