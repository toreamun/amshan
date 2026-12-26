"""Kamstrup tests."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import construct
import pytest

import tests.test_kaifa
from han import kamstrup, obis_map
from tests import frames
from tests.assert_utils import assert_apdu, assert_obis_element

# Kamstrup example 1: 10 seconds list, three-phases, four-quadrants
NOTIFICATION_BODY_NO_LIST_1_THREE_PHASE = (
    "0219"  # structure of 0x19 elements
    "0A0E 4B616D73747275705F5630303031"  # visible_string
    "0906 0101000005FF  0A10 35373036353637303030303030303030"  # octet_string (obis) + visible_string
    "0906 0101600101FF  0A12 303030303030303030303030303030303030"  # octet_string (obis) + visible_string
    "0906 0101010700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101020700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101030700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101040700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 01011F0700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101330700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101470700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101200700FF  12 0000"  # octet_string (obis) + long_unsigned
    "0906 0101340700FF  12 0000"  # octet_string (obis) + long_unsigned
    "0906 0101480700FF  12 0000"  # octet_string (obis) + long_unsigned
)

# Kamstrup example 1: 10 seconds list, three-phases, four-quadrants
no_list_1_three_phase = bytes.fromhex(
    (
        (
            "E6 E7 00"  # LLC: dsap, ssap, control
            "0F"  # APDU: tag
            "00000000"  # APDU: LongInvokeIdAndPriority
            "0C07D0010106162100FF800001"  # APDU: DateTime
        )
        + NOTIFICATION_BODY_NO_LIST_1_THREE_PHASE
    ).replace(" ", "")
)

# Kamstrup example 3: 1 hour list, single-phase, one-quadrant
NOTIFICATION_BODY_NO_LIST_2_SINGLE_PHASE = (
    "020F"  # structure of 0x0f elements
    "0A0E 4B616D73747275705F5630303031"  # visible_string
    "0906 0101000005FF  0A10 35373036353637303030303030303030"
    "0906 0101600101FF  0A12 303030303030303030303030303030303030"
    "0906 0101010700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 01011F0700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101200700FF  12 0000"  # octet_string (obis) + long_unsigned
    "0906 0001010000FF  090C 07E1081003100005FF800000"  # octet_string (obis) + octet_string
    "0906 0101010800FF  0600000000"  # octet_string + double_long_unsigned
)

# Kamstrup example 3: 1 hour list, single-phase, one-quadrant
no_list_2_single_phase = bytes.fromhex(
    (
        (
            "E6 E7 00"  # LLC: dsap, ssap, control
            "0F"  # APDU: tag
            "00000000"  # APDU: LongInvokeIdAndPriority
            "0C07E1081003100005FF800000"  # APDU: DateTime
        )
        + NOTIFICATION_BODY_NO_LIST_2_SINGLE_PHASE
    ).replace(" ", "")
)

# Kamstrup example 2: 1 hour list, three-phases, four-quadrants
NOTIFICATION_BODY_NO_LIST_2_THREE_PHASE = (
    "0223"  # structure of 0x23 elements
    "0A0E 4B616D73747275705F5630303031"  # visible_string
    "0906 0101000005FF  0A10 35373036353637303030303030303030"
    "0906 0101600101FF  0A12 303030303030303030303030303030303030"
    "0906 0101010700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101020700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101030700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101040700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 01011F0700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101330700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101470700FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101200700FF  12 0000"  # octet_string (obis) + long_unsigned
    "0906 0101340700FF  12 0000"  # octet_string (obis) + long_unsigned
    "0906 0101480700FF  12 0000"  # octet_string (obis) + long_unsigned
    "0906 0001010000FF  090C 07E1081003100005FF800000"  # octet_string (obis) + octet_string
    "0906 0101010800FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101020800FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101030800FF  06 00000000"  # octet_string (obis) + double_long_unsigned
    "0906 0101040800FF  06 00000000"  # octet_string (obis) + double_long_unsigned
)

# Kamstrup example 2: 1 hour list, three-phases, four-quadrants
no_list_2_three_phase = bytes.fromhex(
    (
        (
            "E6 E 700"  # LLC: dsap, ssap, control
            "0F"  # APDU: tag
            "00000000"  # APDU: LongInvokeIdAndPriority
            "0C07E1081003100005FF800000"  # APDU: DateTime
        )
        + NOTIFICATION_BODY_NO_LIST_2_THREE_PHASE
    ).replace(" ", "")
)

NOTIFICATION_BODY_NO_LIST_1_SINGLE_PHASE_REAL_SAMPLE = (
    "0219"
    "0a0e 4b616d73747275705f5630303031"  # OBIS List version identifier
    "0906 0101000005ff  0a10 35373035373035373035373035373032"  # 1.1.0.0.5.255 (GS1 number)
    "0906 0101600101ff  0a12 36383631313131424e323432313031303430"  # 1.1.96.1.1.255 (Meter type)
    "0906 0101010700ff  0600000768"  # 1.1.1.7.0.255 (P14)
    "0906 0101020700ff  0600000000"  # 1.1.2.7.0.255 (P23)
    "0906 0101030700ff  0600000000"  # 1.1.3.7.0.255 (Q12)
    "0906 0101040700ff  06000001ed"  # 1.1.4.7.0.255 (Q34)
    "0906 01011f0700ff  0600000380"  # 1.1.31.7.0.255 (IL1)
    "00000000"
    "0906 0101200700ff  1200e1"  # 1.1.32.7.0.255 (UL1)
    "00000000"
)

no_list_1_single_phase_real_sample = bytes.fromhex(
    (
        (
            "e6 e7 00"  # LLC: dsap, ssap, control
            "0f"  # APDU: tag
            "000000000"  # APDU: LongInvokeIdAndPriority
            "c07e60111010c2c28ff800000"  # APDU: DateTime
        )
        + NOTIFICATION_BODY_NO_LIST_1_SINGLE_PHASE_REAL_SAMPLE
    ).replace(" ", "")
)

NOTIFICATION_BODY_NO_LIST_2_SINGLE_PHASE_REAL_SAMPLE = (
    "0223"
    "0a0e 4b616d73747275705f5630303031"
    "0906 0101000005ff  0a10 35373035373035373035373035373032"
    "0906 0101600101ff  0a12 36383631313131424e323432313031303430"
    "0906 0101010700ff  06 00002742"
    "0906 0101020700ff  06 00000000"
    "0906 0101030700ff  06 00000000"
    "0906 0101040700ff  06 00000117"
    "0906 01011f0700ff  06 000011a000000000"
    "0906 0101200700ff  12 00df00000000"
    "0906 0001010000ff  090c 07e50b1803000019ff800000"
    "0906 0101010800ff  06 00762ee2"
    "0906 0101020800ff  06 00000000"
    "0906 0101030800ff  06 000035a3"
    "0906 0101040800ff  06 00116b53"
)
no_list_2_single_phase_real_sample = bytes.fromhex(
    (
        (
            "e6e700"  # LLC: dsap, ssap, control
            "0f"  # APDU: tag
            "000000000"  # APDU: LongInvokeIdAndPriority
            "c07e50b1803000019ff800000"  # APDU: DateTime
        )
        + NOTIFICATION_BODY_NO_LIST_2_SINGLE_PHASE_REAL_SAMPLE
    ).replace(" ", "")
)

# 7E A0 E2 2B 21 13 23 9A E6 E7 00 0F 00 00 00 00 0C 07 E6 01 18 01 12 3A 32 FF 80 00 00 02 19 0A 0E 4B 61 6D 73 74 72 75 70 5F 56 30 30 30 31 09 06 01 01 00 00 05 FF 0A 10 35 37 30 36 35 36 37 33 32 36 35 39 30 34 30 37 09 06 01 01 60 01 01 FF 0A 12 36 38 34 31 31 33 38 42 4E 32 34 35 31 30 31 30 39 30 09 06 01 01 01 07 00 FF 06 00 00 03 3A 09 06 01 01 02 07 00 FF 06 00 00 00 00 09 06 01 01 03 07 00 FF 06 00 00 00 68 09 06 01 01 04 07 00 FF 06 00 00 00 B0 09 06 01 01 1F 07 00 FF 06 00 00 00 ED 09 06 01 01 33 07 00 FF 06 00 00 00 59 09 06 01 01 47 07 00 FF 06 00 00 00 4B 09 06 01 01 20 07 00 FF 12 00 E8 09 06 01 01 34 07 00 FF 12 00 E9 09 06 01 01 48 07 00 FF 12 00 EC 84 46 7E

# 7EA0E22B2113239AE6E7000F000000000C07E6011801123A32FF80000002190A0E4B616D73747275705F563030303109060101000005FF0A103537303635363733323635393034303709060101600101FF0A1236383431313338424E32343531303130393009060101010700FF060000033A09060101020700FF060000000009060101030700FF060000006809060101040700FF06000000B0090601011F0700FF06000000ED09060101330700FF060000005909060101470700FF060000004B09060101200700FF1200E809060101340700FF1200E909060101480700FF1200EC84467E

NOTIFICATION_BODY_SE_LIST_REAL_SAMPLE = (
    "0219"
    "0A0E 4B616D73747275705F5630303031"
    "0906 0101000005FF"
    "0A10 35373035373035373035373035373037  0906 0101600101FF"
    "0A12 36383431313338424E323435313031303930  09060101010700FF060000033A"
    "0906 0101020700FF  0600000000"
    "0906 0101030700FF  0600000068"
    "0906 0101040700FF  06000000B0"
    "0906 01011F0700FF  06000000ED"
    "0906 0101330700FF  0600000059"
    "0906 0101470700FF  060000004B"
    "0906 0101200700FF  1200E8"
    "0906 0101340700FF  1200E9"
    "0906 0101480700FF  1200EC"
)
se_list_real_sample = bytes.fromhex(
    (
        (
            "E6E700"  # LLC: dsap, ssap, control
            "0F"  # APDU: tag
            "000000000"  # APDU: LongInvokeIdAndPriority
            "C07E6011801123A32FF800000"  # APDU: DateTime
        )
        + NOTIFICATION_BODY_SE_LIST_REAL_SAMPLE
    ).replace(" ", "")
)


class TestParseKamstrup:
    """Test parse Kamstrup frames."""

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [se_list_real_sample, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_SE_LIST_REAL_SAMPLE)],
        ],
    )
    def test_parse_se_list_three_phase_real_sample(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Parse SE list."""
        if llc_pdu is not None:
            parsed = kamstrup.LlcPdu.parse(llc_pdu)
            assert_apdu(parsed, 0, datetime(2022, 1, 24, 18, 58, 50))
            parsed_notification_body = parsed.information.notification_body

        if notification_body is not None:
            parsed = kamstrup.NotificationBody.parse(notification_body)
            parsed_notification_body = parsed

        assert isinstance(parsed_notification_body, construct.Container)
        assert parsed_notification_body.length == 0x19
        assert isinstance(parsed_notification_body.list_items, construct.ListContainer)
        assert_obis_element(
            parsed_notification_body.list_items[0],
            None,
            "visible_string",
            "Kamstrup_V0001",
        )
        assert_obis_element(
            parsed_notification_body.list_items[1],
            "1.1.0.0.5.255",  # GS1 number
            "visible_string",
            "5705705705705707",
        )
        assert_obis_element(
            parsed_notification_body.list_items[2],
            "1.1.96.1.1.255",  # Meter type
            "visible_string",
            "6841138BN245101090",
        )
        assert_obis_element(
            parsed_notification_body.list_items[3],
            "1.1.1.7.0.255",  # P14
            "double_long_unsigned",
            826,
        )
        assert_obis_element(
            parsed_notification_body.list_items[4],
            "1.1.2.7.0.255",  # P23
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[5],
            "1.1.3.7.0.255",  # Q12
            "double_long_unsigned",
            104,
        )
        assert_obis_element(
            parsed_notification_body.list_items[6],
            "1.1.4.7.0.255",  # Q34
            "double_long_unsigned",
            176,
        )
        assert_obis_element(
            parsed_notification_body.list_items[7],
            "1.1.31.7.0.255",  # IL1
            "double_long_unsigned",
            237,
        )
        assert_obis_element(
            parsed_notification_body.list_items[8],
            "1.1.51.7.0.255",  # IL2
            "double_long_unsigned",
            89,
        )
        assert_obis_element(
            parsed_notification_body.list_items[9],
            "1.1.71.7.0.255",  # IL3
            "double_long_unsigned",
            75,
        )
        assert_obis_element(
            parsed_notification_body.list_items[10],
            "1.1.32.7.0.255",  # UL1
            "long_unsigned",
            232,
        )
        assert_obis_element(
            parsed_notification_body.list_items[11],
            "1.1.52.7.0.255",  # UL2
            "long_unsigned",
            233,
        )
        assert_obis_element(
            parsed_notification_body.list_items[12],
            "1.1.72.7.0.255",  # UL3
            "long_unsigned",
            236,
        )

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [no_list_1_single_phase_real_sample, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_NO_LIST_1_SINGLE_PHASE_REAL_SAMPLE)],
        ],
    )
    def test_parse_no_list_1_single_phase_real_sample(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Parse single phase NO list number 1."""
        if llc_pdu is not None:
            parsed = kamstrup.LlcPdu.parse(llc_pdu)
            assert_apdu(parsed, 0, datetime(2022, 1, 17, 12, 44, 40))
            parsed_notification_body = parsed.information.notification_body

        if notification_body is not None:
            parsed = kamstrup.NotificationBody.parse(notification_body)
            parsed_notification_body = parsed

        assert isinstance(parsed_notification_body, construct.Container)
        assert parsed_notification_body.length == 0x19
        assert isinstance(parsed_notification_body.list_items, construct.ListContainer)
        assert_obis_element(
            parsed_notification_body.list_items[0],
            None,
            "visible_string",
            "Kamstrup_V0001",
        )
        assert_obis_element(
            parsed_notification_body.list_items[1],
            "1.1.0.0.5.255",  # GS1 number
            "visible_string",
            "5705705705705702",
        )
        assert_obis_element(
            parsed_notification_body.list_items[2],
            "1.1.96.1.1.255",  # Meter type
            "visible_string",
            "6861111BN242101040",
        )
        assert_obis_element(
            parsed_notification_body.list_items[3],
            "1.1.1.7.0.255",  # P14
            "double_long_unsigned",
            1896,
        )
        assert_obis_element(
            parsed_notification_body.list_items[4],
            "1.1.2.7.0.255",  # P23
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[5],
            "1.1.3.7.0.255",  # Q12
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[6],
            "1.1.4.7.0.255",  # Q34
            "double_long_unsigned",
            493,
        )
        assert_obis_element(
            parsed_notification_body.list_items[7],
            "1.1.31.7.0.255",  # IL1
            "double_long_unsigned",
            896,
        )
        assert_obis_element(
            parsed_notification_body.list_items[8],
            "1.1.32.7.0.255",  # UL1
            "long_unsigned",
            225,
        )

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [no_list_2_single_phase_real_sample, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_NO_LIST_2_SINGLE_PHASE_REAL_SAMPLE)],
        ],
    )
    def test_parse_no_list_2_single_phase_real_sample(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Parse single phase NO list number 1."""
        if llc_pdu is not None:
            parsed = kamstrup.LlcPdu.parse(llc_pdu)
            assert_apdu(parsed, 0, datetime(2021, 11, 24, 0, 0, 25))
            parsed_notification_body = parsed.information.notification_body

        if notification_body is not None:
            parsed = kamstrup.NotificationBody.parse(notification_body)
            parsed_notification_body = parsed

        assert isinstance(parsed_notification_body, construct.Container)
        assert parsed_notification_body.length == 35
        assert isinstance(parsed_notification_body.list_items, construct.ListContainer)
        assert_obis_element(
            parsed_notification_body.list_items[0],
            None,
            "visible_string",
            "Kamstrup_V0001",
        )
        assert_obis_element(
            parsed_notification_body.list_items[1],
            "1.1.0.0.5.255",  # GS1 number
            "visible_string",
            "5705705705705702",
        )
        assert_obis_element(
            parsed_notification_body.list_items[2],
            "1.1.96.1.1.255",  # Meter type
            "visible_string",
            "6861111BN242101040",
        )
        assert_obis_element(
            parsed_notification_body.list_items[3],
            "1.1.1.7.0.255",  # P14
            "double_long_unsigned",
            10050,
        )
        assert_obis_element(
            parsed_notification_body.list_items[4],
            "1.1.2.7.0.255",  # P23
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[5],
            "1.1.3.7.0.255",  # Q12
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[6],
            "1.1.4.7.0.255",  # Q34
            "double_long_unsigned",
            279,
        )
        assert_obis_element(
            parsed_notification_body.list_items[7],
            "1.1.31.7.0.255",  # IL1
            "double_long_unsigned",
            4512,
        )
        assert_obis_element(
            parsed_notification_body.list_items[8],
            "1.1.32.7.0.255",  # UL1
            "long_unsigned",
            223,
        )

        rtc = parsed_notification_body.list_items[9]
        assert isinstance(rtc, construct.Container)
        assert rtc.obis == "0.1.1.0.0.255"  # RTC
        assert rtc.value_type == "octet_string"
        assert rtc.value.datetime == datetime(2021, 11, 24, 0, 0, 25)

        assert_obis_element(
            parsed_notification_body.list_items[10],
            "1.1.1.8.0.255",  # A14
            "double_long_unsigned",
            7745250,
        )
        assert_obis_element(
            parsed_notification_body.list_items[11],
            "1.1.2.8.0.255",  # A23
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[12],
            "1.1.3.8.0.255",  # R12
            "double_long_unsigned",
            13731,
        )
        assert_obis_element(
            parsed_notification_body.list_items[13],
            "1.1.4.8.0.255",  # R12
            "double_long_unsigned",
            1141587,
        )

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [no_list_1_three_phase, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_NO_LIST_1_THREE_PHASE)],
        ],
    )
    def test_parse_no_list_1_three_phase(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Parse three phase NO list number 1."""
        if llc_pdu is not None:
            parsed = kamstrup.LlcPdu.parse(llc_pdu)
            # Kamstrup's example has a clock that is not set: 2000-01-01 with the
            # clock status invalid value, so the time has no datetime.
            assert_apdu(parsed, 0, None)
            parsed_notification_body = parsed.information.notification_body

        if notification_body is not None:
            parsed = kamstrup.NotificationBody.parse(notification_body)
            parsed_notification_body = parsed

        assert parsed_notification_body.length == 0x19
        assert isinstance(parsed_notification_body.list_items, construct.ListContainer)
        assert_obis_element(
            parsed_notification_body.list_items[0],
            None,
            "visible_string",
            "Kamstrup_V0001",
        )
        assert_obis_element(
            parsed_notification_body.list_items[1],
            "1.1.0.0.5.255",  # GS1 number
            "visible_string",
            "5706567000000000",
        )
        assert_obis_element(
            parsed_notification_body.list_items[2],
            "1.1.96.1.1.255",  # Meter type
            "visible_string",
            "000000000000000000",
        )
        assert_obis_element(
            parsed_notification_body.list_items[3],
            "1.1.1.7.0.255",  # P14
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[4],
            "1.1.2.7.0.255",  # P23
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[5],
            "1.1.3.7.0.255",  # Q12
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[6],
            "1.1.4.7.0.255",  # Q34
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[7],
            "1.1.31.7.0.255",  # IL1
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[8],
            "1.1.51.7.0.255",  # IL2
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[9],
            "1.1.71.7.0.255",  # IL3
            "double_long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[10],
            "1.1.32.7.0.255",  # UL1
            "long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[11],
            "1.1.52.7.0.255",  # UL2
            "long_unsigned",
            0,
        )
        assert_obis_element(
            parsed_notification_body.list_items[12],
            "1.1.72.7.0.255",  # UL3
            "long_unsigned",
            0,
        )

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [no_list_2_single_phase, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_NO_LIST_2_SINGLE_PHASE)],
        ],
    )
    def test_parse_no_list_2_single_phase(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Parse single phase NO list number 2."""
        if llc_pdu is not None:
            parsed = kamstrup.LlcPdu.parse(llc_pdu)
            assert_apdu(parsed, 0, datetime(2017, 8, 16, 16, 0, 5))
            parsed_notification_body = parsed.information.notification_body

        if notification_body is not None:
            parsed = kamstrup.NotificationBody.parse(notification_body)
            parsed_notification_body = parsed

        assert parsed_notification_body.length == 15
        assert isinstance(parsed_notification_body.list_items, construct.ListContainer)

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [no_list_2_three_phase, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_NO_LIST_2_THREE_PHASE)],
        ],
    )
    def test_parse_no_list_2_three_phase(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Parse three phase NO list number 2."""
        if llc_pdu is not None:
            parsed = kamstrup.LlcPdu.parse(llc_pdu)
            assert_apdu(parsed, 0, datetime(2017, 8, 16, 16, 0, 5))
            parsed_notification_body = parsed.information.notification_body

        if notification_body is not None:
            parsed = kamstrup.NotificationBody.parse(notification_body)
            parsed_notification_body = parsed

        assert parsed_notification_body.length == 35
        assert isinstance(parsed_notification_body.list_items, construct.ListContainer)


class TestDecodeKamstrup:
    """Test decode Kamstrup frames."""

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [se_list_real_sample, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_SE_LIST_REAL_SAMPLE)],
        ],
    )
    def test_decode_se_list_three_phase_real_sample(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Decode three phase SE list (real sample)."""
        if llc_pdu is not None:
            decoded = kamstrup.decode_frame_content(llc_pdu)

        if notification_body is not None:
            decoded = kamstrup.decode_notification_body(notification_body)

        assert isinstance(decoded, dict)

        if llc_pdu is not None:
            assert len(decoded) == 15
            assert decoded["meter_datetime"] == datetime(2022, 1, 24, 18, 58, 50)
        if notification_body is not None:
            assert len(decoded) == 14

        assert decoded["active_power_export"] == 0
        assert decoded["active_power_import"] == 826
        assert decoded["current_l1"] == 2.37
        assert decoded["current_l2"] == 0.89
        assert decoded["current_l3"] == 0.75
        assert decoded["list_ver_id"] == "Kamstrup_V0001"
        assert decoded["meter_id"] == "5705705705705707"
        assert decoded["meter_manufacturer"] == "Kamstrup"
        assert decoded["meter_type"] == "6841138BN245101090"
        assert decoded["reactive_power_export"] == 176
        assert decoded["reactive_power_import"] == 104
        assert decoded["voltage_l1"] == 232
        assert decoded["voltage_l2"] == 233
        assert decoded["voltage_l3"] == 236

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [no_list_1_single_phase_real_sample, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_NO_LIST_1_SINGLE_PHASE_REAL_SAMPLE)],
        ],
    )
    def test_decode_frame_no_list_1_single_phase_real_sample(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Decode three phase no list number 1."""
        if llc_pdu is not None:
            decoded = kamstrup.decode_frame_content(llc_pdu)

        if notification_body is not None:
            decoded = kamstrup.decode_notification_body(notification_body)

        assert isinstance(decoded, dict)

        if llc_pdu is not None:
            assert len(decoded) == 11
            assert decoded["meter_datetime"] == datetime(2022, 1, 17, 12, 44, 40)
        if notification_body is not None:
            assert len(decoded) == 10

        assert decoded["active_power_export"] == 0
        assert decoded["active_power_import"] == 1896
        assert decoded["current_l1"] == 8.96
        assert decoded["list_ver_id"] == "Kamstrup_V0001"
        assert decoded["meter_id"] == "5705705705705702"
        assert decoded["meter_manufacturer"] == "Kamstrup"
        assert decoded["meter_type"] == "6861111BN242101040"
        assert decoded["reactive_power_export"] == 493
        assert decoded["reactive_power_import"] == 0
        assert decoded["voltage_l1"] == 225

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [no_list_2_single_phase_real_sample, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_NO_LIST_2_SINGLE_PHASE_REAL_SAMPLE)],
        ],
    )
    def test_decode_frame_no_list_2_single_phase_real_sample(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Decode three phase no list number 1."""
        if llc_pdu is not None:
            decoded = kamstrup.decode_frame_content(llc_pdu)

        if notification_body is not None:
            decoded = kamstrup.decode_notification_body(notification_body)

        assert isinstance(decoded, dict)
        assert len(decoded) == 15
        assert decoded["active_power_export"] == 0
        assert decoded["active_power_export_total"] == 0
        assert decoded["active_power_import"] == 10050
        assert decoded["active_power_import_total"] == 77452500
        assert decoded["current_l1"] == 45.12
        assert decoded["list_ver_id"] == "Kamstrup_V0001"
        assert decoded["meter_datetime"] == datetime(2021, 11, 24, 0, 0, 25)
        assert decoded["meter_id"] == "5705705705705702"
        assert decoded["meter_manufacturer"] == "Kamstrup"
        assert decoded["meter_type"] == "6861111BN242101040"
        assert decoded["reactive_power_export"] == 279
        assert decoded["reactive_power_export_total"] == 11415870
        assert decoded["reactive_power_import"] == 0
        assert decoded["reactive_power_import_total"] == 137310
        assert decoded["voltage_l1"] == 223

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [no_list_1_three_phase, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_NO_LIST_1_THREE_PHASE)],
        ],
    )
    def test_decode_frame_no_list_1_three_phase(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Decode three phase no list number 1."""
        if llc_pdu is not None:
            decoded = kamstrup.decode_frame_content(llc_pdu)

        if notification_body is not None:
            decoded = kamstrup.decode_notification_body(notification_body)

        assert isinstance(decoded, dict)

        # The clock in the header is not set (2000-01-01, invalid value): no meter time.
        assert len(decoded) == 14
        assert "meter_datetime" not in decoded

        assert decoded["active_power_export"] == 0
        assert decoded["active_power_import"] == 0
        assert decoded["current_l1"] == 0.0
        assert decoded["current_l2"] == 0.0
        assert decoded["current_l3"] == 0.0
        assert decoded["list_ver_id"] == "Kamstrup_V0001"
        assert decoded["meter_id"] == "5706567000000000"
        assert decoded["meter_manufacturer"] == "Kamstrup"
        assert decoded["meter_type"] == "000000000000000000"
        assert decoded["reactive_power_export"] == 0
        assert decoded["reactive_power_import"] == 0
        assert decoded["voltage_l1"] == 0
        assert decoded["voltage_l2"] == 0
        assert decoded["voltage_l3"] == 0

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [no_list_2_three_phase, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_NO_LIST_2_THREE_PHASE)],
        ],
    )
    def test_decode_frame_no_list_2_three_phase(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Decode three phase no list number 2."""
        if llc_pdu is not None:
            decoded = kamstrup.decode_frame_content(llc_pdu)

        if notification_body is not None:
            decoded = kamstrup.decode_notification_body(notification_body)

        assert isinstance(decoded, dict)
        assert len(decoded) == 19
        assert decoded["active_power_export"] == 0
        assert decoded["active_power_export_total"] == 0
        assert decoded["active_power_import"] == 0
        assert decoded["active_power_import_total"] == 0
        assert decoded["current_l1"] == 0
        assert decoded["current_l2"] == 0
        assert decoded["current_l3"] == 0
        assert decoded["list_ver_id"] == "Kamstrup_V0001"
        assert decoded["meter_datetime"] == datetime(2017, 8, 16, 16, 0, 5)
        assert decoded["meter_id"] == "5706567000000000"
        assert decoded["meter_manufacturer"] == "Kamstrup"
        assert decoded["meter_type"] == "000000000000000000"
        assert decoded["reactive_power_export"] == 0
        assert decoded["reactive_power_export_total"] == 0
        assert decoded["reactive_power_import"] == 0
        assert decoded["reactive_power_import_total"] == 0
        assert decoded["voltage_l1"] == 0
        assert decoded["voltage_l2"] == 0
        assert decoded["voltage_l3"] == 0

    @pytest.mark.parametrize(
        "llc_pdu,notification_body",
        [
            [no_list_2_single_phase, None],
            [None, bytes.fromhex(NOTIFICATION_BODY_NO_LIST_2_SINGLE_PHASE)],
        ],
    )
    def test_decode_frame_no_list_2_single_phase(
        self, llc_pdu: bytes | None, notification_body: bytes | None
    ) -> None:
        """Decode single phase no list number 2."""
        if llc_pdu is not None:
            decoded = kamstrup.decode_frame_content(llc_pdu)

        if notification_body is not None:
            decoded = kamstrup.decode_notification_body(notification_body)

        assert isinstance(decoded, dict)
        assert len(decoded) == 9
        assert decoded["active_power_import"] == 0
        assert decoded["active_power_import_total"] == 0
        assert decoded["current_l1"] == 0.0
        assert decoded["list_ver_id"] == "Kamstrup_V0001"
        assert decoded["meter_datetime"] == datetime(2017, 8, 16, 16, 0, 5)
        assert decoded["meter_id"] == "5706567000000000"
        assert decoded["meter_manufacturer"] == "Kamstrup"
        assert decoded["meter_type"] == "000000000000000000"
        assert decoded["voltage_l1"] == 0


KAMSTRUP_HEADER = frames.LLC + bytes.fromhex("0f000000000c07ea0b1a03163a00ff800000")


def kamstrup_body(meter_type: str, *elements: bytes) -> bytes:
    """Kamstrup style flat structure: list id, meter id, meter type, then elements."""
    items = [
        frames.visible_string("Kamstrup_V0001"),
        frames.obis("1.1.0.0.5.255") + frames.visible_string("5706567000000000"),
        frames.obis("1.1.96.1.1.255") + frames.visible_string(meter_type),
        *elements,
    ]
    return b"\x02" + bytes([2 * len(items) - 1]) + b"".join(items)


def kamstrup_current(code: str, value: int) -> bytes:
    return frames.obis(code) + frames.double_long_unsigned(value)


@pytest.mark.parametrize(
    ("meter_type", "expected_current"),
    [
        ("6841131BN243101040", 12.34),
        ("6861111BN242101040", 12.34),
        ("68", 12.34),
        ("685", 1.234),
        ("6851131BN243101040", 1.234),
    ],
    ids=["direct-684", "direct-686", "68", "685", "ct-685"],
)
def test_kamstrup_current_scaling_by_meter_type(
    meter_type: str, expected_current: float
) -> None:
    """Kamstrup current scaler is -2 for direct meters and -3 for CT meters (685)."""
    decoded = kamstrup.decode_frame_content(
        KAMSTRUP_HEADER
        + kamstrup_body(
            meter_type,
            kamstrup_current("1.1.31.7.0.255", 1234),
            kamstrup_current("1.1.51.7.0.255", 1234),
            kamstrup_current("1.1.71.7.0.255", 1234),
        )
    )

    for current in ("current_l1", "current_l2", "current_l3"):
        assert decoded[current] == expected_current


def kamstrup_list(*items: bytes) -> bytes:
    """A Kamstrup list version followed by the given OBIS code and value items."""
    entries = [frames.visible_string("Kamstrup_V0001"), *items]
    return KAMSTRUP_HEADER + b"\x02" + bytes([2 * len(entries) - 1]) + b"".join(entries)


@pytest.mark.parametrize(
    "meter_type",
    [
        b"",
        frames.obis("1.1.96.1.1.255") + frames.double_long_unsigned(685),
        frames.obis("1.0.96.1.1.255") + frames.visible_string("6851131BN243101040"),
    ],
    ids=["missing", "number", "other-obis-groups"],
)
def test_kamstrup_current_has_direct_scaling_without_ct_meter_type(
    meter_type: bytes,
) -> None:
    items = [meter_type] if meter_type else []
    decoded = kamstrup.decode_frame_content(
        kamstrup_list(*items, kamstrup_current("1.1.31.7.0.255", 481))
    )

    assert decoded["current_l1"] == 4.81


def test_kamstrup_negative_value_is_scaled() -> None:
    decoded = kamstrup.decode_frame_content(
        kamstrup_list(frames.obis("1.1.31.7.0.255") + frames.double_long(-1234))
    )

    assert decoded["current_l1"] == -12.34


def test_kamstrup_unknown_obis_codes_with_the_same_groups_share_a_key() -> None:
    decoded = kamstrup.decode_frame_content(
        kamstrup_list(
            frames.obis("1.1.99.7.0.255") + frames.double_long_unsigned(1),
            frames.obis("1.2.99.7.0.255") + frames.double_long_unsigned(2),
        )
    )

    assert decoded["99.7.0"] == 2  # the last one


def test_kamstrup_unknown_obis_code_with_date_time_gives_datetime() -> None:
    decoded = kamstrup.decode_frame_content(
        kamstrup_list(frames.obis("1.1.99.1.0.255") + b"\x09" + frames.date_time())
    )

    assert isinstance(decoded["99.1.0"], datetime)


def test_kamstrup_null_data_value_is_left_out() -> None:
    decoded = kamstrup.decode_frame_content(
        kamstrup_list(
            frames.obis("1.1.96.1.1.255") + b"\x00",
            kamstrup_current("1.1.31.7.0.255", 1234),
        )
    )

    assert "meter_type" not in decoded


def test_kamstrup_null_data_for_missing_objects() -> None:
    """Null-data (00) as the value of an OBIS code is left out."""
    decoded = kamstrup.decode_frame_content(
        KAMSTRUP_HEADER
        + kamstrup_body(
            "6861111BN242101040",
            kamstrup_current("1.1.31.7.0.255", 1234),
            frames.obis("1.1.51.7.0.255") + b"\x00",
            frames.obis("1.1.32.7.0.255") + frames.long_unsigned(230),
        )
    )

    assert decoded["current_l1"] == 12.34
    assert decoded["voltage_l1"] == 230
    assert "current_l2" not in decoded


@pytest.mark.parametrize(
    "llc_pdu",
    [
        tests.test_kaifa.no_list_1,
        tests.test_kaifa.no_list_2,
        tests.test_kaifa.no_list_3,
    ],
    ids=["list-1", "list-2", "list-3"],
)
def test_decode_frame_content_rejects_kaifa_list(llc_pdu: bytes) -> None:
    with pytest.raises((construct.ConstructError, ValueError)):
        kamstrup.decode_frame_content(llc_pdu)


def test_unknown_obis_code_is_keyed_by_cde_groups() -> None:
    decoded = kamstrup.decode_frame_content(
        KAMSTRUP_HEADER
        + kamstrup_body(
            "6841131BN243101040",
            frames.obis("1.1.99.7.0.255") + frames.double_long_unsigned(42),
        )
    )

    assert decoded["99.7.0"] == 42


def test_kamstrup_null_value_followed_by_null_data_is_counted() -> None:
    # IL2 with null-data as its value, then a missing object as null-data, then UL1:
    # the length counts the list version 1, each OBIS code and value 2 and the extra
    # null-data octet 1.
    items = (
        frames.visible_string("Kamstrup_V0001")
        + frames.obis("1.1.51.7.0.255")
        + b"\x00"
        + b"\x00"
        + frames.obis("1.1.32.7.0.255")
        + frames.long_unsigned(230)
    )
    decoded = kamstrup.decode_frame_content(KAMSTRUP_HEADER + b"\x02\x06" + items)

    assert "current_l2" not in decoded
    assert decoded["voltage_l1"] == 230


@pytest.mark.parametrize(
    ("meter_type", "scaler"),
    [("6841131BN243101040", -2), ("6851131BN243101040", -3)],
    ids=["direct", "ct"],
)
def test_kamstrup_current_is_the_nearest_float_to_the_scaled_value(
    meter_type: str, scaler: int
) -> None:
    """Scaled currents are the decimal value as a float, without floating point noise."""
    wrong = []
    for value in range(0, 10_000, 37):
        decoded = kamstrup.decode_frame_content(
            KAMSTRUP_HEADER
            + kamstrup_body(meter_type, kamstrup_current("1.1.31.7.0.255", value))
        )["current_l1"]
        if (
            decoded != float(Decimal(value).scaleb(scaler))
            or type(decoded) is not float
        ):
            wrong.append((value, decoded))

    assert wrong == []


DIRECT_METER = "6841131BN243101040"
CT_METER = "6851131BN243101040"


@pytest.mark.parametrize(
    ("meter_type", "value", "expected"),
    [
        (DIRECT_METER, frames.double_long(-35), -0.35),
        (CT_METER, frames.double_long(-9), -0.009),
        (DIRECT_METER, frames.double_long(2147483633), 21474836.33),
        (CT_METER, frames.double_long(2147483635), 2147483.635),
        (DIRECT_METER, frames.double_long_unsigned(4294967291), 42949672.91),
        (CT_METER, frames.double_long_unsigned(4294967293), 4294967.293),
    ],
    ids=[
        "direct-negative",
        "ct-negative",
        "direct-large",
        "ct-large",
        "direct-unsigned",
        "ct-unsigned",
    ],
)
@pytest.mark.parametrize(
    ("code", "field"),
    [
        ("1.1.31.7.0.255", "current_l1"),
        ("1.1.51.7.0.255", "current_l2"),
        ("1.1.71.7.0.255", "current_l3"),
    ],
)
def test_kamstrup_negative_and_large_currents_on_all_phases_are_rounded(
    meter_type: str, value: bytes, expected: float, code: str, field: str
) -> None:
    """The values give floating point noise when they are scaled without rounding."""
    decoded = kamstrup.decode_frame_content(
        KAMSTRUP_HEADER + kamstrup_body(meter_type, frames.obis(code) + value)
    )

    assert decoded[field] == expected


@pytest.mark.parametrize("meter_type", ["6841131BN243101040", "6851131BN243101040"])
@pytest.mark.parametrize(
    "code", ["1.1.1.8.0.255", "1.1.2.8.0.255", "1.1.3.8.0.255", "1.1.4.8.0.255"]
)
def test_kamstrup_energy_with_scaler_one_stays_an_integer(
    meter_type: str, code: str
) -> None:
    decoded = kamstrup.decode_frame_content(
        KAMSTRUP_HEADER
        + kamstrup_body(
            meter_type, frames.obis(code) + frames.double_long_unsigned(7745250)
        )
    )
    (energy,) = (v for k, v in decoded.items() if k.endswith("_total"))

    assert energy == 77452500
    assert type(energy) is int


def _dlms_push_1(
    power_factors: tuple[int, int, int, int] = (30, 86, 84, 83),
    import_energies: tuple[int, int, int] = (1200000, 2400000, 3600000),
    export_energies: tuple[int, int, int] = (500, 1000, 2000),
) -> bytes:
    """Return the list "DLMS push 1" (Kamstrup 5512-2584, 5.2.1), as Danish meters
    may send it, with made-up default values that agree with each other.

    The power of each phase is about voltage times current times power factor, and
    the energy of the phases adds up to the total.
    """
    pf_l1, pf_l2, pf_l3, pf_total = power_factors
    value = frames.double_long_unsigned
    pairs = [
        ("1.1.1.8.0.255", value(sum(import_energies))),
        ("1.1.2.8.0.255", value(sum(export_energies))),
        ("1.1.3.8.0.255", value(300000)),
        ("1.1.4.8.0.255", value(2000000)),
        ("1.1.0.0.1.255", value(12345678)),
        ("1.1.1.7.0.255", value(1107)),
        ("1.1.2.7.0.255", value(0)),
        ("1.1.3.7.0.255", value(0)),
        ("1.1.4.7.0.255", value(700)),
        ("0.1.1.0.0.255", b"\x09" + frames.date_time()),
        ("1.1.32.7.0.255", frames.long_unsigned(230)),
        ("1.1.52.7.0.255", frames.long_unsigned(231)),
        ("1.1.72.7.0.255", frames.long_unsigned(229)),
        ("1.1.31.7.0.255", value(52)),
        ("1.1.51.7.0.255", value(210)),
        ("1.1.71.7.0.255", value(340)),
        ("1.1.21.7.0.255", value(36)),
        ("1.1.41.7.0.255", value(417)),
        ("1.1.61.7.0.255", value(654)),
        ("1.1.33.7.0.255", frames.long_unsigned(pf_l1)),
        ("1.1.53.7.0.255", frames.long_unsigned(pf_l2)),
        ("1.1.73.7.0.255", frames.long_unsigned(pf_l3)),
        ("1.1.13.7.0.255", frames.long_unsigned(pf_total)),
        ("1.1.22.7.0.255", value(0)),
        ("1.1.42.7.0.255", value(0)),
        ("1.1.62.7.0.255", value(0)),
        ("1.1.22.8.0.255", value(export_energies[0])),
        ("1.1.42.8.0.255", value(export_energies[1])),
        ("1.1.62.8.0.255", value(export_energies[2])),
        ("1.1.21.8.0.255", value(import_energies[0])),
        ("1.1.41.8.0.255", value(import_energies[1])),
        ("1.1.61.8.0.255", value(import_energies[2])),
    ]
    return kamstrup_list(*(frames.obis(code) + data for code, data in pairs))


def test_dlms_push_1_has_the_power_factors() -> None:
    """Taken as hundredths: then voltage times current times power factor gives the
    power of the phase, as in Danish samples.
    """
    decoded = kamstrup.decode_frame_content(_dlms_push_1())

    assert decoded[obis_map.FIELD_POWER_FACTOR_L1] == 0.3
    assert decoded[obis_map.FIELD_POWER_FACTOR_L2] == 0.86
    assert decoded[obis_map.FIELD_POWER_FACTOR_L3] == 0.84
    assert decoded[obis_map.FIELD_POWER_FACTOR] == 0.83

    # The power of a phase is voltage times current times power factor
    voltage, current = decoded["voltage_l1"], decoded["current_l1"]
    power_factor = decoded[obis_map.FIELD_POWER_FACTOR_L1]
    assert isinstance(voltage, int)
    assert isinstance(current, float)
    assert isinstance(power_factor, float)
    power = voltage * current * power_factor
    assert power == pytest.approx(decoded["active_power_import_l1"], rel=0.05)


def test_dlms_push_1_has_the_energy_of_each_phase_as_the_total() -> None:
    """The phases add up to the total, so they get its scaler."""
    decoded = kamstrup.decode_frame_content(_dlms_push_1())

    phases_import: list[object] = [
        decoded[obis_map.FIELD_ACTIVE_POWER_IMPORT_TOTAL_L1],
        decoded[obis_map.FIELD_ACTIVE_POWER_IMPORT_TOTAL_L2],
        decoded[obis_map.FIELD_ACTIVE_POWER_IMPORT_TOTAL_L3],
    ]
    phases_export: list[object] = [
        decoded[obis_map.FIELD_ACTIVE_POWER_EXPORT_TOTAL_L1],
        decoded[obis_map.FIELD_ACTIVE_POWER_EXPORT_TOTAL_L2],
        decoded[obis_map.FIELD_ACTIVE_POWER_EXPORT_TOTAL_L3],
    ]
    assert phases_import == [12000000, 24000000, 36000000]
    assert phases_export == [5000, 10000, 20000]
    assert all(type(energy) is int for energy in phases_import + phases_export)
    assert (
        decoded[obis_map.FIELD_ACTIVE_POWER_IMPORT_TOTAL]
        == 12000000 + 24000000 + 36000000
    )
    assert decoded[obis_map.FIELD_ACTIVE_POWER_EXPORT_TOTAL] == 5000 + 10000 + 20000


def test_dlms_push_1_has_no_values_without_a_field_name_but_the_meter_number() -> None:
    """Meter number 1 can be programmed again (Kamstrup 55121424, 2.4), so it
    is not taken for the meter id.
    """
    decoded = kamstrup.decode_frame_content(_dlms_push_1())

    unnamed = {key for key in decoded if key[0].isdigit()}
    assert unnamed == {"0.0.1"}
    assert decoded["0.0.1"] == 12345678
    assert obis_map.FIELD_METER_ID not in decoded


@pytest.mark.parametrize("meter_type", [DIRECT_METER, CT_METER])
def test_kamstrup_power_factor_and_phase_energy_scale_alike_for_ct_meters(
    meter_type: str,
) -> None:
    decoded = kamstrup.decode_frame_content(
        KAMSTRUP_HEADER
        + kamstrup_body(
            meter_type,
            frames.obis("1.1.13.7.0.255") + frames.long_unsigned(83),
            frames.obis("1.1.21.8.0.255") + frames.double_long_unsigned(7745250),
        )
    )

    assert decoded[obis_map.FIELD_POWER_FACTOR] == 0.83
    energy = decoded[obis_map.FIELD_ACTIVE_POWER_IMPORT_TOTAL_L1]
    assert energy == 77452500
    assert type(energy) is int


@pytest.mark.xfail(
    reason="no Kamstrup list known sends the energy of each tariff, and it is scaled "
    "only if its code is in the table of the decoder",
    raises=AssertionError,
    strict=True,
)
def test_energy_of_a_tariff_is_scaled_as_the_total() -> None:
    decoded = kamstrup.decode_frame_content(
        kamstrup_list(
            frames.obis("1.1.1.8.0.255") + frames.double_long_unsigned(12345),
            frames.obis("1.1.1.8.1.255") + frames.double_long_unsigned(12345),
        )
    )

    assert (
        decoded["active_power_import_total_tariff_1"]
        == decoded["active_power_import_total"]
    )
