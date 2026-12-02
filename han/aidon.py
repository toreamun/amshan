"""
Decoding support for Aidon meters.

Aidon meters push their lists as a DLMS data-notification (see han.cosem) whose body
is an array. Each element is a structure with the OBIS code and the value; a register
(class 3) also carries its scaler and unit, as the push setups list every object with
attribute 0 (Aidon RJ45 HAN 1.6 A, 3.3.4) and the examples show the scaler and unit
after each register value (3.3.5). The scaler is therefore taken from the message, and
this module needs no table of scalers. Objects a meter type does not have are left out
of the list (3.3.4).

In Norway (list version AIDON_V0001), list 1 is the active power import, list 2 adds the
identification, power, current and voltage, and list 3 adds the clock and the energy
registers (3.3.1, table 3). In Sweden one list with more registers is pushed (3.4).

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
    construct.Const(
        cosem.CommonDataTypes.structure, cosem.CommonDataTypes
    ),  # expect structure
    "length" / construct.Int8ub,
    "obis" / cosem.ObisCodeOctetStringField,
    "content_type" / cosem.CommonDataTypes,
    "content"
    / construct.Switch(
        construct.this.content_type,
        {
            cosem.CommonDataTypes.visible_string: cosem.VisibleString,
            cosem.CommonDataTypes.octet_string: cosem.DateTime,
        },
        default=construct.Struct(
            "unscaled_value" / cosem._integer_of_type(construct.this._.content_type),
            "scaler_unit" / cosem.ScalerUnitField,
            "value"
            / construct.Computed(
                construct.this.unscaled_value * construct.this.scaler_unit.scaler.scale
            ),
        ),
    ),
)

NotificationBody: construct.Struct = construct.Struct(
    construct.Const(cosem.CommonDataTypes.array, cosem.CommonDataTypes),  # expect array
    "length" / construct.Int8ub,
    # An empty list carries no data and identifies no meter.
    construct.Check(construct.this.length > 0),
    "list_items" / construct.Array(construct.this.length, Element),
    construct.Terminated,  # nothing may follow the list
)

LlcPdu: construct.Struct = cosem.get_llc_pdu_struct(NotificationBody)


def _normalize_parsed_items(
    list_items: construct.ListContainer,
) -> dict[str, str | int | float | datetime]:
    dictionary: dict[str, str | int | float | datetime] = {
        obis_map.FIELD_METER_MANUFACTURER: "Aidon"
    }
    for measure in list_items:
        obis_group_cde = Obis.from_string(measure.obis).to_group_cde_str()
        if obis_group_cde in obis_map.obis_name_map:
            element_name = obis_map.obis_name_map[obis_group_cde]
        else:
            element_name = obis_group_cde

        if element_name == obis_map.FIELD_METER_DATETIME or hasattr(
            measure.content, "datetime"
        ):
            # A date-time that is not a point in time is left out; a value that is not a
            # date-time where the meter time should be rejects the message.
            if (time := cosem._date_time_value(measure.content)) is not None:
                dictionary[element_name] = time
        elif isinstance(measure.content, str):
            dictionary[element_name] = measure.content
        else:
            dictionary[element_name] = (
                measure.content.unscaled_value
                if measure.content.unscaled_value == measure.content.value
                else float(measure.content.value)
            )

    return dictionary


def normalize_parsed_frame(
    frame: construct.Struct,
) -> dict[str, str | int | float | datetime]:
    """Convert data from meters construct structure to a dictionary with common key names."""
    return _normalize_parsed_items(frame.information.notification_body.list_items)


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
