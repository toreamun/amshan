"""
Construct declarations for COSEM data types and the DLMS data-notification message.

Meters push their readings with the DataNotification service, an unconfirmed service
the server uses to push data (Green Book Ed. 9, 9.3.10). In an HDLC frame the message
follows the LLC header E6 E7 00: destination LSAP 0xE6, source LSAP 0xE6 or 0xE7 and
LLC quality 0x00 (Green Book Ed. 9, 8.3.2). The decoders read these three octets but
do not check them.

Each value starts with a tag giving its data type (Blue Book Ed. 13, 4.1.5, table 2).

A date-time is twelve octets: year, month, day of month, day of week, hour, minute,
second, hundredths, the deviation in minutes from local time to UTC, and the clock
status (Blue Book Ed. 13, 4.1.6.1). The deviation is read so that UTC is local time
plus the deviation: CET is -60, as meters that send a deviation do in winter. 0xFF
(0xFFFF for the year, 0x8000 for the deviation) means "not specified" and is read as
None. A date-time has no datetime (None) when year, month, day, hour, minute or second
is not specified or a special value for daylight saving and the last days of the month
(repeated dates or times, not a point in time), when a part is out of range, when the
date does not exist, or when the clock status says the value is invalid (bit 0); a
doubtful value (bit 1) keeps its time. The day of week is not checked. The datetime
has no time zone when the deviation is not specified. In the data-notification header,
null-data instead of the date-time is read as None.

A register value has a scaler, the power of ten to multiply by, and a unit (Blue Book
Ed. 13, 4.3.2).

Not all data types are supported; see ``CommonDataTypes``.

See docs/references.md for the documents referred to.
"""

from __future__ import annotations

import datetime
import logging
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import construct

from han._deprecation import renamed_names

__all__ = [
    "ApduTag",
    "Boolean",
    "CommonDataTypes",
    "DateTime",
    "DoubleLong",
    "DoubleLongUnsigned",
    "Integer",
    "Long",
    "Long64",
    "Long64Unsigned",
    "LongInvokeIdAndPriority",
    "LongUnsigned",
    "NullData",
    "ObisCode",
    "OctetStringText",
    "PhysicalUnits",
    "Unsigned",
    "VisibleString",
    "get_llc_pdu_struct",
]


_LOGGER = logging.getLogger(__name__)

# Blue Book Ed. 13, 4.1.5, table 2 (Common data types)
# NOTE: Not all types are defined here
CommonDataTypes = construct.Enum(
    construct.Int8ub,
    null_data=0,
    array=1,
    structure=2,
    boolean=3,  # TRUE or FALSE
    double_long=5,  # Integer32 [-2 147 483 648...2 147 483 647]
    double_long_unsigned=6,  # Unsigned32 [0...4 294 967 295]
    octet_string=9,  # An ordered sequence of octets (8 bit bytes)
    visible_string=10,  # An ordered sequence of ASCII characters
    integer=15,  # Integer8 [-128...127]
    long=16,  # Integer16 [-32 768...32 767]
    unsigned=17,  # Unsigned8 [0...255]
    long_unsigned=18,  # Unsigned16 [0...65 535]
    long64=20,  # Integer64 [-2^63...2^63-1]
    long64_unsigned=21,  # Unsigned64 [0...2^64-1]
    enum=22,  # as PhysicalUnits
)

# Blue Book Ed. 13, 4.3.2, table 4 (Enumerated values for physical units)
# NOTE: Not all values are defined here
PhysicalUnits = construct.Enum(
    construct.Int8ub, W=27, var=29, Wh=30, varh=32, A=33, V=35
)

# Integer8 [-128...127]
Integer = construct.Int8sb

# Integer16 [-32 768...32 767]
Long = construct.Int16sb

# Unsigned16 [0...65 535]
LongUnsigned = construct.Int16ub

# Unsigned32 [0...4 294 967 295]
DoubleLongUnsigned = construct.Int32ub

# Integer32 [-2 147 483 648...2 147 483 647]
DoubleLong = construct.Int32sb

# Unsigned8 [0...255]
Unsigned = construct.Int8ub

# Integer64 [-2^63...2^63-1]
Long64 = construct.Int64sb

# Unsigned64 [0...2^64-1]
Long64Unsigned = construct.Int64ub

