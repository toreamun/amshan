"""
Decoding support for Kaifa meters.

Norwegian Kaifa meters (list version KFM_001) push a structure of values without OBIS
codes; the list document shows the OBIS codes, but in all Norwegian Kaifa data seen the
message has only the values. A value is known only by its position, and a list only by
its number of elements. List 1 is the active power import alone, list 2 adds the list
version, meter ID, meter type, power, current and voltage, and list 3 adds the clock
and the energy registers (Kaifa KFM_001, page 2). The single-phase meter has no current
or voltage for L2 and L3 (page 3); they are left out of the message, which gives lists
of 9 and 14 elements. The message has no scaler: currents are in mA and voltages in
0.1 V (pages 2 and 4), see _FIELD_SCALING.

Other Kaifa meters, as in Sweden, push a structure of OBIS codes and values; such a
list is decoded by its OBIS codes, with the same _FIELD_SCALING.

Null-data as a value means the object is not there and is left out. The meter time is
the clock in the list, or else the time in the header (lists without OBIS codes only);
a date-time that is not a point in time is left out.

See docs/references.md for the documents referred to.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

import construct

from han import cosem, obis_map
from han.obis import Obis

__all__ = [
    "KaifaBodyType",
    "LlcPdu",
    "NotificationBody",
    "decode_frame_content",
    "decode_notification_body",
]


class KaifaBodyType(Enum):
    """Kaifa body structure type."""

    VALUE_ELEMENTS = "value_elements"
    OBIS_ELEMENTS = "obis_elements"


Element: construct.Struct = construct.Struct(
    "_element_type" / construct.Peek(cosem.CommonDataTypes),
    "obis" / cosem.ObisCodeOctetStringField,
    "value_type" / construct.Peek(cosem.CommonDataTypes),
    "value" / cosem.Field,
)


NotificationBodyValueElements: construct.Struct = construct.Struct(
    construct.Const(
        cosem.CommonDataTypes.structure, cosem.CommonDataTypes
    ),  # expect structure
    "length" / construct.Int8ub,
    "list_items"
    / construct.Array(
        construct.this.length,
        construct.Struct(
            "index" / construct.Computed(construct.this._index),
            "value" / cosem.Field,
        ),
    ),
    "_length_check"
    / construct.Check(
        construct.this.length == construct.len_(construct.this.list_items)
    ),
    "type" / construct.Computed(lambda _: KaifaBodyType.VALUE_ELEMENTS),
    construct.Terminated,  # nothing may follow the list
)

NotificationBodyObisElements: construct.Struct = construct.Struct(
    construct.Const(
        cosem.CommonDataTypes.structure, cosem.CommonDataTypes
    ),  # expect structure
    "_fields" / construct.Int8ub,
    "length" / construct.Computed(lambda ctx: int(ctx._fields / 2)),
    "list_items" / construct.GreedyRange(Element),
    "_length_check"
    / construct.Check(lambda ctx: (ctx._fields / 2) == len(ctx.list_items)),
    "type" / construct.Computed(lambda _: KaifaBodyType.OBIS_ELEMENTS),
    construct.Terminated,  # nothing may follow the list
)

LlcPduNotificationBodyObisElements = cosem.get_llc_pdu_struct(
    NotificationBodyObisElements
)

LlcPduNotificationBodyValueElements = cosem.get_llc_pdu_struct(
    NotificationBodyValueElements
)

LlcPdu: construct.Struct = construct.Select(
    LlcPduNotificationBodyObisElements, LlcPduNotificationBodyValueElements
)

NotificationBody: construct.Struct = construct.Select(
    NotificationBodyObisElements, NotificationBodyValueElements
)


_LIST_VERSION_PREFIX = "KFM_"


def _get_field_lists() -> list[list[str]]:
    item_order_list_3_three_phase = [
        obis_map.FIELD_OBIS_LIST_VER_ID,
        obis_map.FIELD_METER_ID,
        obis_map.FIELD_METER_TYPE,
        obis_map.FIELD_ACTIVE_POWER_IMPORT,
        obis_map.FIELD_ACTIVE_POWER_EXPORT,
        obis_map.FIELD_REACTIVE_POWER_IMPORT,
        obis_map.FIELD_REACTIVE_POWER_EXPORT,
        obis_map.FIELD_CURRENT_L1,
        obis_map.FIELD_CURRENT_L2,
        obis_map.FIELD_CURRENT_L3,
        obis_map.FIELD_VOLTAGE_L1,
        obis_map.FIELD_VOLTAGE_L2,
        obis_map.FIELD_VOLTAGE_L3,
        obis_map.FIELD_METER_DATETIME,
        obis_map.FIELD_ACTIVE_POWER_IMPORT_TOTAL,
        obis_map.FIELD_ACTIVE_POWER_EXPORT_TOTAL,
        obis_map.FIELD_REACTIVE_POWER_IMPORT_TOTAL,
        obis_map.FIELD_REACTIVE_POWER_EXPORT_TOTAL,
    ]

    item_order_list_3_single_phase = (
        item_order_list_3_three_phase[:8]
        + item_order_list_3_three_phase[10:11]
        + item_order_list_3_three_phase[13:]
    )

    item_order_list_2_single_phase = item_order_list_3_single_phase[:-5]

    item_order_list_2_three_phase = item_order_list_3_three_phase[:-5]

    return [
        [obis_map.FIELD_ACTIVE_POWER_IMPORT],
        item_order_list_2_single_phase,
        item_order_list_2_three_phase,
        item_order_list_3_single_phase,
        item_order_list_3_three_phase,
    ]


_field_order_lists: list[list[str]] = _get_field_lists()

_FIELD_SCALING = {
    obis_map.FIELD_CURRENT_L1: -3,
    obis_map.FIELD_CURRENT_L2: -3,
    obis_map.FIELD_CURRENT_L3: -3,
    obis_map.FIELD_VOLTAGE_L1: -1,
    obis_map.FIELD_VOLTAGE_L2: -1,
    obis_map.FIELD_VOLTAGE_L3: -1,
}


def _add_meter_time(
    dictionary: dict[str, str | int | float | datetime], time: datetime | None
) -> None:
    """Put the meter time in the dictionary when there is one."""
    if time is not None:
        dictionary[obis_map.FIELD_METER_DATETIME] = time


def _value_of(element_name: str, value: Any) -> str | int | float:
    """Return a value of a Kaifa list, scaled when the field has a scaler.

    Only the clock may hold a date-time, and a field with a scaler must be an integer; else
    the list is not the one its length or OBIS codes say.
    """
    if hasattr(value, "datetime"):
        msg = f"Kaifa list has a date-time as {element_name}"
        raise ValueError(msg)
    scale = _FIELD_SCALING.get(element_name)
    if scale and not isinstance(value, int):
        msg = f"Kaifa list has {value!r} as {element_name}, not a number"
        raise ValueError(msg)
    result: str | int | float = (
        round(value * (10**scale), abs(scale)) if scale else value
    )
    return result


def _normalize_parsed_value_elements(
    parsed: construct.Struct,
) -> dict[str, str | int | float | datetime]:
    dictionary: dict[str, str | int | float | datetime] = {
        obis_map.FIELD_METER_MANUFACTURER: "Kaifa"
    }

    if hasattr(parsed, "information"):
        notification_body = parsed.information.notification_body
        header_time = parsed.information.DateTime
        if header_time is not None:
            _add_meter_time(dictionary, cosem._date_time_value(header_time))
    else:
        notification_body = parsed

    list_items = notification_body.list_items

    current_list_names = next(
        (x for x in _field_order_lists if len(x) == len(list_items)), None
    )
    # A Kaifa list is known by its number of elements. List 1 is a single number
    # without identification; the others start with the list version, KFM_001 in all
    # data seen (the prefix lets a new list version through).
    if current_list_names is None:
        msg = f"Not a known Kaifa list of {len(list_items)} elements"
        raise ValueError(msg)
    first = list_items[0].value
    if len(current_list_names) == 1:
        if not isinstance(first, int):
            msg = f"Kaifa list 1 must be a number, not {first!r}"
            raise ValueError(msg)
    elif not str(first).startswith(_LIST_VERSION_PREFIX):
        msg = f"Not a Kaifa list: {first}"
        raise ValueError(msg)

    # Null-data as a value: the object is not there.
    for measure in (x for x in list_items if x.value is not None):
        element_name = current_list_names[measure.index]

        if element_name == obis_map.FIELD_METER_DATETIME:
            _add_meter_time(dictionary, cosem._date_time_value(measure.value))
        else:
            dictionary[element_name] = _value_of(element_name, measure.value)

    return dictionary


def _normalize_parsed_obis_elements(
    parsed: construct.Struct,
) -> dict[str, str | int | float | datetime]:
    dictionary: dict[str, str | int | float | datetime] = {
        obis_map.FIELD_METER_MANUFACTURER: "Kaifa",
    }

    if hasattr(parsed, "information"):
        list_items = parsed.information.notification_body.list_items
    else:
        list_items = parsed.list_items
    if not list_items:
        msg = "Empty Kaifa list"
        raise ValueError(msg)

    for measure in (x for x in list_items if x.value is not None):
        obis_group_cde = Obis.from_string(measure.obis).to_group_cde_str()
        if obis_group_cde in obis_map.obis_name_map:
            element_name = obis_map.obis_name_map[obis_group_cde]
        else:
            element_name = obis_group_cde

        if element_name == obis_map.FIELD_METER_DATETIME or hasattr(
            measure.value, "datetime"
        ):
            if (time := cosem._date_time_value(measure.value)) is not None:
                dictionary[element_name] = time
        else:
            dictionary[element_name] = _value_of(element_name, measure.value)

    # A list version is not required in a list with OBIS codes; if there is one, it
    # must start with KFM_.
    list_id = dictionary.get(obis_map.FIELD_OBIS_LIST_VER_ID)
    if list_id is not None and not str(list_id).startswith(_LIST_VERSION_PREFIX):
        msg = f"Not a Kaifa list: {list_id}"
        raise ValueError(msg)

    return dictionary


def normalize_parsed_frame(
    frame: construct.Struct,
) -> dict[str, str | int | float | datetime]:
    """Convert data from meters construct structure to a dictionary with common key names."""
    list_type = frame.information.notification_body.type
    if list_type == KaifaBodyType.VALUE_ELEMENTS:
        return _normalize_parsed_value_elements(frame)

    if list_type == KaifaBodyType.OBIS_ELEMENTS:
        return _normalize_parsed_obis_elements(frame)

    raise ValueError(f"Unexpected list type {list_type}")


def normalize_parsed_notification(
    notification: construct.Struct,
) -> dict[str, str | int | float | datetime]:
    """Convert data from meters construct structure to a dictionary with common key names."""
    list_type = notification.type
    if list_type == KaifaBodyType.VALUE_ELEMENTS:
        return _normalize_parsed_value_elements(notification)

    if list_type == KaifaBodyType.OBIS_ELEMENTS:
        return _normalize_parsed_obis_elements(notification)

    raise ValueError(f"Unexpected list type {list_type}")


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
