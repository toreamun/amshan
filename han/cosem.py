"""
Construct declarations for COSEM data types and the DLMS data-notification message.

Meters push their readings with the DataNotification service, an unconfirmed service
the server uses to push data (Green Book Ed. 9, 9.3.10). In an HDLC frame the message
follows the LLC header E6 E7 00: destination LSAP 0xE6, source LSAP 0xE6 or 0xE7 and
LLC quality 0x00 (Green Book Ed. 9, 8.3.2). The decoders read these three octets but
do not check them.

Each value starts with a tag giving its data type (Blue Book Ed. 13, 4.1.5, table 2).
A date-time is twelve octets: year, month, day of month, day of week, hour, minute,
second, hundredths, the deviation in minutes from local time to UTC (UTC is local
time plus the deviation, so CET is -60), and the clock status. 0xFF (0xFFFF for the
year, 0x8000 for the deviation) means "not specified" (Blue Book Ed. 13, 4.1.6.1).
Here hundredths, deviation and clock status may be not specified; hour, minute and
second are read as None when not specified, but such a date-time cannot be converted
yet. A register value has a scaler, the power of ten to multiply by, and a unit (Blue
Book Ed. 13, 4.3.2).

Not all data types are supported; see ``CommonDataTypes``.

See docs/references.md for the documents referred to.
"""

from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any

import construct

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

OctedStringText = construct.FocusedSeq(
    "value",
    "length" / construct.Int8ub,
    "value" / construct.PaddedString(construct.this.length, "ASCII"),
)

# COSEM date and time: 0xFF in an optional byte field (hour, minute, second, hundredths,
# clock status) and a deviation of -0x8000 mean «not specified».
NOT_SPECIFIED = 0xFF
DEVIATION_NOT_SPECIFIED = -0x8000

ObisCode = construct.ExprAdapter(
    construct.Int8ub[6],
    decoder=lambda obj, _ctx: ".".join(f"{b}" for b in obj),
    encoder=lambda obj, _ctx: [int(part) for part in obj.split(".")],
)

OptionalDateTimeByte = construct.ExprAdapter(
    construct.Int8ub,
    decoder=lambda obj, _ctx: obj if obj != NOT_SPECIFIED else None,
    encoder=lambda obj, _ctx: obj if obj is not None else NOT_SPECIFIED,
)

# Blue Book Ed. 13, 4.1.6.1 (Date and time formats)
DateTime = construct.Struct(
    construct.Const(0x0C, construct.Int8ub),  # expect length 12
    "year" / construct.Int16ub,
    "month" / construct.Int8ub,
    "day_of_month" / construct.Int8ub,
    "day_of_week" / construct.Int8ub,
    "hour" / OptionalDateTimeByte,
    "minute" / OptionalDateTimeByte,
    "second" / OptionalDateTimeByte,
    "hundredths_of_second" / OptionalDateTimeByte,
    "deviation"
    / construct.ExprAdapter(
        construct.Int16sb,
        decoder=lambda obj, _ctx: obj if obj != DEVIATION_NOT_SPECIFIED else None,
        encoder=lambda obj, _ctx: obj if obj is not None else DEVIATION_NOT_SPECIFIED,
    )
    * ("Range -720...+720 in minutes of local time to UTC. 0x8000 = not specified"),
    "clock_status_byte" / construct.Peek(OptionalDateTimeByte),
    "clock_status"
    / construct.If(
        # Known bug: always true, because OptionalDateTimeByte already decodes 0xFF to None,
        # so a clock status of 0xFF is parsed as all flags set.
        construct.this.clock_status_byte != NOT_SPECIFIED,
        # Known bug: 4.1.6.1 numbers the bits from bit 0 (least significant, invalid
        # value) to bit 7 (daylight saving active), but BitStruct reads the most
        # significant bit first, so these fields are in reverse order.
        construct.BitStruct(
            "invalid_value"
            / construct.BitsInteger(1)
            * (
                "Time could not be recovered after an incident. Detailed conditions are "
                "manufacturer specific (for example after the power to the clock has been "
                "interrupted). For a valid status, bit 0 shall not be set if bit 1 is set."
            ),
            "doubtful_value"
            / construct.BitsInteger(1)
            * (
                "Time could be recovered after an incident but the value cannot be guaranteed. "
                "Detailed conditions are manufacturer specific. For a valid status, bit 1 shall "
                "not be set if bit 0 is set."
            ),
            "different_clock_base"
            / construct.BitsInteger(1)
            * (
                "Bit is set if the basic timing information for the clock at the actual moment "
                "is taken from a timing source different from the source specified in clock_base."
            ),
            "invalid_clock_status"
            / construct.BitsInteger(1)
            * (
                "This bit indicates that at least one bit of the clock status is invalid. "
                "Some bits may be correct. The exact meaning shall be explained in the "
                "manufacturer's documentation."
            ),
            construct.BitsInteger(3),
            "daylight_saving_active"
            / construct.BitsInteger(1)
            * "Flag set to true: the transmitted time contains the daylight saving deviation (summer time).",
        ),
    ),
    construct.If(construct.this.clock_status_byte == NOT_SPECIFIED, construct.Int8ub),
    "datetime"
    / construct.Computed(
        lambda ctx: datetime.datetime(
            ctx.year,
            ctx.month,
            ctx.day_of_month,
            ctx.hour,
            ctx.minute,
            ctx.second,
            ctx.hundredths_of_second * 10000
            if ctx.hundredths_of_second is not None
            else 0,
            datetime.timezone(datetime.timedelta(minutes=ctx.deviation * -1))
            if ctx.deviation is not None
            else None,
        )
    ),
)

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


# field types

# The integer types by type code, read by Field and by integer_of_type. enum is not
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


def integer_of_type(type_code: Any) -> Any:
    """Return a construct reading an integer of the COSEM type given by type_code; any other type fails."""
    return construct.Switch(type_code, _INTEGER_TYPES, default=construct.Error)


def _type_code_to_type(
    type_code: construct.Enum,
) -> Any:
    """Map COSEM common data type codes to type."""
    return construct.Switch(
        type_code,
        {
            CommonDataTypes.null_data: NullData,
            **_INTEGER_TYPES,
            CommonDataTypes.octet_string: construct.Select(DateTime, OctedStringText),
            CommonDataTypes.visible_string: VisibleString,
        },
        default=construct.Error,
    )


Field = construct.FocusedSeq(
    "value",
    "content_type" / CommonDataTypes,
    "value" / _type_code_to_type(construct.this.content_type),
)

ObisCodeOctedStringField = construct.FocusedSeq(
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

OctedStringTextField = construct.FocusedSeq(
    "value",
    construct.Const(
        CommonDataTypes.octet_string, CommonDataTypes
    ),  # expect octet string (bytes)
    "value" / OctedStringText,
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


def _get_apdu_struct(notification_body: construct.Struct) -> construct.Struct:
    return construct.Struct(
        "Tag" / ApduTag,
        "LongInvokeIdAndPriority" / LongInvokeIdAndPriority,
        "_datetimestartbyte" / construct.Peek(CommonDataTypes),
        "DateTime"
        / construct.Switch(
            construct.this._datetimestartbyte,
            {
                CommonDataTypes.null_data: construct.Byte,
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