# Encoded as one octet; Blue Book Ed. 13, 4.1.5, table 2 gives only the values TRUE and
# FALSE. 0 is read as FALSE and any other value as TRUE. Not read by Field: no meter we
# know of sends it, and a boolean where a number is expected would be taken as 0 or 1.
Boolean = construct.Flag

VisibleString = construct.PascalString(construct.Int8ub, "ASCII")

OctetStringText = construct.FocusedSeq(
    "value",
    "length" / construct.Int8ub,
    "value" / construct.PaddedString(construct.this.length, "ASCII"),
)

# COSEM date and time (Blue Book Ed. 13, 4.1.6.1): 0xFF in a one-octet part, 0xFFFF in
# the year and 0x8000 in the deviation (read as a signed long, -0x8000) mean "not
# specified".
_NOT_SPECIFIED = 0xFF
_YEAR_NOT_SPECIFIED = 0xFFFF
_DEVIATION_NOT_SPECIFIED = -0x8000
# Special values: month 0xFD daylight saving end and 0xFE daylight saving begin; day of
# month 0xFD the second last and 0xFE the last day of the month.
_SPECIAL_MONTHS_AND_DAYS = (0xFD, 0xFE)
_DATE_TIME_PARTS = (
    "year",
    "month",
    "day_of_month",
    "hour",
    "minute",
    "second",
    "hundredths_of_second",
    "deviation",
)

ObisCode = construct.ExprAdapter(
    construct.Int8ub[6],
    decoder=lambda obj, _ctx: ".".join(f"{b}" for b in obj),
    encoder=lambda obj, _ctx: [int(part) for part in obj.split(".")],
)


def _optional(subcon: Any, not_specified: int) -> Any:
    """Read the value not_specified as None."""
    return construct.ExprAdapter(
        subcon,
        decoder=lambda obj, _ctx: obj if obj != not_specified else None,
        encoder=lambda obj, _ctx: obj if obj is not None else not_specified,
    )


OptionalDateTimeByte = _optional(construct.Int8ub, _NOT_SPECIFIED)


def _allowed(value: int | None, low: int, high: int, *special: int) -> bool:
    return value is None or low <= value <= high or value in special


def _in_range(ctx: construct.Container) -> bool:
    """Return whether the parts of a date-time are in the ranges of 4.1.6.1.

    The day of week is not checked: it is not needed for the time. The year, "0…big" in
    4.1.6.1, is limited to the years Python can hold.
    """
    return (
        _allowed(ctx.year, datetime.MINYEAR, datetime.MAXYEAR)
        and _allowed(ctx.month, 1, 12, *_SPECIAL_MONTHS_AND_DAYS)
        and _allowed(ctx.day_of_month, 1, 31, *_SPECIAL_MONTHS_AND_DAYS)
        and _allowed(ctx.hour, 0, 23)
        and _allowed(ctx.minute, 0, 59)
        and _allowed(ctx.second, 0, 59)
        and _allowed(ctx.hundredths_of_second, 0, 99)
        and _allowed(ctx.deviation, -720, 720)
    )


def _to_datetime(ctx: construct.Container) -> datetime.datetime | None:
    """Return the point in time of a date-time, or None when it is not one.

    It is not one when the clock status says the value is invalid (as with a clock that
    is not set), when year, month, day of month, hour, minute or second is not
    specified, when month or day of month is a special value (a pattern for repeated
    dates or times), when a part is out of range, or when the date does not exist or
    is out of the years Python can hold. The datetime has no time zone when the
    deviation is not specified, and hundredths not specified are taken as 0.
    """
    parts = (ctx.year, ctx.month, ctx.day_of_month, ctx.hour, ctx.minute, ctx.second)
    if (
        any(part is None for part in parts)
        or ctx.month in _SPECIAL_MONTHS_AND_DAYS
        or ctx.day_of_month in _SPECIAL_MONTHS_AND_DAYS
        or not _in_range(ctx)
        or (ctx.clock_status is not None and ctx.clock_status.invalid_value)
    ):
        return None
    try:
        return datetime.datetime(
            ctx.year,
            ctx.month,
            ctx.day_of_month,
            ctx.hour,
            ctx.minute,
            ctx.second,
            ctx.hundredths_of_second * 10000
            if ctx.hundredths_of_second is not None
            else 0,
            datetime.timezone(datetime.timedelta(minutes=-ctx.deviation))
            if ctx.deviation is not None
            else None,
        )
    except ValueError:  # a date that does not exist, such as 30 February
        return None


