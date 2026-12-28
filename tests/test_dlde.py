"""Test dllde."""

import decimal
import logging
import subprocess
import sys
from datetime import datetime

import pytest

from han import dlde
from han.autodecoder import AutoDecoder
from han.dlde import (
    DataReadout,
    DataSet,
    DataSetValue,
    ModeDReader,
    decode_p1_readout,
    parse_p1_readout,
    parse_p1_readout_content,
)
from han.fastframecheck import crc16_x25
from tests import frames

IDENT = b"/LGF5E360\r\n"
CRLF = b"\r\n"
END_LINE = b"!\r\n"

LINE_WITHOUT_UNIT = b"0-0:1.0.0(210106160710W)\r\n"
LINE_WITH_UNIT = b"1-0:41.7.0(0000.350*kW)\r\n"

# Landis+Gyr E360
EXAMPLE_DATA_A_LANDISGYR_360 = (
    b"/LGF5E360\r\n\r\n"
    b"0-0:1.0.0(210222161900W)\r\n"
    b"1-0:1.8.0(00000896.020*kWh)\r\n"
    b"1-0:2.8.0(00000048.792*kWh)\r\n"
    b"1-0:3.8.0(00000518.309*kVArh)\r\n"
    b"1-0:4.8.0(00000023.732*kVArh)\r\n"
    b"1-0:1.7.0(0000.000*kW)\r\n"
    b"1-0:2.7.0(0000.020*kW)\r\n"
    b"1-0:3.7.0(0000.000*kVAr)\r\n"
    b"1-0:4.7.0(0000.308*kVAr)\r\n"
    b"1-0:21.7.0(0000.000*kW)\r\n"
    b"1-0:22.7.0(0000.012*kW)\r\n"
    b"1-0:41.7.0(0000.000*kW)\r\n"
    b"1-0:42.7.0(0000.071*kW)\r\n"
    b"1-0:61.7.0(0000.063*kW)\r\n"
    b"1-0:62.7.0(0000.000*kW)\r\n"
    b"1-0:23.7.0(0000.000*kVAr)\r\n"
    b"1-0:24.7.0(0000.146*kVAr)\r\n"
    b"1-0:43.7.0(0000.000*kVAr)\r\n"
    b"1-0:44.7.0(0000.135*kVAr)\r\n"
    b"1-0:63.7.0(0000.000*kVAr)\r\n"
    b"1-0:64.7.0(0000.026*kVAr)\r\n"
    b"1-0:32.7.0(230.1*V)\r\n"
    b"1-0:52.7.0(232.2*V)\r\n"
    b"1-0:72.7.0(230.4*V)\r\n"
    b"1-0:31.7.0(000.6*A)\r\n"
    b"1-0:51.7.0(000.6*A)\r\n"
    b"1-0:71.7.0(000.3*A)\r\n"
    b"!A077"
)

EXAMPLE_DATA_B = (
    b"/XMX5LGBBFFB231314239\r\n\r\n"
    b"1-3:0.2.8(42)\r\n"
    b"0-0:1.0.0(180924132132S)\r\n"
    b"0-0:96.1.1(4532323036303137363437393334353135)\r\n"
    b"1-0:1.8.1(011522.839*kWh)\r\n"
    b"1-0:1.8.2(010310.991*kWh)\r\n"
    b"1-0:2.8.1(000000.000*kWh)\r\n"
    b"1-0:2.8.2(000000.000*kWh)\r\n"
    b"0-0:96.14.0(0002)\r\n"
    b"1-0:1.7.0(00.503*kW)\r\n"
    b"1-0:2.7.0(00.000*kW)\r\n"
    b"0-0:96.7.21(00015)\r\n"
    b"0-0:96.7.9(00005)\r\n"
    b"1-0:99.97.0(5)(0-0:96.7.19)(170520130938S)(0000005627*s)(170325044014W)(0043178677*s)\r\n"
    b"1-0:32.32.0(00002)\r\n"
    b"1-0:52.32.0(00002)\r\n"
    b"1-0:72.32.0(00002)\r\n"
    b"1-0:32.36.0(00000)\r\n"
    b"1-0:52.36.0(00000)\r\n"
    b"1-0:72.36.0(00000)\r\n"
    b"0-0:96.13.1()\r\n"
    b"0-0:96.13.0()\r\n"
    b"1-0:31.7.0(001*A)\r\n"
    b"1-0:51.7.0(001*A)\r\n"
    b"1-0:71.7.0(001*A)\r\n"
    b"1-0:21.7.0(00.086*kW)\r\n"
    b"1-0:41.7.0(00.250*kW)\r\n"
    b"1-0:61.7.0(00.166*kW)\r\n"
    b"1-0:22.7.0(00.000*kW)\r\n"
    b"1-0:42.7.0(00.000*kW)\r\n"
    b"1-0:62.7.0(00.000*kW)\r\n"
    b"0-1:24.1.0(003)\r\n"
    b"0-1:96.1.0(4731303138333430313538383732343334)\r\n"
    b"0-1:24.2.1(180924130000S)(04890.857*m3)\r\n"
    b"!\r\n"
)

EXAMPLE_DATA_C = (
    b"/ELL5\\253833635_A\r\n"
    b"\r\n"
    b"0-0:1.0.0(201020085222W)\r\n"
    b"1-0:1.8.0(00001605.055*kWh)\r\n"
    b"1-0:2.8.0(00000000.131*kWh)\r\n"
    b"1-0:3.8.0(00000003.642*kvarh)\r\n"
    b"1-0:4.8.0(00000185.707*kvarh)\r\n"
    b"1-0:1.7.0(0006.000*kW)\r\n"
    b"1-0:2.7.0(0000.000*kW)\r\n"
    b"1-0:3.7.0(0000.200*kvar)\r\n"
    b"1-0:4.7.0(0000.470*kvar)\r\n"
    b"1-0:21.7.0(0003.172*kW)\r\n"
    b"1-0:41.7.0(0000.441*kW)\r\n"
    b"1-0:61.7.0(0002.386*kW)\r\n"
    b"1-0:22.7.0(0000.000*kW)\r\n"
    b"1-0:42.7.0(0000.000*kW)\r\n"
    b"1-0:62.7.0(0000.000*kW)\r\n"
    b"1-0:23.7.0(0000.000*kvar)\r\n"
    b"1-0:43.7.0(0000.200*kvar)\r\n"
    b"1-0:63.7.0(0000.000*kvar)\r\n"
    b"1-0:24.7.0(0000.222*kvar)\r\n"
    b"1-0:44.7.0(0000.000*kvar)\r\n"
    b"1-0:64.7.0(0000.247*kvar)\r\n"
    b"1-0:32.7.0(234.4*V)\r\n"
    b"1-0:52.7.0(233.3*V)\r\n"
    b"1-0:72.7.0(235.1*V)\r\n"
    b"1-0:31.7.0(013.6*A)\r\n"
    b"1-0:51.7.0(002.0*A)\r\n"
    b"1-0:71.7.0(010.2*A)\r\n"
    b"!80FF\r\n"
)

# Landis+Gyr E360
EXAMPLE_DATA_D_LANDISGYR_360 = (
    b"/LGF5E360\r\n"
    b"\r\n"
    b"0-0:1.0.0(220204110650W)\r\n"
    b"1-0:1.8.0(00010501.076*kWh)\r\n"
    b"1-0:2.8.0(00000000.000*kWh)\r\n"
    b"1-0:3.8.0(00001761.087*kVArh)\r\n"
    b"1-0:4.8.0(00000008.391*kVArh)\r\n"
    b"1-0:1.7.0(0002.301*kW)\r\n"
    b"1-0:2.7.0(0000.000*kW)\r\n"
    b"1-0:3.7.0(0000.135*kVAr)\r\n"
    b"1-0:4.7.0(0000.000*kVAr)\r\n"
    b"1-0:21.7.0(0000.622*kW)\r\n"
    b"1-0:22.7.0(0000.000*kW)\r\n"
    b"1-0:41.7.0(0000.667*kW)\r\n"
    b"1-0:42.7.0(0000.000*kW)\r\n"
    b"1-0:61.7.0(0001.011*kW)\r\n"
    b"1-0:62.7.0(0000.000*kW)\r\n"
    b"1-0:23.7.0(0000.000*kVAr)\r\n"
    b"1-0:24.7.0(0000.208*kVAr)\r\n"
    b"1-0:43.7.0(0000.000*kVAr)\r\n"
    b"1-0:44.7.0(0000.142*kVAr)\r\n"
    b"1-0:63.7.0(0000.486*kVAr)\r\n"
    b"1-0:64.7.0(0000.000*kVAr)\r\n"
    b"1-0:32.7.0(232.1*V)\r\n"
    b"1-0:52.7.0(233.1*V)\r\n"
    b"1-0:72.7.0(231.9*V)\r\n"
    b"1-0:31.7.0(002.8*A)\r\n"
    b"1-0:51.7.0(002.9*A)\r\n"
    b"1-0:71.7.0(004.8*A)\r\n"
    b"!8012\r\n"
)

