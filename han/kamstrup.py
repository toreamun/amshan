"""
Decoding support for Kamstrup meters.

Kamstrup OMNIPOWER meters push a structure where the list version comes first without
its OBIS code and every other value follows its OBIS code (Kamstrup 5512-2441, 2.7, 2.8
and the examples in 3; the objects and their order are also in Kamstrup V0001). The
message has no scaler (Kamstrup 5512-2584, 5), so the scalers are tables in this module:
currents in 0.01 A, or in mA for CT meters, and energy in 10 Wh and 10 varh (Kamstrup
5512-2441, 2.7 and 2.8). An object that a meter variant does not have is sent as
null-data in its place (2.9). The time in the header, when it is a point in time,
replaces the clock in the list.

Another list, "DLMS push 1" (Kamstrup 5512-2584, 5.2), as Danish meters may send it, has
other OBIS codes than the Norwegian ones: the power factor of each phase and in total,
the active energy of each phase and Meter number 1, but no GS1 number or meter type. The
document gives no scalers for it, and without the meter type a CT meter cannot be told:
the standard (not CT) scalers are applied, so the currents of a CT meter, sent in mA,
are decoded ten times too high. None of the documents referred to gives a scaler for the
power factors; they are taken as hundredths because, in public Danish samples, voltage
times current times power factor then gives the power of each phase. In the same samples
the energy is in 10 Wh, as in the Norwegian lists: the total grows by one for each 10 Wh
that the power gives between two messages, and the energy of the phases adds up to about
the total, so it gets the same scaler. A Danish grid company gives the energy of this
list in Wh, with scaler 0 (Radius, "DLMS/COSEM", 2020, 4), and the resolution is set in
the meter, not given by the list: the energy of a meter set up to send Wh, of the phases
as of the totals, is decoded ten times too high. Meter number 1 can be programmed again
(Kamstrup 55121424, 2.4) and is not taken for the meter id; it is keyed by its groups
C.D.E, as other OBIS codes with no field name are.

See docs/references.md for the documents referred to.
"""

from __future__ import annotations

from datetime import datetime

import construct

from han import cosem, obis_map
from han.obis import Obis

__all__ = [
    "LlcPdu",
    "NotificationBody",
    "decode_frame_content",
    "decode_notification_body",
]


Element: construct.Struct = construct.Struct(
    "_element_type" / construct.Peek(cosem.CommonDataTypes),
    "obis"
    / construct.If(
        cosem.CommonDataTypes.octet_string == construct.this._element_type,
        cosem.ObisCodeOctetStringField,
    ),
    "value_type" / construct.Peek(cosem.CommonDataTypes),
    "value"
    / construct.IfThenElse(
        cosem.CommonDataTypes.octet_string == construct.this.value_type,
        cosem.DateTimeField,
        cosem.Field,
    ),
    # Null-data in place of objects the meter variant does not have (Kamstrup 5512-2441,
    # 2.9) is read as part of the element before it.
    "_NullData" / cosem.NullData,
)

_LIST_VERSION_PREFIX = "Kamstrup_V"


def _entries(element: construct.Container) -> int:
    """Count the entries of an element as the length of the list does.

    A Kamstrup list counts its list version as one entry, each OBIS code and value
    as two, and each null-data octet for an object the meter does not have as one.
    """
    nulls = element._NullData.value
    return (1 if element.obis is None else 2) + (len(nulls) if nulls else 0)


NotificationBody: construct.Struct = construct.Struct(
    construct.Const(
        cosem.CommonDataTypes.structure, cosem.CommonDataTypes
    ),  # expect structure
    "length" / construct.Int8ub,
    "list_items" / construct.GreedyRange(Element),
    # A list of another meter can be read in full as Kamstrup elements (a Kaifa list
    # with OBIS codes, for example). In all data seen, every Kamstrup list starts
    # with its list version without OBIS code, Kamstrup_V0001, and every other element
    # has an OBIS code (null-data is read as part of the element before it); the
    # prefix lets a new list version through.
    construct.Check(
        lambda ctx: (
            ctx.list_items
            and ctx.list_items[0].obis is None
            and str(ctx.list_items[0].value).startswith(_LIST_VERSION_PREFIX)
            and all(item.obis is not None for item in ctx.list_items[1:])
        )
    ),
    # The elements are read until they end, so null-data or whole elements after the
    # list would be read too.
    construct.Check(lambda ctx: sum(_entries(e) for e in ctx.list_items) == ctx.length),
    construct.Terminated,  # nothing may follow the list
)

LlcPdu: construct.Struct = cosem.get_llc_pdu_struct(NotificationBody)