# Blue Book Ed. 13, 4.1.6.1 (Date and time formats)
DateTime = construct.Struct(
    construct.Const(0x0C, construct.Int8ub),  # expect length 12
    "year" / _optional(construct.Int16ub, _YEAR_NOT_SPECIFIED),
    "month" / OptionalDateTimeByte,
    "day_of_month" / OptionalDateTimeByte,
    "day_of_week" / OptionalDateTimeByte,
    "hour" / OptionalDateTimeByte,
    "minute" / OptionalDateTimeByte,
    "second" / OptionalDateTimeByte,
    "hundredths_of_second" / OptionalDateTimeByte,
    "deviation"
    / _optional(construct.Int16sb, _DEVIATION_NOT_SPECIFIED)
    * ("Range -720...+720 in minutes of local time to UTC. 0x8000 = not specified"),
    "clock_status_byte" / construct.Peek(construct.Int8ub),
    # Bit 0 (least significant) is "invalid value" and bit 7 "daylight saving active"
    # (4.1.6.1). BitStruct reads the most significant bit first, so the fields are listed
    # from bit 7 down to bit 0. 0xFF means "not specified".
    "clock_status"
    / construct.If(
        construct.this.clock_status_byte != _NOT_SPECIFIED,
        construct.BitStruct(
            "daylight_saving_active"
            / construct.BitsInteger(1)
            * "Flag set to true: the transmitted time contains the daylight saving deviation (summer time).",
            construct.BitsInteger(3),
            "invalid_clock_status"
            / construct.BitsInteger(1)
            * (
                "This bit indicates that at least one bit of the clock status is invalid. "
                "Some bits may be correct. The exact meaning shall be explained in the "
                "manufacturer's documentation."
            ),
            "different_clock_base"
            / construct.BitsInteger(1)
            * (
                "Bit is set if the basic timing information for the clock at the actual moment "
                "is taken from a timing source different from the source specified in clock_base."
            ),
            "doubtful_value"
            / construct.BitsInteger(1)
            * (
                "Time could be recovered after an incident but the value cannot be guaranteed. "
                "Detailed conditions are manufacturer specific. For a valid status, bit 1 shall "
                "not be set if bit 0 is set."
            ),
            "invalid_value"
            / construct.BitsInteger(1)
            * (
                "Time could not be recovered after an incident. Detailed conditions are "
                "manufacturer specific (for example after the power to the clock has been "
                "interrupted). For a valid status, bit 0 shall not be set if bit 1 is set."
            ),
        ),
    ),
    construct.If(construct.this.clock_status_byte == _NOT_SPECIFIED, construct.Int8ub),
    # None when the date-time is not a point in time; see _to_datetime.
    "datetime" / construct.Computed(_to_datetime),
)

# A date-time in an octet-string read by Field, where it must be told from text: one with
# all parts in range is a date-time; otherwise the octet-string is tried as text, and
# when it is not ASCII, as a date-time that is not a point in time. Printable text is
# never taken as a date-time, as its month octet is never 1 to 12 or 0xFD to 0xFF.
_DateTimeOrText = construct.Select(
    construct.ExprValidator(DateTime, lambda obj, _ctx: _in_range(obj)),
    OctetStringText,
    DateTime,
)


# Null-data octets in place of objects a Kamstrup meter does not have (Kamstrup
# 5512-2441, 2.9), read greedily after each element.
NullData: construct.Struct = construct.Struct(
    "_null_peek" / construct.Peek(CommonDataTypes),
    "value"
    / construct.If(
        CommonDataTypes.null_data == construct.this._null_peek,
        construct.GreedyRange(
            construct.Const(CommonDataTypes.null_data, CommonDataTypes)
        ),
    ),
)