EXAMPLE_DATA_KAMSTRUP = bytes.fromhex(
    "0d0a2f4b414d350d0a0d0a302d303a312e302e302832323034303831333530323157290d0a312d303a312e382e302830303036303939352e3432342a6b5768290d0a312d303a322e382e302830303030303030302e3030302a6b5768290d0a312d303a332e382e302830303030303031322e3639362a6b56417268290d0a312d303a342e382e302830303031323534312e3830322a6b56417268290d0a312d303a312e372e3028303030322e3230322a6b57290d0a312d303a322e372e3028303030302e3030302a6b57290d0a312d303a332e372e3028303030302e3030302a6b564172290d0a312d303a342e372e3028303030302e3530352a6b564172290d0a312d303a32312e372e3028303030312e3934372a6b57290d0a312d303a34312e372e3028303030302e3036332a6b57290d0a312d303a36312e372e3028303030302e3139322a6b57290d0a312d303a32322e372e3028303030302e3030302a6b57290d0a312d303a34322e372e3028303030302e3030302a6b57290d0a312d303a36322e372e3028303030302e3030302a6b57290d0a312d303a32332e372e3028303030302e3030302a6b564172290d0a312d303a34332e372e3028303030302e3030302a6b564172290d0a312d303a36332e372e3028303030302e3030302a6b564172290d0a312d303a32342e372e3028303030302e3230342a6b564172290d0a312d303a34342e372e3028303030302e3039352a6b564172290d0a312d303a36342e372e3028303030302e3230362a6b564172290d0a312d303a33322e372e30283233352e352a56290d0a312d303a35322e372e30283233392e352a56290d0a312d303a37322e372e30283233392e312a56290d0a312d303a33312e372e30283030382e332a41290d0a312d303a35312e372e30283030302e342a41290d0a312d303a37312e372e30283030312e342a41290d0a21393246350d0a"
)


class TestModeDReader:
    """Test Mode D reader."""

    def test_incomplete(self) -> None:
        """Incomplete message should return empty."""
        reader = ModeDReader()
        assert len(reader.read(IDENT)) == 0
        assert len(reader.read(LINE_WITHOUT_UNIT)) == 0

    def test_read_item_without_unit(self) -> None:
        """Test read item without unit."""
        reader = ModeDReader()

        assert len(reader.read(IDENT)) == 0
        assert len(reader.read(CRLF)) == 0
        assert len(reader.read(LINE_WITHOUT_UNIT)) == 0
        readouts = reader.read(END_LINE)
        assert len(readouts) == 1
        assert readouts[0].as_bytes == (IDENT + CRLF + LINE_WITHOUT_UNIT + END_LINE)
        assert str(readouts[0].identification_line) == IDENT.decode("ascii").strip()
        assert readouts[0].end_line == END_LINE.decode("ascii").strip()
        assert readouts[0].payload == (CRLF + LINE_WITHOUT_UNIT)
        assert readouts[0].is_valid

        items = parse_p1_readout(readouts[0])
        assert items[0] == DataSet(
            address="0-0:1.0.0", values=[DataSetValue(value="210106160710W", unit=None)]
        )

    def test_read_item_with_unit(self) -> None:
        """Test read item without unit."""
        reader = ModeDReader()
        readout_data = IDENT + CRLF + LINE_WITHOUT_UNIT + LINE_WITH_UNIT + END_LINE
        readouts = reader.read(readout_data)
        items = parse_p1_readout(readouts[0])
        assert items[1] == DataSet(
            address="1-0:41.7.0", values=[DataSetValue(value="0000.350", unit="kW")]
        )


class TestDataReadout:
    """Test DataReadout."""

    def test_example_a_landisgyr_360(self) -> None:
        """Load example data A Landis+Gyr 360."""
        readout = DataReadout(EXAMPLE_DATA_A_LANDISGYR_360)
        assert readout.identification_line
        assert str(readout.identification_line) == "/LGF5E360"
        assert readout.identification_line.identification == "E360"
        assert readout.end_line == "!A077"
        assert readout.expected_checksum == 0xA077
        assert readout._calculated_crc == 0xA077
        assert readout.is_valid

    def test_example_b(self) -> None:
        """Load example data B."""
        readout = DataReadout(EXAMPLE_DATA_B)
        assert readout.identification_line
        assert str(readout.identification_line) == "/XMX5LGBBFFB231314239"
        assert readout.identification_line.manufacturer_id == "XMX"
        assert readout.identification_line.identification == "LGBBFFB231314239"
        assert readout.end_line == "!"

    def test_example_c(self) -> None:
        """Load example data C."""
        readout = DataReadout(EXAMPLE_DATA_C)
        assert readout.identification_line
        assert str(readout.identification_line) == "/ELL5\\253833635_A"
        assert readout.identification_line.manufacturer_id == "ELL"
        assert readout.identification_line.identification == "53833635_A"
        assert readout.end_line == "!80FF"
        assert readout.expected_checksum == 0x80FF
        assert readout._calculated_crc == 0x80FF
        assert readout.is_valid

    def test_example_d_landisgyr_360(self) -> None:
        """Load example data D Landis+Gyr E360."""
        readout = DataReadout(EXAMPLE_DATA_D_LANDISGYR_360)
        assert readout.identification_line
        assert str(readout.identification_line) == "/LGF5E360"
        assert readout.identification_line.manufacturer_id == "LGF"
        assert readout.identification_line.identification == "E360"
        assert readout.end_line == "!8012"
        assert readout.expected_checksum == 0x8012
        assert readout._calculated_crc == 0x8012
        assert readout.is_valid

    def test_example_kamstrup(self) -> None:
        """Load example data Kamstrup."""
        data = EXAMPLE_DATA_KAMSTRUP

        readout = DataReadout(data)
        assert readout.identification_line
        assert str(readout.identification_line) == "/KAM5"
        assert readout.identification_line.manufacturer_id == "KAM"
        assert readout.identification_line.identification is None
        assert readout.end_line == "!92F5"
        assert readout.expected_checksum == 0x92F5
        assert readout._calculated_crc == 0x92F5
        assert readout.is_valid


class TestParse:
    """Test parse P1 readouts."""

    def test_parse_junk(self) -> None:
        """Assert that parsing junk data return empty."""
        junk = bytes([1, 2, 3, 4, 5])
        parsed = parse_p1_readout_content(junk)
        assert len(parsed) == 0

    def test_parse_example_a_landisgyr_360(self) -> None:
        """Parse example data A Landis+Gyr 360."""
        parsed = parse_p1_readout(DataReadout(EXAMPLE_DATA_A_LANDISGYR_360))
        assert parsed[0] == DataSet(
            address="0-0:1.0.0",
            values=[DataSetValue(value="210222161900W", unit=None)],
        )

        assert parsed[1] == DataSet(
            address="1-0:1.8.0", values=[DataSetValue(value="00000896.020", unit="kWh")]
        )
        assert parsed[2] == DataSet(
            address="1-0:2.8.0", values=[DataSetValue(value="00000048.792", unit="kWh")]
        )
        assert parsed[3] == DataSet(
            address="1-0:3.8.0",
            values=[DataSetValue(value="00000518.309", unit="kVArh")],
        )
        assert parsed[4] == DataSet(
            address="1-0:4.8.0",
            values=[DataSetValue(value="00000023.732", unit="kVArh")],
        )
        assert parsed[5] == DataSet(
            address="1-0:1.7.0", values=[DataSetValue(value="0000.000", unit="kW")]
        )
        assert parsed[6] == DataSet(
            address="1-0:2.7.0", values=[DataSetValue(value="0000.020", unit="kW")]
        )
        assert parsed[7] == DataSet(
            address="1-0:3.7.0", values=[DataSetValue(value="0000.000", unit="kVAr")]
        )
        assert parsed[8] == DataSet(
            address="1-0:4.7.0", values=[DataSetValue(value="0000.308", unit="kVAr")]
        )
        assert parsed[9] == DataSet(
            address="1-0:21.7.0", values=[DataSetValue(value="0000.000", unit="kW")]
        )
        assert parsed[10] == DataSet(
            address="1-0:22.7.0", values=[DataSetValue(value="0000.012", unit="kW")]
        )
        assert parsed[11] == DataSet(
            address="1-0:41.7.0", values=[DataSetValue(value="0000.000", unit="kW")]
        )
        assert parsed[12] == DataSet(
            address="1-0:42.7.0", values=[DataSetValue(value="0000.071", unit="kW")]
        )
        assert parsed[13] == DataSet(
            address="1-0:61.7.0", values=[DataSetValue(value="0000.063", unit="kW")]
        )
        assert parsed[14] == DataSet(
            address="1-0:62.7.0", values=[DataSetValue(value="0000.000", unit="kW")]
        )
        assert parsed[15] == DataSet(
            address="1-0:23.7.0", values=[DataSetValue(value="0000.000", unit="kVAr")]
        )
        assert parsed[16] == DataSet(
            address="1-0:24.7.0", values=[DataSetValue(value="0000.146", unit="kVAr")]
        )
        assert parsed[17] == DataSet(
            address="1-0:43.7.0", values=[DataSetValue(value="0000.000", unit="kVAr")]
        )
        assert parsed[18] == DataSet(
            address="1-0:44.7.0", values=[DataSetValue(value="0000.135", unit="kVAr")]
        )
        assert parsed[19] == DataSet(
            address="1-0:63.7.0", values=[DataSetValue(value="0000.000", unit="kVAr")]
        )
        assert parsed[20] == DataSet(
            address="1-0:64.7.0", values=[DataSetValue(value="0000.026", unit="kVAr")]
        )
        assert parsed[21] == DataSet(
            address="1-0:32.7.0", values=[DataSetValue(value="230.1", unit="V")]
        )
        assert parsed[22] == DataSet(
            address="1-0:52.7.0", values=[DataSetValue(value="232.2", unit="V")]
        )
        assert parsed[23] == DataSet(
            address="1-0:72.7.0", values=[DataSetValue(value="230.4", unit="V")]
        )
        assert parsed[24] == DataSet(
            address="1-0:31.7.0", values=[DataSetValue(value="000.6", unit="A")]
        )
        assert parsed[25] == DataSet(
            address="1-0:51.7.0", values=[DataSetValue(value="000.6", unit="A")]
        )
        assert parsed[26] == DataSet(
            address="1-0:71.7.0", values=[DataSetValue(value="000.3", unit="A")]
        )

    def test_parse_multi_value_line(self) -> None:
        """Parse data block line of single data set and multiple values."""
        data_block = b"1-0:99.97.0(5)(0-0:96.7.19)(170520130938S)(0000005627*s)(170325044014W)(0043178677*s)\r\n"
        parsed = parse_p1_readout_content(data_block)
        assert parsed == [
            DataSet(
                address="1-0:99.97.0",
                values=[
                    DataSetValue(value="5", unit=None),
                    DataSetValue(value="0-0:96.7.19", unit=None),
                    DataSetValue(value="170520130938S", unit=None),
                    DataSetValue(value="0000005627", unit="s"),
                    DataSetValue(value="170325044014W", unit=None),
                    DataSetValue(value="0043178677", unit="s"),
                ],
            ),
        ]

    def test_parse_multi_dataset_line(self) -> None:
        """Parse data block line of multiple data set and multiple values."""
        data_block = (
            b"1-0:99.97.0(5)(0-0:96.7.19)(170520130938S)(0000005627*s)(170325044014W)(0043178677*s)"
            b"0-0:1.0.0(180924132132S)"
        )
        parsed = parse_p1_readout_content(data_block)
        assert parsed == [
            DataSet(
                address="1-0:99.97.0",
                values=[
                    DataSetValue(value="5", unit=None),
                    DataSetValue(value="0-0:96.7.19", unit=None),
                    DataSetValue(value="170520130938S", unit=None),
                    DataSetValue(value="0000005627", unit="s"),
                    DataSetValue(value="170325044014W", unit=None),
                    DataSetValue(value="0043178677", unit="s"),
                ],
            ),
            DataSet(
                address="0-0:1.0.0",
                values=[DataSetValue(value="180924132132S", unit=None)],
            ),
        ]