# Scalers shared by all meter types, of the values whose unit is not that of their
# field (energy in 10 Wh, power factor in hundredths). The currents depend on the
# meter type.
_FIELD_SCALING_COMMON = {
    "1.1.1.8.0.255": 1,  # A14
    "1.1.2.8.0.255": 1,  # A23
    "1.1.3.8.0.255": 1,  # R12
    "1.1.4.8.0.255": 1,  # R34
    # Of "DLMS push 1"
    "1.1.21.8.0.255": 1,  # A14 of phase L1
    "1.1.41.8.0.255": 1,  # A14 of phase L2
    "1.1.61.8.0.255": 1,  # A14 of phase L3
    "1.1.22.8.0.255": 1,  # A23 of phase L1
    "1.1.42.8.0.255": 1,  # A23 of phase L2
    "1.1.62.8.0.255": 1,  # A23 of phase L3
    "1.1.13.7.0.255": -2,  # Power factor total
    "1.1.33.7.0.255": -2,  # Power factor of phase L1
    "1.1.53.7.0.255": -2,  # Power factor of phase L2
    "1.1.73.7.0.255": -2,  # Power factor of phase L3
}

_FIELD_SCALING_STANDARD = {
    **_FIELD_SCALING_COMMON,
    "1.1.31.7.0.255": -2,  # IL1
    "1.1.51.7.0.255": -2,  # IL2
    "1.1.71.7.0.255": -2,  # IL3
}

_FIELD_SCALING_CT_METER = {
    **_FIELD_SCALING_COMMON,
    "1.1.31.7.0.255": -3,  # IL1
    "1.1.51.7.0.255": -3,  # IL2
    "1.1.71.7.0.255": -3,  # IL3
}


def _normalize_parsed_items(
    list_items: construct.ListContainer,
) -> dict[str, str | int | float | datetime]:
    dictionary: dict[str, str | int | float | datetime] = {
        obis_map.FIELD_METER_MANUFACTURER: "Kamstrup",
    }

    # Kamstrup OMNIPOWER CT meters (meter type starting with 685) send the currents with
    # scaler -3 (Kamstrup 5512-2441, 2.2 and 2.7). Other meter types, and lists without
    # one, get -2.
    meter_type = next((x.value for x in list_items if x.obis == "1.1.96.1.1.255"), None)
    is_ct_meter = isinstance(meter_type, str) and meter_type.startswith("685")
    field_scaling = _FIELD_SCALING_CT_METER if is_ct_meter else _FIELD_SCALING_STANDARD

    for measure in list_items:
        # Null-data as the value of an OBIS code: the object is not there. (Null-data
        # replacing a whole object is read as part of the element before it.)
        if measure.value_type == cosem.CommonDataTypes.null_data:
            continue
        # The list version is the only element without OBIS code. An OBIS code with
        # no field name is keyed by its groups C.D.E, as in the Aidon and Kaifa decoders.
        if measure.obis:
            obis_group_cde = Obis.from_string(measure.obis).to_group_cde_str()
            element_name = obis_map.obis_name_map.get(obis_group_cde, obis_group_cde)
        else:
            element_name = obis_map.FIELD_OBIS_LIST_VER_ID

        if element_name == obis_map.FIELD_METER_DATETIME or hasattr(
            measure.value, "datetime"
        ):
            if (time := cosem._date_time_value(measure.value)) is not None:
                dictionary[element_name] = time
        elif isinstance(measure.value, int) and (
            scale := field_scaling.get(measure.obis)
        ):
            # A negative scaler is rounded to as many decimals, as in the Kaifa decoder,
            # to remove floating point noise (57 with the scaler -2 is 0.57, not
            # 0.5700000000000001); with the scaler 1 the value stays an integer.
            dictionary[element_name] = round(measure.value * 10**scale, abs(scale))
        else:
            dictionary[element_name] = measure.value

    return dictionary


def normalize_parsed_frame(
    frame: construct.Struct,
) -> dict[str, str | int | float | datetime]:
    """Convert data from meters construct structure to a dictionary with common key names."""
    dictionary = _normalize_parsed_items(frame.information.notification_body.list_items)
    header_time = frame.information.DateTime
    if (
        header_time is not None
        and (time := cosem._date_time_value(header_time)) is not None
    ):
        dictionary[obis_map.FIELD_METER_DATETIME] = time
    return dictionary


def normalize_parsed_notification(
    notification: construct.Struct,
) -> dict[str, str | int | float | datetime]:
    """Convert data from meters construct structure to a dictionary with common key names."""
    return _normalize_parsed_items(notification.list_items)


def decode_frame_content(
    frame_content: bytes,
) -> dict[str, str | int | float | datetime]:
    """Decode meter LLC PDU frame content as a dictionary."""
    parsed = LlcPdu.parse(frame_content)
    return normalize_parsed_frame(parsed)


def decode_notification_body(
    notification_body: bytes,
) -> dict[str, str | int | float | datetime]:
    """Decode meter APDU notification body as a dictionary."""
    parsed = NotificationBody.parse(notification_body)
    return normalize_parsed_notification(parsed)