def _date_time_value(value: Any) -> datetime.datetime | None:
    """Return the time of a COSEM date-time value, or None when it is not a point in time.

    A doubtful time (clock status bit 1) is returned. It, and a date-time that is not a
    point in time, are logged at debug level with the reason. Raise ValueError when the
    value is not a date-time at all, such as a number in the place of the meter time.
    """
    if not isinstance(value, construct.Container) or "datetime" not in value:
        msg = f"Not a COSEM date-time: {value!r}"
        raise ValueError(msg)
    time: datetime.datetime | None = value.datetime
    if time is None or (value.clock_status and value.clock_status.doubtful_value):
        _LOGGER.debug(
            "Date-time %s: %s, clock status %s",
            _why_left_out(value) if time is None else "is doubtful",
            tuple(value[part] for part in _DATE_TIME_PARTS),
            value.clock_status_byte,
        )
    return time


def _why_left_out(value: construct.Container) -> str:
    """Return why a date-time has no point in time, for the debug log."""
    if value.clock_status is not None and value.clock_status.invalid_value:
        reason = "clock status says invalid"
    elif not _in_range(value):
        reason = "a part is out of range"
    elif any(value[part] is None for part in _DATE_TIME_PARTS[:6]) or (
        value.month in _SPECIAL_MONTHS_AND_DAYS
        or value.day_of_month in _SPECIAL_MONTHS_AND_DAYS
    ):
        reason = "is a pattern (a part not specified or a special value)"
    else:
        reason = "the date does not exist"
    return f"left out, {reason}"


# field types

# The integer types by type code, read by Field and by _integer_of_type. enum is not
# among them: it is read only as the unit of a scaler-unit structure.
_INTEGER_TYPES = {
    CommonDataTypes.integer: Integer,
    CommonDataTypes.unsigned: Unsigned,
    CommonDataTypes.long: Long,
    CommonDataTypes.long_unsigned: LongUnsigned,
    CommonDataTypes.double_long: DoubleLong,
    CommonDataTypes.double_long_unsigned: DoubleLongUnsigned,
    CommonDataTypes.long64: Long64,
    CommonDataTypes.long64_unsigned: Long64Unsigned,
}


def _integer_of_type(type_code: Any) -> Any:
    """Return a construct reading an integer of the COSEM type given by type_code; any other type fails."""
    return construct.Switch(type_code, _INTEGER_TYPES, default=construct.Error)


def _type_code_to_type(
    type_code: construct.Enum,
) -> Any:
    """Map COSEM common data type codes to type."""
    return construct.Switch(
        type_code,
        {
            # Only the tag: null-data is the value of an object that is not there.
            CommonDataTypes.null_data: construct.Pass,
            **_INTEGER_TYPES,
            CommonDataTypes.octet_string: _DateTimeOrText,
            CommonDataTypes.visible_string: VisibleString,
        },
        default=construct.Error,
    )


Field = construct.FocusedSeq(
    "value",
    "content_type" / CommonDataTypes,
    "value" / _type_code_to_type(construct.this.content_type),
)

ObisCodeOctetStringField = construct.FocusedSeq(
    "code",
    construct.Const(
        CommonDataTypes.octet_string, CommonDataTypes
    ),  # expect octet string (bytes)
    construct.Const(6, construct.Int8ub),  # expect length 6
    "code" / ObisCode,
)

VisibleStringField = construct.FocusedSeq(
    "value",
    construct.Const(
        CommonDataTypes.visible_string, CommonDataTypes
    ),  # An ordered sequence of ASCII characters
    "value" / VisibleString,
)

OctetStringTextField = construct.FocusedSeq(
    "value",
    construct.Const(
        CommonDataTypes.octet_string, CommonDataTypes
    ),  # expect octet string (bytes)
    "value" / OctetStringText,
)

IntegerField = construct.FocusedSeq(
    "value",
    construct.Const(CommonDataTypes.integer, CommonDataTypes),  # expect integer
    "value" / Integer,
)

DoubleLongUnsignedField = construct.FocusedSeq(
    "value",
    construct.Const(CommonDataTypes.double_long_unsigned, CommonDataTypes),
    "value" / DoubleLongUnsigned,
)

UnitField = construct.FocusedSeq(
    "value",
    construct.Const(CommonDataTypes.enum, CommonDataTypes),  # expect enum
    "value" / PhysicalUnits,
)

Scaler = construct.Struct(
    "exponent"
    / IntegerField,  # This is the exponent (to the base of 10) of the multiplication factor.
    "scale" / construct.Computed(lambda ctx: Decimal(10) ** ctx.exponent),
)