class TestDecode:
    """Test decode P1 readouts."""

    def test_decode_example(self) -> None:
        """Decode example data."""
        decoded = decode_p1_readout(DataReadout(EXAMPLE_DATA_D_LANDISGYR_360))
        expected = {
            "active_power_export": 0,
            "active_power_export_l1": 0,
            "active_power_export_l2": 0,
            "active_power_export_l3": 0,
            "active_power_export_total": 0,
            "active_power_import": 2301,
            "active_power_import_l1": 622,
            "active_power_import_l2": 667,
            "active_power_import_l3": 1011,
            "active_power_import_total": 10501076,
            "current_l1": 2.8,
            "current_l2": 2.9,
            "current_l3": 4.8,
            "meter_datetime": datetime(2022, 2, 4, 11, 6, 50),
            "meter_manufacturer_id": "LGF",
            "meter_type_id": "E360",
            "reactive_power_export": 0,
            "reactive_power_export_l1": 208,
            "reactive_power_export_l2": 142,
            "reactive_power_export_l3": 0,
            "reactive_power_export_total": 8391,
            "reactive_power_import": 135,
            "reactive_power_import_l1": 0,
            "reactive_power_import_l2": 0,
            "reactive_power_import_l3": 486,
            "reactive_power_import_total": 1761087,
            "voltage_l1": 232.1,
            "voltage_l2": 233.1,
            "voltage_l3": 231.9,
        }
        assert decoded == expected

    def test_decode_kamstrup(self) -> None:
        """Decode example data."""
        decoded = decode_p1_readout(DataReadout(EXAMPLE_DATA_KAMSTRUP))
        expected = {
            "active_power_export": 0,
            "active_power_export_l1": 0,
            "active_power_export_l2": 0,
            "active_power_export_l3": 0,
            "active_power_export_total": 0,
            "active_power_import": 2202,
            "active_power_import_l1": 1947,
            "active_power_import_l2": 63,
            "active_power_import_l3": 192,
            "active_power_import_total": 60995424,
            "current_l1": 8.3,
            "current_l2": 0.4,
            "current_l3": 1.4,
            "meter_datetime": datetime(2022, 4, 8, 13, 50, 21),
            "meter_manufacturer_id": "KAM",
            "reactive_power_export": 505,
            "reactive_power_export_l1": 204,
            "reactive_power_export_l2": 95,
            "reactive_power_export_l3": 206,
            "reactive_power_export_total": 12541802,
            "reactive_power_import": 0,
            "reactive_power_import_l1": 0,
            "reactive_power_import_l2": 0,
            "reactive_power_import_l3": 0,
            "reactive_power_import_total": 12696,
            "voltage_l1": 235.5,
            "voltage_l2": 239.5,
            "voltage_l3": 239.1,
        }
        assert decoded == expected


def test_p1_readout_with_non_ascii_byte_is_invalid() -> None:
    """Data bytes >= 0x80 are invalid in a P1 readout, even with a correct CRC."""
    body = b"/ABC5TEST\r\n\r\n1-0:1.7.0(01.000*kW)\x80\r\n!"
    readout = body + f"{frames.crc16_arc(body):04X}\r\n".encode()

    assert not dlde.DataReadout(readout).is_valid


def test_p1_readout_with_invalid_identification_line_is_invalid() -> None:
    body = b"/X\r\n\r\n1-0:1.7.0(01.000*kW)\r\n!"
    readout = body + f"{frames.crc16_arc(body):04X}\r\n".encode()

    assert not dlde.DataReadout(readout).is_valid


def p1_with_end_line(
    end_line: bytes, data_line: bytes = b"1-0:1.7.0(00.123*kW)"
) -> bytes:
    return b"/ABC5TEST\r\n\r\n" + data_line + b"\r\n" + end_line + b"\r\n"


@pytest.mark.parametrize(
    "readout",
    [
        p1_with_end_line(b"!12G4"),
        p1_with_end_line(b"!\xffBCD"),
        p1_with_end_line(b"!C79B", data_line=b"1-0:1.7.0(00!123*kW)"),
    ],
    ids=["non-hex-digit", "non-ascii", "end-character-in-data"],
)
def test_p1_readout_with_bad_end_line_is_invalid(readout: bytes) -> None:
    assert not dlde.DataReadout(readout).is_valid


def test_p1_readout_with_non_ascii_byte_has_text() -> None:
    readout = dlde.DataReadout(p1_with_end_line(b"!0000", data_line=b"1-0:1.7.0(\xff)"))

    assert "1-0:1.7.0(\\xff)" in str(readout)
    assert repr(readout) == str(readout)


def test_p1_readout_with_zero_checksum_and_other_crc_is_invalid() -> None:
    readout = dlde.DataReadout(p1_with_end_line(b"!0000"))
    assert readout.expected_checksum == 0

    assert not readout.is_valid


@pytest.mark.parametrize("readout", [b"", b" \r\n"], ids=["empty", "whitespace"])
def test_empty_p1_readout_raises_value_error(readout: bytes) -> None:
    with pytest.raises(ValueError, match="start with '/'"):
        dlde.DataReadout(readout)


def p1_power(kw: float) -> bytes:
    return frames.p1_readout("LGF5E360", [f"1-0:1.7.0({kw:06.3f}*kW)"])


def test_reader_skips_noise_and_non_ident_start_lines() -> None:
    reader = ModeDReader()

    readouts = reader.read(b"noise\r\n/X\r\nmore noise\r\n" + p1_power(1))

    assert [r.as_bytes for r in readouts] == [p1_power(1)]
    assert readouts[0].is_valid


def test_reader_discards_chunk_without_start_character() -> None:
    reader = ModeDReader()

    assert reader.read(b"noise without start character\r\n") == []
    assert [r.as_bytes for r in reader.read(p1_power(1))] == [p1_power(1)]


def test_reader_joins_lines_split_between_chunks() -> None:
    reader = ModeDReader()
    readout = p1_power(1)
    split = readout.index(b"kW")

    assert reader.read(readout[:split]) == []
    readouts = reader.read(readout[split:])

    assert [r.as_bytes for r in readouts] == [readout]
    assert readouts[0].is_valid


def test_reader_resyncs_after_lost_end_line() -> None:
    reader = ModeDReader()
    broken = p1_power(1).replace(b"!", b"#")

    readouts = reader.read(broken + p1_power(2) + p1_power(3))

    assert [r.as_bytes for r in readouts if r.is_valid] == [p1_power(2), p1_power(3)]


def test_reader_recovers_after_buffer_overflow() -> None:
    reader = ModeDReader()
    reader.read(IDENT + CRLF + LINE_WITH_UNIT * 400)

    readouts = reader.read(p1_power(2))

    assert [r.as_bytes for r in readouts if r.is_valid] == [p1_power(2)]


def big_p1_readout(n: int) -> bytes:
    lines = [f"1-0:{i}.7.0({n:06.3f}*kW)" for i in range(1, 30)]
    return frames.p1_readout("LGF5E360", lines)


def valid_bytes(readouts: list[dlde.DataReadout]) -> list[bytes]:
    return [r.as_bytes for r in readouts if r.is_valid]


def read_in_chunks(reader: ModeDReader, data: bytes, size: int) -> list[bytes]:
    return [
        b
        for i in range(0, len(data), size)
        for b in valid_bytes(reader.read(data[i : i + size]))
    ]


@pytest.mark.parametrize("size", [256, 1000, 4000])
def test_reader_keeps_all_readouts_in_dense_stream(size: int) -> None:
    readouts = [big_p1_readout(n) for n in range(30)]

    assert read_in_chunks(ModeDReader(), b"".join(readouts), size) == readouts


@pytest.mark.parametrize("size", [1, 30, 10_000])
def test_reader_finds_ident_line_after_noise_on_same_line(size: int) -> None:
    readouts = [p1_power(1), p1_power(2), p1_power(3)]
    stream = readouts[0] + b"\xff\xff" + readouts[1] + b"\x00no/ise/" + readouts[2]

    assert read_in_chunks(ModeDReader(), stream, size) == readouts


@pytest.mark.parametrize(
    ("first", "repeated"),
    [
        (IDENT + CRLF, LINE_WITH_UNIT * 30),
        (b"", b"/" + b"x" * 99),
        (b"", b"/ABC5" + b"\\a" * 5000 + CRLF),
    ],
    ids=[
        "readout without end line",
        "start character without line feed",
        "long identification line",
    ],
)
def test_reader_buffers_are_bounded(first: bytes, repeated: bytes) -> None:
    reader = ModeDReader()
    reader.read(first)
    for _ in range(1000):
        reader.read(repeated)

    assert len(reader._buffer) <= dlde._MAX_BUFFER_LENGTH
    assert len(reader._raw_data) <= dlde._MAX_BUFFER_LENGTH


def p1_readout_of_length(length: int) -> bytes:
    def readout(text_length: int) -> bytes:
        return frames.p1_readout("LGF5E360", [f"0-0:96.13.0({'A' * text_length})"])

    return readout(length - len(readout(0)))


@pytest.mark.parametrize("over", [0, 1])
def test_reader_discards_readout_over_the_limit(over: int) -> None:
    reader = ModeDReader()
    readout = p1_readout_of_length(dlde._MAX_BUFFER_LENGTH + over)

    readouts = reader.read(readout)

    assert valid_bytes(readouts) == ([] if over else [readout])
    assert reader.is_in_hunt_mode


@pytest.mark.parametrize("split_before_line_feed", [False, True])
def test_reader_finds_readout_after_too_long_line(
    split_before_line_feed: bool,
) -> None:
    reader = ModeDReader()
    readout = p1_power(2)
    stream = IDENT + CRLF + b"x" * (dlde._MAX_BUFFER_LENGTH + 10) + readout
    split = len(stream) - len(readout) + readout.index(b"\n")
    if not split_before_line_feed:
        split = len(stream)

    readouts = reader.read(stream[:split]) + reader.read(stream[split:])

    assert valid_bytes(readouts) == [readout]


def test_reader_keeps_start_character_in_data_line() -> None:
    readout = frames.p1_readout("LGF5E360", ["0-0:96.13.0(x/ABC5y)"])

    assert valid_bytes(ModeDReader().read(readout)) == [readout]


def test_reader_keeps_ident_line_after_long_noise_without_line_feed() -> None:
    reader = ModeDReader()
    readout = p1_power(1)

    assert reader.read(b"x" * (dlde._MAX_BUFFER_LENGTH + 100) + readout[:5]) == []
    assert valid_bytes(reader.read(readout[5:])) == [readout]


def test_reader_keeps_ident_line_with_start_character_after_long_noise() -> None:
    reader = ModeDReader()
    readout = frames.p1_readout("ABC5A/B", ["1-0:1.7.0(00.123*kW)"])
    split = readout.index(b"\r\n")

    reader.read(b"x" * (dlde._MAX_BUFFER_LENGTH + 100) + readout[:split])

    assert valid_bytes(reader.read(readout[split:])) == [readout]


@pytest.mark.xfail(reason="the first '!' is taken as the end line", strict=True)
def test_p1_readout_with_end_character_in_ident_line_is_valid() -> None:
    readout = frames.p1_readout("ABC5A!B", ["1-0:1.7.0(00.123*kW)"])

    assert dlde.DataReadout(readout).is_valid


@pytest.mark.xfail(reason="a checksum of any length is accepted", strict=True)
def test_p1_readout_with_checksum_longer_than_four_digits_is_invalid() -> None:
    readout = p1_power(1)
    end = readout.rindex(b"!") + 1

    assert not dlde.DataReadout(readout[:end] + b"0" + readout[end:]).is_valid


def test_p1_readout_data_lines_raise_value_error_for_non_ascii() -> None:
    readout = dlde.DataReadout(p1_power(1).replace(b"01.000", b"01.\xff00"))

    assert not readout.is_valid
    with pytest.raises(ValueError, match="ascii"):
        _ = readout.data_lines


@pytest.mark.parametrize(
    "readout",
    [
        p1_power(1).replace(b"01.000", b"01.\xff00"),
        p1_with_end_line(b"!xyz"),
        p1_with_end_line(b"!0000"),
    ],
    ids=["non-ascii", "bad end line", "wrong crc"],
)
def test_is_valid_of_invalid_p1_readout_does_not_log(
    caplog: pytest.LogCaptureFixture, readout: bytes
) -> None:
    with caplog.at_level(logging.DEBUG):
        assert not dlde.DataReadout(readout).is_valid

    assert caplog.records == []


def test_reason_for_invalid_readout_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.dlde"):
        readouts = ModeDReader().read(p1_with_end_line(b"!0000"))

    assert [r.is_valid for r in readouts] == [False]
    assert "CRC" in caplog.text


def test_decode_ignores_lines_with_multiple_values() -> None:
    """Multi value lines (like DSMR gas readings with timestamp) are not decoded."""
    decoded = dlde.decode_p1_readout_content(
        b"1-0:1.7.0(01.000*kW)\r\n0-1:24.2.1(201231235959W)(00123.456*m3)\r\n"
    )

    assert decoded == {"active_power_import": 1000}


def test_reader_skips_non_ascii_start_line() -> None:
    reader = ModeDReader()

    readouts = reader.read(b"/\xff\r\n" + p1_power(1))

    assert [r.as_bytes for r in readouts] == [p1_power(1)]


PARSE_LINE_IN_CHILD = """
import sys, threading

try:
    import resource
except ImportError:
    pass  # no memory limit on Windows; the time limit still applies
else:
    limit = 1024**3
    _, hard = resource.getrlimit(resource.RLIMIT_AS)
    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))

from han import dlde

outcome = []

def parse():
    try:
        dlde.parse_p1_readout_content(sys.argv[1].encode())
        outcome.append("parsed")
    except ValueError:
        outcome.append("rejected")

worker = threading.Thread(target=parse, daemon=True)
worker.start()
worker.join(2)
if not outcome:
    sys.exit(3)  # not finished: endless loop, out of memory or another exception
print(outcome[0])
"""