ScalerUnitField = construct.Struct(
    construct.Const(CommonDataTypes.structure, CommonDataTypes),  # expect structure
    construct.Const(2, construct.Int8ub),  # expect length 2
    "scaler" / Scaler,
    "unit" / UnitField,
)

DateTimeField = construct.FocusedSeq(
    "value",
    construct.Const(CommonDataTypes.octet_string, CommonDataTypes),
    "value" / DateTime,
)

OptionalDateTimeField = construct.FocusedSeq(
    "value",
    "content_type" / CommonDataTypes,
    construct.Check(
        lambda ctx: (
            ctx.content_type
            in (CommonDataTypes.null_data, CommonDataTypes.octet_string)
        )
    ),
    "value"
    / construct.If(construct.this.content_type != CommonDataTypes.null_data, DateTime),
)


LongInvokeIdAndPriority = construct.BitStruct(
    "invoke_id" / construct.BitsInteger(24),
    construct.Padding(4),
    "self_descriptive"
    / construct.Enum(construct.BitsInteger(1), NotSelfDescriptive=0, SelfDescriptive=1),
    "processing_option"
    / construct.Enum(construct.BitsInteger(1), ContinueOnError=0, BreakOnError=1),
    "service_class"
    / construct.Enum(construct.BitsInteger(1), Unconfirmed=0, Confirmed=1),
    "priority" / construct.Enum(construct.BitsInteger(1), Normal=0, High=1),
)

ApduTag = construct.Enum(construct.Int8ub, data_notification=0x0F)

# The tag of a general-glo-ciphering APDU: another xDLMS APDU protected with the global
# key, authenticated, encrypted or both (Green Book Ed. 9, 9.2.7.2.4.7). Kamstrup meters
# may send their push lists this way (Kamstrup 5512-2584, 6). The tag value is not in
# the excerpt (Green Book Ed. 9); it is the value in Gurux DLMS.
_GENERAL_GLO_CIPHERING = 0xDB


def _is_general_glo_ciphering(payload: bytes) -> bool:
    """Return whether the payload starts with the tag of a general-glo-ciphering APDU.

    The APDU may follow an LLC header (E6, E6 or E7, 00; Green Book Ed. 9, 8.3.2), as in
    an HDLC frame. The decoders check neither the tag nor the LLC header, so this is the
    only place an encrypted message is told apart.
    """
    return payload.startswith(_GENERAL_GLO_CIPHERING_STARTS)


_GENERAL_GLO_CIPHERING_STARTS = tuple(
    llc + bytes((_GENERAL_GLO_CIPHERING,))
    for llc in (b"", b"\xe6\xe6\x00", b"\xe6\xe7\x00")
)


def _get_apdu_struct(notification_body: construct.Struct) -> construct.Struct:
    return construct.Struct(
        "Tag" / ApduTag,
        "LongInvokeIdAndPriority" / LongInvokeIdAndPriority,
        "_datetimestartbyte" / construct.Peek(CommonDataTypes),
        "DateTime"
        / construct.Switch(
            construct.this._datetimestartbyte,
            {
                # Null-data instead of the time (the meter sends no time): the tag
                # octet is the whole value and is read as None.
                CommonDataTypes.null_data: _optional(construct.Byte, 0),
                CommonDataTypes.octet_string: DateTimeField,
            },
            default=DateTime,
        ),
        "notification_body" / notification_body,
    )


def get_llc_pdu_struct(notification_body: construct.Struct) -> construct.Struct:
    """Get a LLC PDU struct wrapping supplied notification body."""
    return construct.Struct(
        "dsap" / construct.Int8ub,
        "ssap" / construct.Int8ub,
        "control" / construct.Int8ub,
        "information" / _get_apdu_struct(notification_body),
    )


# Misspelled names, kept until amshan 3.0.
if TYPE_CHECKING:
    OctedStringText = OctetStringText
    ObisCodeOctedStringField = ObisCodeOctetStringField
    OctedStringTextField = OctetStringTextField
else:
    __getattr__ = renamed_names(
        __name__,
        {
            "OctedStringText": (f"{__name__}.OctetStringText", OctetStringText),
            "ObisCodeOctedStringField": (
                f"{__name__}.ObisCodeOctetStringField",
                ObisCodeOctetStringField,
            ),
            "OctedStringTextField": (
                f"{__name__}.OctetStringTextField",
                OctetStringTextField,
            ),
        },
    )