@pytest.mark.parametrize(
    "line",
    ["1-0:1.7.0(01.000*kW) ", "1-0:1.7.0(01.0", "1-0:1.7.0(01.000*kW)x"],
    ids=["trailing-space", "no-close", "trailing-text"],
)
def test_parse_line_with_trailing_text_terminates(line: str) -> None:
    # Run in a subprocess with a memory limit: the endless loop grows memory without
    # bound and cannot be interrupted.
    # The parse timeout starts after imports, so slow interpreter startup does not matter.
    result = subprocess.run(  # noqa: S603 - runs sys.executable with test-defined code and arguments
        [sys.executable, "-c", PARSE_LINE_IN_CHILD, line],
        capture_output=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr.decode()
    assert result.stdout.decode().strip() == "parsed"


@pytest.mark.parametrize(
    "line",
    ["1-0:1.7.0(01.000*kW)x)", "1-0:0.2.0((XY01))"],
    ids=["text-then-close", "nested-parentheses"],
)
def test_decode_line_ending_in_extra_close_keeps_the_other_lines(line: str) -> None:
    # A meter type in Sweden sends nested parentheses in every readout (the value here
    # is made up). The readout has a correct CRC and is valid.
    readout = DataReadout(frames.p1_readout("LGF5E360", ["1-0:1.7.0(00.500*kW)", line]))
    assert readout.is_valid

    decoded = AutoDecoder().decode_message(readout)

    assert decoded is not None
    assert decoded["active_power_import"] == 500


def test_parse_strips_whitespace_and_skips_lines_without_address_or_value() -> None:
    data_sets = parse_p1_readout_content(b" 1-0:1.7.0(00.500*kW)\t\r\n(1)\r\nabc\r\n")

    assert [(d.address, d.values[0].value) for d in data_sets] == [
        ("1-0:1.7.0", "00.500")
    ]


@pytest.mark.parametrize(
    ("line", "name", "expected"),
    [
        ("1-0:21.7.0(0001.023*kW)", "active_power_import_l1", 1023),
        ("1-0:3.8.0(00000518.309*kVArh)", "reactive_power_import_total", 518309),
    ],
)
def test_kilo_unit_is_scaled_exactly(line: str, name: str, expected: int) -> None:
    decoded = dlde.decode_p1_readout_content(f"{line}\r\n".encode())

    assert decoded[name] == expected
    assert type(decoded[name]) is int


def test_every_kilowatt_below_ten_with_three_decimals_is_whole_watts() -> None:
    wrong = [
        watts
        for watts in range(10_000)
        if (
            value := dlde.decode_p1_readout_content(
                f"1-0:1.7.0({watts // 1000:02d}.{watts % 1000:03d}*kW)\r\n".encode()
            )["active_power_import"]
        )
        != watts
        or type(value) is not int
    ]

    assert wrong == []


@pytest.mark.parametrize(
    ("line", "name", "expected"),
    [
        ("1-0:1.8.0(009699947*Wh)", "active_power_import_total", 9699947),
        ("1-0:1.7.0(000000274*W)", "active_power_import", 274),
        ("1-0:1.8.0(12345678.123*Wh)", "active_power_import_total", 12345678.123),
        ("1-0:1.7.0(1234.123*W)", "active_power_import", 1234.123),
        ("1-0:9.7.0(1234.123*VA)", "apparent_power_import", 1234.123),
        ("1-0:9.8.0(000001234*VAh)", "9.8.0", 1234),
        ("1-0:9.7.0(0001.234*kVA)", "apparent_power_import", 1234),
        ("1-0:9.8.0(0001.234*kVAh)", "9.8.0", 1234),
    ],
)
def test_watt_and_volt_ampere_units_give_numbers(
    line: str, name: str, expected: float
) -> None:
    decoded = dlde.decode_p1_readout_content(f"{line}\r\n".encode())

    assert decoded[name] == expected
    assert type(decoded[name]) is type(expected)


READOUTS_WITHOUT_VALUES = [
    pytest.param(frames.p1_readout("KAM5MP123", []), id="no data lines"),
    pytest.param(
        frames.p1_readout("KAM5MP123", ["0-1:24.2.1(201231235959W)(00123.456*m3)"]),
        id="only a line with several values",
    ),
    pytest.param(
        frames.p1_readout("KAM5MP123", ["(1)", "abc"]),
        id="only lines without address",
    ),
    pytest.param(
        frames.p1_readout("KAM5MP123", ["1-0:1.7.0(abc*kW)"]),
        id="only a line that cannot be read",
    ),
]
IDENTIFICATION_ONLY = {"meter_manufacturer_id": "KAM", "meter_type_id": "MP123"}


@pytest.mark.parametrize("readout", READOUTS_WITHOUT_VALUES)
def test_readout_without_values_gives_the_identification(readout: bytes) -> None:
    assert decode_p1_readout(DataReadout(readout)) == IDENTIFICATION_ONLY


@pytest.mark.parametrize("readout", READOUTS_WITHOUT_VALUES)
def test_autodecoder_gives_the_identification_of_a_readout_without_values(
    readout: bytes,
) -> None:
    decoder = AutoDecoder()

    assert decoder.decode_message(DataReadout(readout)) == IDENTIFICATION_ONLY
    assert decoder.previous_success_decoder == "P1"


def test_content_with_only_lines_with_several_values_is_rejected() -> None:
    content = b"0-1:24.2.1(201231235959W)(00123.456*m3)\r\n"
    (line,) = dlde.parse_p1_readout_content(content)
    assert len(line.values) == 2

    with pytest.raises(ValueError, match="no values"):
        dlde.decode_p1_readout_content(content)


def _decoded_line(line: str) -> dict[str, object]:
    return dict(dlde.decode_p1_readout_content(f"{line}\r\n".encode()))


# A line of a known field is a warning the first time, any other line at debug level.
WARNING, DEBUG = logging.WARNING, logging.DEBUG
LINES_LEFT_OUT = [
    *(
        pytest.param(f"1-0:1.7.0({value})", "Not a number", WARNING, id=value)
        for value in (
            "abc*kW",
            "*kW",
            "*W",
            "nan*kW",
            "snan*kW",
            "inf*W",
            "-inf*kWh",
            "1e999*kWh",
            "1e999999*kW",
            "1e1000000*W",
            "-1e999999*kWh",
            "nan*VA",
        )
    ),
    *(
        pytest.param(f"1-0:32.7.0({value})", "Not a number", WARNING, id=value)
        for value in ("nan*V", "inf*A", "1e999*var", "-inf*varh")
    ),
    *(
        pytest.param(
            f"1-0:13.7.0({value})", "Not a number", WARNING, id=f"power factor {value}"
        )
        for value in ("nan", "inf", "1e999", "", "high", "0,9")
    ),
    pytest.param(
        "0-0:1.0.0(11.01.2024 09:35)",
        "Not a P1 time",
        WARNING,
        id="time in another format",
    ),
    pytest.param(
        "0-0:1.0.0(240230120000W)", "day", WARNING, id="time that does not exist"
    ),
    *(
        pytest.param(f"1-0:14.7.0({value})", reason, WARNING, id=f"frequency {value}")
        for value, reason in (
            ("abc*Hz", "Not a number"),
            ("nan*Hz", "Not a number"),
            ("inf*Hz", "Not a number"),
        )
    ),
    *(
        pytest.param(
            f"0-0:96.7.21({value})", "count", WARNING, id=f"power failures {value}"
        )
        for value in (
            "",
            "abc",
            "1.5",
            "-1",
            "+1",
            "1_0",
            " 5",
            "5 ",
            "10*s",
            "4*kW",
            "4*V",
            "4*",
        )
    ),
    pytest.param("F.F(00000000)", "obis", DEBUG, id="address with letters"),
    pytest.param(
        "1-0:1.6.0(250903174500S)(02.398*kW)", "2 values", DEBUG, id="several values"
    ),
    # Lines that cannot be split into address and values (a Belgian meter sends the
    # line with two unit separators)
    pytest.param(
        "1-1:31.4.0(100.0*A,-100.0*A)", "separators", DEBUG, id="two unit separators"
    ),
    pytest.param("1-0:1.7.0(00.5*k*W)", "separators", WARNING, id="known field, two *"),
    pytest.param("1-0:99.9.9(abc", "Missing ')'", DEBUG, id="no close"),
    pytest.param("1-0:99.9.9(1)x", "Text after", DEBUG, id="text after the value"),
]


@pytest.mark.parametrize(("line", "reason", "level"), LINES_LEFT_OUT)
def test_line_that_cannot_be_read_is_left_out_and_logged(
    line: str, reason: str, level: int, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.dlde"):
        decoded = dlde.decode_p1_readout_content(
            f"{line}\r\n1-0:2.7.0(00.500*kW)\r\n".encode()
        )

    assert decoded == {"active_power_export": 500}
    address = line[: line.index("(")]
    (record,) = [r for r in caplog.records if address in r.getMessage()]
    assert record.levelno == level
    assert reason in record.getMessage()


@pytest.mark.parametrize(
    ("line", "name"),
    [
        ("1-0:32.7.0(230*V)", "voltage_l1"),
        ("1-0:32.7.0(230.0*V)", "voltage_l1"),
        ("1-0:31.7.0(005*A)", "current_l1"),
        ("1-0:3.7.0(0000123*var)", "reactive_power_import"),
        ("1-0:3.8.0(0000123*varh)", "reactive_power_import_total"),
    ],
)
def test_voltage_current_var_and_varh_are_floats(line: str, name: str) -> None:
    assert type(_decoded_line(line)[name]) is float


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("-0001.023*kW", -1023),
        ("-00.000*kW", 0),
        ("-1234.5*W", -1234.5),
        ("0001*kW", 1000),
        ("1.5*kW", 1500),
        ("1.0234*kW", 1023.4),
        ("1.0230*kW", 1023),
        ("1234.0*W", 1234),
        ("99999999.999*kWh", 99999999999),
        ("1.5*KW", 1500),
        ("1.5*Kw", 1500),
        ("1.5*KWH", 1500),
        ("1.5*KVAH", 1500),
        ("1.5*KVAR", 1500),
        ("1500*WH", 1500),
        ("1500*vah", 1500),
    ],
)
def test_power_and_energy_are_integers_when_whole(value: str, expected: float) -> None:
    decoded = _decoded_line(f"1-0:1.7.0({value})")["active_power_import"]

    assert decoded == expected
    assert type(decoded) is type(expected)


def test_readout_with_one_value_among_lines_without_values_is_decoded() -> None:
    readout = frames.p1_readout(
        "KAM5",
        ["(1)", "abc", "1-0:1.7.0(00.500*kW)", "0-1:24.2.1(201231235959W)(1*m3)"],
    )

    assert AutoDecoder().decode_message(DataReadout(readout)) == {
        "active_power_import": 500,
        "meter_manufacturer_id": "KAM",
    }


def test_unit_with_a_space_is_read() -> None:
    assert _decoded_line("1-0:1.7.0(1.5* kW)")["active_power_import"] == 1500


def test_scaling_does_not_depend_on_the_decimal_context() -> None:
    # With a precision of 3 in the context of the caller, 1023 would be 1.02E+3.
    with decimal.localcontext() as context:
        context.prec = 3
        assert _decoded_line("1-0:1.7.0(0001.023*kW)")["active_power_import"] == 1023


def test_value_with_many_digits_just_off_a_whole_number_is_a_float() -> None:
    # 29 nines times 1000 needs 32 digits; the default precision of 28 rounds it up.
    decoded = _decoded_line("1-0:1.7.0(0.99999999999999999999999999999*kW)")

    assert type(decoded["active_power_import"]) is float


def test_value_with_more_digits_than_the_format_allows_is_scaled_exactly() -> None:
    # 45 significant digits, more than the 32 characters the format allows.
    decoded = _decoded_line(f"1-0:1.7.0(0.{'9' * 45}*kW)")

    assert type(decoded["active_power_import"]) is float


def test_reader_keeps_a_readout_as_long_as_dsmr_5_allows() -> None:
    # DSMR P1 5.0.2, 6.1: 115200 baud and the whole telegram within 1 s, that is about
    # 11 520 characters.
    readout = p1_readout_of_length(11_520)

    assert valid_bytes(ModeDReader().read(readout)) == [readout]


def test_line_of_an_m_bus_device_is_logged_at_debug_level(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.dlde"):
        dlde.decode_p1_readout_content(b"0-0:96.1.1(4B3845)\r\n0-1:96.1.0(323232)\r\n")

    (record,) = [r for r in caplog.records if "0-1:96.1.0" in r.getMessage()]
    assert record.levelno == logging.DEBUG
    assert "M-Bus" in record.getMessage()


def test_of_several_lines_with_the_same_key_the_last_is_kept() -> None:
    # The second line is the identifier of an M-Bus device (DSMR P1 5.0.2, 6.12).
    decoded = dlde.decode_p1_readout_content(
        b"0-0:96.1.0(4B3845)\r\n0-1:96.1.0(323232)\r\n"
    )

    assert decoded == {"meter_id": "323232"}


def test_readout_with_a_line_that_cannot_be_read_is_decoded_without_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    readout = DataReadout(
        frames.p1_readout("KAM5MP123", ["F.F(00000000)", "1-0:1.7.0(00.500*kW)"])
    )
    assert readout.is_valid
    decoder = AutoDecoder()

    with caplog.at_level(logging.DEBUG):
        results = [decoder.decode_message(readout) for _ in range(12)]

    assert results == [{**IDENTIFICATION_ONLY, "active_power_import": 500}] * 12
    assert decoder.previous_success_decoder == "P1"
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_only_lines_of_m_bus_devices_are_logged_as_such(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.dlde"):
        decode_p1_readout(DataReadout(EXAMPLE_DATA_B))

    m_bus = [r.getMessage() for r in caplog.records if "M-Bus" in r.getMessage()]
    assert m_bus
    assert all("address='0-1:" in message for message in m_bus)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("230.0* V ", 230.0), ("5*A ", 5.0), ("1.5*kW ", 1500), ("1.5*  ", "1.5")],
)
def test_unit_with_spaces_around_it_is_read(value: str, expected: object) -> None:
    (decoded,) = _decoded_line(f"1-0:32.7.0({value})").values()

    assert decoded == expected
    assert type(decoded) is type(expected)


@pytest.mark.parametrize(("length", "kept"), [(16383, True), (16384, False)])
def test_reader_limit_is_16383_bytes(length: int, kept: bool) -> None:
    readout = p1_readout_of_length(length)
    next_readout = p1_power(1.0)

    read = valid_bytes(ModeDReader().read(readout + next_readout))

    assert read == ([readout, next_readout] if kept else [next_readout])


def test_text_value_with_several_unit_separators_does_not_reject_the_readout() -> None:
    decoded = dlde.decode_p1_readout_content(
        b"0-0:96.13.0(a*b*c)\r\n1-0:2.7.0(00.500*kW)\r\n"
    )

    assert decoded["active_power_export"] == 500


def _levels(caplog: pytest.LogCaptureFixture, address: str) -> list[int]:
    return [r.levelno for r in caplog.records if address in r.getMessage()]


def test_known_field_that_cannot_be_read_is_a_warning_the_first_time(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.dlde"):
        for line in ("1-0:1.7.0(abc*kW)", "1-0:1.7.0(nan*kW)", "1-0:2.7.0(x*kW)"):
            dlde.decode_p1_readout_content(f"{line}\r\n1-0:3.7.0(1*kvar)\r\n".encode())

    assert _levels(caplog, "not ") == [logging.WARNING, logging.DEBUG, logging.WARNING]


@pytest.mark.parametrize(
    "line",
    ["F.F(00000000)", "1-0:1.6.0(250903174500S)(02.398*kW)", "1-0:99.99.0(abc*kW)"],
    ids=["address with letters", "several values", "unknown field"],
)
def test_other_line_that_cannot_be_read_stays_at_debug_level(
    line: str, caplog: pytest.LogCaptureFixture
) -> None:
    content = f"{line}\r\n1-0:2.7.0(00.500*kW)\r\n".encode()
    with caplog.at_level(logging.DEBUG, logger="han.dlde"):
        dlde.decode_p1_readout_content(content)
        dlde.decode_p1_readout_content(content)

    assert _levels(caplog, line[: line.index("(")]) == [logging.DEBUG] * 2


@pytest.mark.parametrize(
    "value",
    [
        "20240111 09:35:00",
        "2024-01-11 09:35:00",
        "240111093500",
        "240111093500W",
        "240111093500S",
    ],
    ids=["NES", "with dashes", "DSMR without suffix", "DSMR winter", "DSMR summer"],
)
def test_meter_time_is_read_as_naive_local_time(value: str) -> None:
    decoded = dlde.decode_p1_readout_content(
        f"0-0:1.0.0({value})\r\n1-0:1.7.0(00.500*kW)\r\n".encode()
    )
    meter_time = decoded.get("meter_datetime")

    assert meter_time == datetime(2024, 1, 11, 9, 35)
    assert isinstance(meter_time, datetime)
    assert meter_time.tzinfo is None


def test_nes_readout_gives_the_meter_time() -> None:
    readout = DataReadout(
        frames.p1_readout(
            "NES5:83335-3E", ["0-0:1.0.0(20240111 09:35:00)", "1-0:1.7.0(00.500*kW)"]
        )
    )

    decoded = AutoDecoder().decode_message(readout)

    assert decoded is not None
    assert decoded["meter_datetime"] == datetime(2024, 1, 11, 9, 35)


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("240111093500X", "Not a P1 time"),
        ("240111093500WW", "Not a P1 time"),
        ("24011109350W", "Not a P1 time"),
        ("240111093500w", "Not a P1 time"),
        ("2024-0111 09:35:00", "Not a P1 time"),
        ("202401-11 09:35:00", "Not a P1 time"),
        ("2024-01-11T09:35:00", "Not a P1 time"),
        ("20240111 09:35", "Not a P1 time"),
        ("20241311 09:35:00", "month"),
        ("2024-02-30 09:35:00", "day"),
        ("241311093500W", "month"),
        ("20240111 24:00:00", "hour"),
    ],
)
def test_meter_time_in_another_form_or_that_does_not_exist_is_left_out(
    value: str, reason: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.dlde"):
        decoded = dlde.decode_p1_readout_content(
            f"0-0:1.0.0({value})\r\n1-0:1.7.0(00.500*kW)\r\n".encode()
        )

    assert decoded == {"active_power_import": 500}
    assert any(
        "0-0:1.0.0" in r.getMessage() and reason in r.getMessage()
        for r in caplog.records
    )


def test_p1_power_factors_have_field_names() -> None:
    """As P1 meters send them, with decimals and no unit."""
    readout = (
        b"/ISk5\\2MT382-1000\r\n\r\n"
        b"1-0:1.8.0(00001234.567*kWh)\r\n"
        b"1-0:13.7.0(0.992)\r\n"
        b"1-0:33.7.0(0.781)\r\n"
        b"1-0:53.7.0(0.989)\r\n"
        b"1-0:73.7.0(0.646)\r\n"
        b"!"
    )

    decoded = decode_p1_readout(DataReadout(readout))

    assert decoded["power_factor"] == 0.992
    assert decoded["power_factor_l1"] == 0.781
    assert decoded["power_factor_l2"] == 0.989
    assert decoded["power_factor_l3"] == 0.646


def test_p1_phase_energy_has_field_names_in_wh() -> None:
    """The names are written out: integrations make their sensors from them."""
    readout = (
        b"/ISk5\\2MT382-1000\r\n\r\n"
        b"1-0:21.8.0(00000123.456*kWh)\r\n"
        b"1-0:41.8.0(00000002.000*kWh)\r\n"
        b"1-0:61.8.0(00000003.000*kWh)\r\n"
        b"1-0:22.8.0(00000004.000*kWh)\r\n"
        b"1-0:42.8.0(00000005.000*kWh)\r\n"
        b"1-0:62.8.0(00000001.000*kWh)\r\n"
        b"!"
    )

    decoded = decode_p1_readout(DataReadout(readout))

    assert {k: v for k, v in decoded.items() if "total" in k} == {
        "active_power_import_total_l1": 123456,
        "active_power_import_total_l2": 2000,
        "active_power_import_total_l3": 3000,
        "active_power_export_total_l1": 4000,
        "active_power_export_total_l2": 5000,
        "active_power_export_total_l3": 1000,
    }
    assert all(type(v) is int for k, v in decoded.items() if "total" in k)


def test_p1_power_factor_with_a_unit_it_does_not_know_is_kept_as_text() -> None:
    """Only a power factor without a unit is taken for a number."""
    readout = b"/ISk5\\2MT382-1000\r\n\r\n1-0:13.7.0(99.2*%)\r\n1-0:33.7.0(0.5)\r\n!"

    decoded = decode_p1_readout(DataReadout(readout))

    assert decoded["power_factor"] == "99.2"
    assert decoded["power_factor_l1"] == 0.5


@pytest.mark.parametrize("unit", ["kWh", "V"])
def test_p1_power_factor_with_a_unit_of_another_kind_is_kept_as_text(unit: str) -> None:
    """A power factor in kWh would else be scaled to 2000."""
    readout = f"/ISk5\\2MT382-1000\r\n\r\n1-0:13.7.0(2*{unit})\r\n!".encode()

    decoded = decode_p1_readout(DataReadout(readout))

    assert decoded["power_factor"] == "2"


def test_p1_whole_power_factor_is_a_float() -> None:
    readout = b"/ISk5\\2MT382-1000\r\n\r\n1-0:13.7.0(1.000)\r\n!"

    decoded = decode_p1_readout(DataReadout(readout))

    assert decoded["power_factor"] == 1.0
    assert type(decoded["power_factor"]) is float


@pytest.mark.parametrize(
    "ident",
    ["Ene5\\XS210 ESMR 5.0", "Ene5\\T210-D ESMR5.0", "ene5T211"],
    ids=["xs210", "t210-d", "all-lowercase"],
)
def test_reader_reads_readout_with_lowercase_manufacturer_letters(ident: str) -> None:
    # Meters of a Dutch grid operator send "/Ene5\..." as identification line.
    readouts = ModeDReader().read(frames.p1_readout(ident, ["1-0:1.7.0(00.500*kW)"]))

    assert len(readouts) == 1
    assert readouts[0].is_valid
    assert readouts[0].identification_line.manufacturer_id == ident[:3]
    assert AutoDecoder().decode_message(readouts[0]) == {
        "active_power_import": 500,
        "meter_manufacturer_id": ident[:3],
        "meter_type_id": readouts[0].identification_line.identification,
    }


def test_reader_starts_again_at_lowercase_identification_line_in_a_readout() -> None:
    # The identification line of a readout whose end was lost, then a readout of a
    # meter that sends lower case letters: the reader matches the line at its start.
    unfinished = b"/LGF5E360\r\n\r\n1-0:1.7.0(00.100*kW)\r\n"
    readout = frames.p1_readout("Ene5\\XS210 ESMR 5.0", ["1-0:1.7.0(00.500*kW)"])

    (read,) = ModeDReader().read(unfinished + readout)

    assert read.as_bytes == readout


def test_line_starting_like_an_identification_line_starts_a_new_readout() -> None:
    # A data line starts with an address, so a line like "/abc5" is taken as the
    # identification line of a new readout, as "/ABC5" was before.
    readouts = ModeDReader().read(
        b"/LGF5E360\r\n\r\n1-0:1.7.0(00.500*kW)\r\n/abc5\r\n!\r\n"
    )

    assert [r.identification_line.manufacturer_id for r in readouts] == ["abc"]


def test_line_with_several_data_sets_is_left_out_as_a_whole() -> None:
    decoded = dlde.decode_p1_readout_content(
        b"1-0:1.8.0(000001.000*kWh)1-0:1.7.0(0.5*k*W)\r\n1-0:2.7.0(00.500*kW)\r\n"
    )

    assert decoded == {"active_power_export": 500}


def test_content_with_only_lines_that_cannot_be_split() -> None:
    content = b"1-0:1.7.0(1*kW\r\n1-0:2.7.0(1*k*W)\r\n"

    assert dlde.parse_p1_readout_content(content) == []
    with pytest.raises(ValueError, match="no values"):
        dlde.decode_p1_readout_content(content)
    decoded = AutoDecoder().decode_message(
        DataReadout(frames.p1_readout("Ene5T211", content.decode().splitlines()))
    )
    assert decoded == {"meter_manufacturer_id": "Ene", "meter_type_id": "T211"}


def test_line_that_cannot_be_split_is_logged_escaped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="han.dlde"):
        dlde.decode_p1_readout_content(
            b"1-0:99.9.9(1)\x1b[2J\r\n1-0:2.7.0(00.500*kW)\r\n"
        )

    assert not any("\x1b" in r.getMessage() for r in caplog.records)
    assert any("\\x1b" in r.getMessage() for r in caplog.records)


STOEN_LINES = [
    "0-0:1.0.0(260101120000W)",
    "1-0:1.8.0(001234.567*kWh)",
    "1-0:1.7.0(00.500*kW)",
]


def test_crc16_x25_check_value() -> None:
    assert frames.crc16_x25(b"123456789") == 0x906E


def test_p1_readout_with_x25_checksum_low_byte_first_is_valid() -> None:
    # Elgama GAMA 350 meters of a Polish grid operator end the readout with
    # CRC-16/X-25, low byte first, instead of CRC-16/ARC.
    readout = DataReadout(frames.p1_readout_x25("EGM5SM310", STOEN_LINES))

    assert readout.is_valid
    assert AutoDecoder().decode_message(readout) == {
        "meter_datetime": datetime(2026, 1, 1, 12, 0),
        "active_power_import_total": 1234567,
        "active_power_import": 500,
        "meter_manufacturer_id": "EGM",
        "meter_type_id": "SM310",
    }


def test_reader_gives_p1_readout_with_x25_checksum() -> None:
    raw = frames.p1_readout_x25("EGM5SM310", STOEN_LINES)

    (readout,) = ModeDReader().read(b"noise\r\n" + raw)

    assert readout.as_bytes == raw
    assert readout.is_valid


def _body(readout: bytes) -> bytes:
    """Return the readout up to and including "!", which the checksum covers."""
    return readout[: readout.rindex(b"!") + 1]


def _with_end(readout: bytes, checksum: str) -> bytes:
    return _body(readout) + checksum.encode() + b"\r\n"


def test_p1_readout_with_other_orders_of_the_checksums_is_not_valid() -> None:
    raw = frames.p1_readout_x25("EGM5SM310", STOEN_LINES)
    body = _body(raw)
    x25, arc = frames.crc16_x25(body), frames.crc16_arc(body)

    for checksum in (
        f"{x25:04X}",  # X-25, high byte first
        f"{arc & 0xFF:02X}{arc >> 8:02X}",  # ARC, low byte first
        f"{(x25 + 1) & 0xFF:02X}{(x25 + 1) >> 8 & 0xFF:02X}",  # X-25 off by one
    ):
        assert not DataReadout(_with_end(raw, checksum)).is_valid, checksum


def test_wrong_checksum_reason_names_both_checksums() -> None:
    raw = frames.p1_readout_x25("EGM5SM310", STOEN_LINES)
    readout = DataReadout(_with_end(raw, "0000"))

    body = _body(raw)
    arc, x25 = frames.crc16_arc(body), frames.crc16_x25(body)

    assert readout._invalid_reason() == (
        f"CRC-16/ARC is {arc:04X} and CRC-16/X-25 low byte first is "
        f"{x25 & 0xFF:02X}{x25 >> 8:02X}, end line has 0000"
    )


def test_x25_is_not_computed_when_the_arc_checksum_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Most meters send CRC-16/ARC: they pay for one checksum only
    def not_called(data: bytes) -> int:
        raise AssertionError(data)

    monkeypatch.setattr(dlde, "crc16_x25", not_called)

    assert DataReadout(frames.p1_readout("EGM5SM310", STOEN_LINES)).is_valid


def test_x25_is_computed_once_per_readout(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[bytes] = []

    def counted(data: bytes) -> int:
        calls.append(bytes(data))
        return crc16_x25(data)

    monkeypatch.setattr(dlde, "crc16_x25", counted)
    readout = DataReadout(frames.p1_readout_x25("EGM5SM310", STOEN_LINES))

    assert readout.is_valid
    assert readout.is_valid
    assert len(calls) == 1


def test_no_checksum_is_computed_for_a_readout_without_crc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def not_called(data: bytes) -> int:
        raise AssertionError(data)

    monkeypatch.setattr(dlde, "crc16_x25", not_called)
    monkeypatch.setattr(
        DataReadout, "_calculated_crc", property(lambda _: not_called(b""))
    )

    assert DataReadout(
        _with_end(frames.p1_readout("EGM5SM310", STOEN_LINES), "")
    ).is_valid


@pytest.mark.parametrize(
    ("raw", "computed"),
    [
        (frames.p1_readout("EGM5SM310", STOEN_LINES), 1),
        (frames.p1_readout_x25("EGM5SM310", STOEN_LINES), 2),
    ],
    ids=["arc", "x25"],
)
def test_checksums_are_computed_when_asked_for_and_once(
    monkeypatch: pytest.MonkeyPatch, raw: bytes, computed: int
) -> None:
    # Each checksum reads the bytes it covers once
    reads: list[int] = []
    covered = vars(DataReadout)["_checked_bytes"].fget

    def counted(readout: DataReadout) -> bytes:
        reads.append(1)
        return bytes(covered(readout))

    monkeypatch.setattr(DataReadout, "_checked_bytes", property(counted))
    readout = DataReadout(raw)
    assert reads == []

    assert readout.is_valid
    assert readout.is_valid
    assert readout._invalid_reason() is None
    assert len(reads) == computed


def test_p1_readout_with_arc_checksum_is_still_valid() -> None:
    readout = DataReadout(frames.p1_readout("EGM5SM310", STOEN_LINES))

    assert readout.is_valid


def test_reader_starts_again_at_a_readout_with_x25_checksum_after_a_cut_one() -> None:
    raw = frames.p1_readout_x25("EGM5SM310", STOEN_LINES)
    cut = raw[: raw.index(b"1-0:1.8.0")]

    (readout,) = ModeDReader().read(cut + raw)

    assert readout.as_bytes == raw
    assert readout.is_valid


@pytest.mark.xfail(
    reason="The checksum is read with int(), which also takes a sign or 0x",
    strict=True,
)
@pytest.mark.parametrize("prefix", ["+", "0x"])
def test_checksum_with_a_sign_or_prefix_is_not_valid(prefix: str) -> None:
    raw = frames.p1_readout_x25("EGM5SM310", STOEN_LINES)
    checksum = raw[raw.rindex(b"!") + 1 :].strip().decode()

    assert not DataReadout(_with_end(raw, prefix + checksum)).is_valid


@pytest.mark.parametrize(
    ("line", "name", "expected"),
    [
        ("1-0:1.8.1(001234.567*kWh)", "active_power_import_total_tariff_1", 1234567),
        ("1-0:1.8.2(000000.010*kWh)", "active_power_import_total_tariff_2", 10),
        ("1-0:1.8.3(000001.000*kWh)", "active_power_import_total_tariff_3", 1000),
        ("1-0:1.8.4(005017120*Wh)", "active_power_import_total_tariff_4", 5017120),
        ("1-0:2.8.1(000002.500*kWh)", "active_power_export_total_tariff_1", 2500),
        ("1-0:2.8.2(000000.000*kWh)", "active_power_export_total_tariff_2", 0),
        ("1-0:2.8.3(000003.000*kWh)", "active_power_export_total_tariff_3", 3000),
        ("1-0:2.8.4(000004.000*kWh)", "active_power_export_total_tariff_4", 4000),
        # The meter of a Swiss telegram has group B 1
        ("1-1:1.8.1(000025.600*kWh)", "active_power_import_total_tariff_1", 25600),
    ],
)
def test_energy_of_each_tariff_is_named_in_wh(
    line: str, name: str, expected: int
) -> None:
    decoded = _decoded_line(line)

    assert decoded == {name: expected}
    assert type(decoded[name]) is int


@pytest.mark.parametrize(
    ("line", "expected"),
    [("1-0:14.7.0(50.02*Hz)", 50.02), ("1-0:14.7.0(49*HZ)", 49.0)],
)
def test_frequency_is_a_float_in_hz(line: str, expected: float) -> None:
    decoded = _decoded_line(line)

    assert decoded == {"frequency": expected}
    assert type(decoded["frequency"]) is float


@pytest.mark.parametrize(
    ("line", "name", "expected"),
    [
        ("0-0:96.7.21(00010)", "power_failures", 10),
        ("0-0:96.7.9(00002)", "long_power_failures", 2),
        ("1-0:32.32.0(00003)", "voltage_sags_l1", 3),
        ("1-0:52.32.0(00000)", "voltage_sags_l2", 0),
        ("1-0:72.32.0(00045)", "voltage_sags_l3", 45),
        ("1-0:32.36.0(00001)", "voltage_swells_l1", 1),
        ("1-0:52.36.0(00075)", "voltage_swells_l2", 75),
        ("1-0:72.36.0(00000)", "voltage_swells_l3", 0),
    ],
)
def test_counters_are_whole_numbers(line: str, name: str, expected: int) -> None:
    decoded = _decoded_line(line)

    assert decoded == {name: expected}
    assert type(decoded[name]) is int


@pytest.mark.parametrize("tariff", ["0001", "0002", "T1"])
def test_active_tariff_is_kept_as_sent(tariff: str) -> None:
    assert _decoded_line(f"0-0:96.14.0({tariff})") == {"active_tariff": tariff}


def test_frequency_without_hz_is_kept_as_text() -> None:
    # As a voltage or current without its unit
    assert _decoded_line("1-0:14.7.0(50.0)") == {"frequency": "50.0"}


def test_a_value_in_hz_is_a_float_under_any_code() -> None:
    assert _decoded_line("1-0:99.7.0(50*Hz)") == {"99.7.0": 50.0}


@pytest.mark.xfail(
    reason="a value with a known unit is scaled before its field is looked at; no "
    "meter is known to send the tariff with a unit",
    strict=True,
)
def test_the_active_tariff_with_a_unit_is_kept_as_text() -> None:
    assert _decoded_line("0-0:96.14.0(0002*kWh)") == {"active_tariff": "0002"}


@pytest.mark.parametrize(
    ("line", "name", "expected"),
    [
        # Reactive energy of each tariff: Lithuania
        ("1-0:3.8.1(000032.377*kvarh)", "reactive_power_import_total_tariff_1", 32377),
        ("1-0:3.8.2(000004.143*kvarh)", "reactive_power_import_total_tariff_2", 4143),
        ("1-0:3.8.3(000000.005*kvarh)", "reactive_power_import_total_tariff_3", 5),
        ("1-0:3.8.4(000000.001*kvarh)", "reactive_power_import_total_tariff_4", 1),
        ("1-0:4.8.1(000169.558*kvarh)", "reactive_power_export_total_tariff_1", 169558),
        ("1-0:4.8.2(000090.184*kvarh)", "reactive_power_export_total_tariff_2", 90184),
        ("1-0:4.8.3(000000.002*kvarh)", "reactive_power_export_total_tariff_3", 2),
        ("1-0:4.8.4(000000.003*kvarh)", "reactive_power_export_total_tariff_4", 3),
        # Reactive energy and power of each quadrant, absolute active energy: Hungary
        ("1-0:5.8.0(000000.449*kvarh)", "reactive_power_q1_total", 449),
        ("1-0:6.8.0(000001.844*kvarh)", "reactive_power_q2_total", 1844),
        ("1-0:7.8.0(000026.291*kvarh)", "reactive_power_q3_total", 26291),
        ("1-0:8.8.0(000044.783*kvarh)", "reactive_power_q4_total", 44783),
        ("1-0:5.7.0(00.001*kvar)", "reactive_power_q1", 1),
        ("1-0:6.7.0(00.002*kvar)", "reactive_power_q2", 2),
        ("1-0:7.7.0(00.089*kvar)", "reactive_power_q3", 89),
        ("1-0:8.7.0(00.007*kvar)", "reactive_power_q4", 7),
        ("1-0:15.8.0(000379.272*kWh)", "active_power_absolute_total", 379272),
        # Apparent power: Luxembourg, Lithuania
        ("1-0:9.7.0(00.721*kVA)", "apparent_power_import", 721),
        ("1-0:10.7.0(00.721*kVA)", "apparent_power_export", 721),
        # Current average of the active power imported: Belgium
        ("1-0:1.4.0(02.351*kW)", "active_power_import_current_average", 2351),
    ],
)
def test_reactive_tariff_quadrant_apparent_and_average_values_are_named(
    line: str, name: str, expected: int
) -> None:
    decoded = _decoded_line(line)

    assert decoded == {name: expected}
    assert type(decoded[name]) is int
