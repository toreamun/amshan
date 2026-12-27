"""Mappings between OBIS codes and keys used in decoded data."""

from __future__ import annotations

__all__ = [
    "FIELD_ACTIVE_POWER_ABSOLUTE_TOTAL",
    "FIELD_ACTIVE_POWER_EXPORT",
    "FIELD_ACTIVE_POWER_EXPORT_L1",
    "FIELD_ACTIVE_POWER_EXPORT_L2",
    "FIELD_ACTIVE_POWER_EXPORT_L3",
    "FIELD_ACTIVE_POWER_EXPORT_TOTAL",
    "FIELD_ACTIVE_POWER_EXPORT_TOTAL_L1",
    "FIELD_ACTIVE_POWER_EXPORT_TOTAL_L2",
    "FIELD_ACTIVE_POWER_EXPORT_TOTAL_L3",
    "FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_1",
    "FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_2",
    "FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_3",
    "FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_4",
    "FIELD_ACTIVE_POWER_IMPORT",
    "FIELD_ACTIVE_POWER_IMPORT_CURRENT_AVERAGE",
    "FIELD_ACTIVE_POWER_IMPORT_L1",
    "FIELD_ACTIVE_POWER_IMPORT_L2",
    "FIELD_ACTIVE_POWER_IMPORT_L3",
    "FIELD_ACTIVE_POWER_IMPORT_TOTAL",
    "FIELD_ACTIVE_POWER_IMPORT_TOTAL_L1",
    "FIELD_ACTIVE_POWER_IMPORT_TOTAL_L2",
    "FIELD_ACTIVE_POWER_IMPORT_TOTAL_L3",
    "FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_1",
    "FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_2",
    "FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_3",
    "FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_4",
    "FIELD_ACTIVE_TARIFF",
    "FIELD_APPARENT_POWER_EXPORT",
    "FIELD_APPARENT_POWER_IMPORT",
    "FIELD_CURRENT_L1",
    "FIELD_CURRENT_L2",
    "FIELD_CURRENT_L3",
    "FIELD_FREQUENCY",
    "FIELD_LONG_POWER_FAILURES",
    "FIELD_METER_DATETIME",
    "FIELD_METER_ID",
    "FIELD_METER_MANUFACTURER",
    "FIELD_METER_MANUFACTURER_ID",
    "FIELD_METER_TYPE",
    "FIELD_METER_TYPE_ID",
    "FIELD_OBIS_LIST_VER_ID",
    "FIELD_POWER_FACTOR",
    "FIELD_POWER_FACTOR_L1",
    "FIELD_POWER_FACTOR_L2",
    "FIELD_POWER_FACTOR_L3",
    "FIELD_POWER_FAILURES",
    "FIELD_REACTIVE_POWER_EXPORT",
    "FIELD_REACTIVE_POWER_EXPORT_L1",
    "FIELD_REACTIVE_POWER_EXPORT_L2",
    "FIELD_REACTIVE_POWER_EXPORT_L3",
    "FIELD_REACTIVE_POWER_EXPORT_TOTAL",
    "FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_1",
    "FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_2",
    "FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_3",
    "FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_4",
    "FIELD_REACTIVE_POWER_IMPORT",
    "FIELD_REACTIVE_POWER_IMPORT_L1",
    "FIELD_REACTIVE_POWER_IMPORT_L2",
    "FIELD_REACTIVE_POWER_IMPORT_L3",
    "FIELD_REACTIVE_POWER_IMPORT_TOTAL",
    "FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_1",
    "FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_2",
    "FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_3",
    "FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_4",
    "FIELD_REACTIVE_POWER_Q1",
    "FIELD_REACTIVE_POWER_Q1_TOTAL",
    "FIELD_REACTIVE_POWER_Q2",
    "FIELD_REACTIVE_POWER_Q2_TOTAL",
    "FIELD_REACTIVE_POWER_Q3",
    "FIELD_REACTIVE_POWER_Q3_TOTAL",
    "FIELD_REACTIVE_POWER_Q4",
    "FIELD_REACTIVE_POWER_Q4_TOTAL",
    "FIELD_VOLTAGE_L1",
    "FIELD_VOLTAGE_L2",
    "FIELD_VOLTAGE_L3",
    "FIELD_VOLTAGE_SAGS_L1",
    "FIELD_VOLTAGE_SAGS_L2",
    "FIELD_VOLTAGE_SAGS_L3",
    "FIELD_VOLTAGE_SWELLS_L1",
    "FIELD_VOLTAGE_SWELLS_L2",
    "FIELD_VOLTAGE_SWELLS_L3",
    "name_obis_map",
    "obis_name_map",
]


FIELD_OBIS_LIST_VER_ID = "list_ver_id"
FIELD_METER_ID = "meter_id"
FIELD_METER_TYPE = "meter_type"
FIELD_METER_TYPE_ID = "meter_type_id"
FIELD_METER_MANUFACTURER = "meter_manufacturer"
FIELD_METER_MANUFACTURER_ID = "meter_manufacturer_id"
FIELD_METER_DATETIME = "meter_datetime"
FIELD_ACTIVE_POWER_IMPORT = "active_power_import"
FIELD_ACTIVE_POWER_IMPORT_L1 = "active_power_import_l1"
FIELD_ACTIVE_POWER_IMPORT_L2 = "active_power_import_l2"
FIELD_ACTIVE_POWER_IMPORT_L3 = "active_power_import_l3"
FIELD_ACTIVE_POWER_EXPORT = "active_power_export"
FIELD_ACTIVE_POWER_EXPORT_L1 = "active_power_export_l1"
FIELD_ACTIVE_POWER_EXPORT_L2 = "active_power_export_l2"
FIELD_ACTIVE_POWER_EXPORT_L3 = "active_power_export_l3"
FIELD_REACTIVE_POWER_IMPORT = "reactive_power_import"
FIELD_REACTIVE_POWER_IMPORT_L1 = "reactive_power_import_l1"
FIELD_REACTIVE_POWER_IMPORT_L2 = "reactive_power_import_l2"
FIELD_REACTIVE_POWER_IMPORT_L3 = "reactive_power_import_l3"
FIELD_REACTIVE_POWER_EXPORT = "reactive_power_export"
FIELD_REACTIVE_POWER_EXPORT_L1 = "reactive_power_export_l1"
FIELD_REACTIVE_POWER_EXPORT_L2 = "reactive_power_export_l2"
FIELD_REACTIVE_POWER_EXPORT_L3 = "reactive_power_export_l3"
FIELD_CURRENT_L1 = "current_l1"
FIELD_CURRENT_L2 = "current_l2"
FIELD_CURRENT_L3 = "current_l3"
FIELD_VOLTAGE_L1 = "voltage_l1"
FIELD_VOLTAGE_L2 = "voltage_l2"
FIELD_VOLTAGE_L3 = "voltage_l3"
FIELD_ACTIVE_POWER_IMPORT_TOTAL = "active_power_import_total"
FIELD_ACTIVE_POWER_EXPORT_TOTAL = "active_power_export_total"
FIELD_REACTIVE_POWER_IMPORT_TOTAL = "reactive_power_import_total"
FIELD_REACTIVE_POWER_EXPORT_TOTAL = "reactive_power_export_total"

# The active energy of each phase, in Wh. As for the totals above, the names say
# "power" for energy. Kamstrup "DLMS push 1" sends them.
FIELD_ACTIVE_POWER_IMPORT_TOTAL_L1 = "active_power_import_total_l1"
FIELD_ACTIVE_POWER_IMPORT_TOTAL_L2 = "active_power_import_total_l2"
FIELD_ACTIVE_POWER_IMPORT_TOTAL_L3 = "active_power_import_total_l3"
FIELD_ACTIVE_POWER_EXPORT_TOTAL_L1 = "active_power_export_total_l1"
FIELD_ACTIVE_POWER_EXPORT_TOTAL_L2 = "active_power_export_total_l2"
FIELD_ACTIVE_POWER_EXPORT_TOTAL_L3 = "active_power_export_total_l3"
FIELD_POWER_FACTOR = "power_factor"
FIELD_POWER_FACTOR_L1 = "power_factor_l1"
FIELD_POWER_FACTOR_L2 = "power_factor_l2"
FIELD_POWER_FACTOR_L3 = "power_factor_l3"

# The fields below are read from P1, in the units given; no DLMS list known sends them.
# The Kaifa and Kamstrup decoders scale only the codes in their tables, so a list of
# theirs that sent one of these would need its scaling added to give these units; the
# Aidon decoder applies the scaler the list sends.

# The active energy of each tariff, in Wh. Meters that send it may send no total: DSMR
# P1 meters in the Netherlands send tariffs 1 and 2 only (DSMR P1 5.0.2, 6.12), and so
# do the Belgian and Swiss telegrams in the tests.
FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_1 = "active_power_import_total_tariff_1"
FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_2 = "active_power_import_total_tariff_2"
FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_3 = "active_power_import_total_tariff_3"
FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_4 = "active_power_import_total_tariff_4"
FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_1 = "active_power_export_total_tariff_1"
FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_2 = "active_power_export_total_tariff_2"
FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_3 = "active_power_export_total_tariff_3"
FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_4 = "active_power_export_total_tariff_4"

# The reactive energy of each tariff, in varh (Lithuania)
FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_1 = "reactive_power_import_total_tariff_1"
FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_2 = "reactive_power_import_total_tariff_2"
FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_3 = "reactive_power_import_total_tariff_3"
FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_4 = "reactive_power_import_total_tariff_4"
FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_1 = "reactive_power_export_total_tariff_1"
FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_2 = "reactive_power_export_total_tariff_2"
FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_3 = "reactive_power_export_total_tariff_3"
FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_4 = "reactive_power_export_total_tariff_4"

# The reactive power, in var, and energy, in varh, of each quadrant (Hungary): Q1 and
# Q4 with active power imported, Q2 and Q3 with active power exported; Q1 and Q2 with
# reactive power imported, Q3 and Q4 with reactive power exported
FIELD_REACTIVE_POWER_Q1 = "reactive_power_q1"
FIELD_REACTIVE_POWER_Q2 = "reactive_power_q2"
FIELD_REACTIVE_POWER_Q3 = "reactive_power_q3"
FIELD_REACTIVE_POWER_Q4 = "reactive_power_q4"
FIELD_REACTIVE_POWER_Q1_TOTAL = "reactive_power_q1_total"
FIELD_REACTIVE_POWER_Q2_TOTAL = "reactive_power_q2_total"
FIELD_REACTIVE_POWER_Q3_TOTAL = "reactive_power_q3_total"
FIELD_REACTIVE_POWER_Q4_TOTAL = "reactive_power_q4_total"

# The absolute active energy, imported plus exported, in Wh (Hungary)
FIELD_ACTIVE_POWER_ABSOLUTE_TOTAL = "active_power_absolute_total"

# The apparent power imported and exported, in VA (Luxembourg, Lithuania)
FIELD_APPARENT_POWER_IMPORT = "apparent_power_import"
FIELD_APPARENT_POWER_EXPORT = "apparent_power_export"

# The current average of the active power imported, in W: in Belgium the average of the
# quarter hour so far (e-MUCS P1). The capacity tariff is based on the averages of whole
# quarter hours.
FIELD_ACTIVE_POWER_IMPORT_CURRENT_AVERAGE = "active_power_import_current_average"

# The frequency, in Hz
FIELD_FREQUENCY = "frequency"

# The tariff in use, as the meter sends it when it has no unit, such as "0001"
FIELD_ACTIVE_TARIFF = "active_tariff"

# Counts: power failures in any phase, long power failures in any phase, and voltage
# sags and swells of each phase
FIELD_POWER_FAILURES = "power_failures"
FIELD_LONG_POWER_FAILURES = "long_power_failures"
FIELD_VOLTAGE_SAGS_L1 = "voltage_sags_l1"
FIELD_VOLTAGE_SAGS_L2 = "voltage_sags_l2"
FIELD_VOLTAGE_SAGS_L3 = "voltage_sags_l3"
FIELD_VOLTAGE_SWELLS_L1 = "voltage_swells_l1"
FIELD_VOLTAGE_SWELLS_L2 = "voltage_swells_l2"
FIELD_VOLTAGE_SWELLS_L3 = "voltage_swells_l3"

name_obis_map: dict[str, list[str]] = {
    FIELD_OBIS_LIST_VER_ID: ["0.2.129"],
    FIELD_METER_ID: ["96.1.0", "0.0.5"],
    FIELD_METER_TYPE: ["96.1.7", "96.1.1"],
    FIELD_METER_DATETIME: ["1.0.0"],
    FIELD_ACTIVE_POWER_IMPORT: ["1.7.0"],
    FIELD_ACTIVE_POWER_IMPORT_L1: ["21.7.0"],
    FIELD_ACTIVE_POWER_IMPORT_L2: ["41.7.0"],
    FIELD_ACTIVE_POWER_IMPORT_L3: ["61.7.0"],
    FIELD_ACTIVE_POWER_EXPORT: ["2.7.0"],
    FIELD_ACTIVE_POWER_EXPORT_L1: ["22.7.0"],
    FIELD_ACTIVE_POWER_EXPORT_L2: ["42.7.0"],
    FIELD_ACTIVE_POWER_EXPORT_L3: ["62.7.0"],
    FIELD_REACTIVE_POWER_IMPORT: ["3.7.0"],
    FIELD_REACTIVE_POWER_IMPORT_L1: ["23.7.0"],
    FIELD_REACTIVE_POWER_IMPORT_L2: ["43.7.0"],
    FIELD_REACTIVE_POWER_IMPORT_L3: ["63.7.0"],
    FIELD_REACTIVE_POWER_EXPORT: ["4.7.0"],
    FIELD_REACTIVE_POWER_EXPORT_L1: ["24.7.0"],
    FIELD_REACTIVE_POWER_EXPORT_L2: ["44.7.0"],
    FIELD_REACTIVE_POWER_EXPORT_L3: ["64.7.0"],
    FIELD_CURRENT_L1: ["31.7.0"],
    FIELD_CURRENT_L2: ["51.7.0"],
    FIELD_CURRENT_L3: ["71.7.0"],
    FIELD_VOLTAGE_L1: ["32.7.0"],
    FIELD_VOLTAGE_L2: ["52.7.0"],
    FIELD_VOLTAGE_L3: ["72.7.0"],
    FIELD_ACTIVE_POWER_IMPORT_TOTAL: ["1.8.0"],
    FIELD_ACTIVE_POWER_EXPORT_TOTAL: ["2.8.0"],
    FIELD_REACTIVE_POWER_IMPORT_TOTAL: ["3.8.0"],
    FIELD_REACTIVE_POWER_EXPORT_TOTAL: ["4.8.0"],
    FIELD_ACTIVE_POWER_IMPORT_TOTAL_L1: ["21.8.0"],
    FIELD_ACTIVE_POWER_IMPORT_TOTAL_L2: ["41.8.0"],
    FIELD_ACTIVE_POWER_IMPORT_TOTAL_L3: ["61.8.0"],
    FIELD_ACTIVE_POWER_EXPORT_TOTAL_L1: ["22.8.0"],
    FIELD_ACTIVE_POWER_EXPORT_TOTAL_L2: ["42.8.0"],
    FIELD_ACTIVE_POWER_EXPORT_TOTAL_L3: ["62.8.0"],
    FIELD_POWER_FACTOR: ["13.7.0"],
    FIELD_POWER_FACTOR_L1: ["33.7.0"],
    FIELD_POWER_FACTOR_L2: ["53.7.0"],
    FIELD_POWER_FACTOR_L3: ["73.7.0"],
    FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_1: ["1.8.1"],
    FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_2: ["1.8.2"],
    FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_3: ["1.8.3"],
    FIELD_ACTIVE_POWER_IMPORT_TOTAL_TARIFF_4: ["1.8.4"],
    FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_1: ["2.8.1"],
    FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_2: ["2.8.2"],
    FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_3: ["2.8.3"],
    FIELD_ACTIVE_POWER_EXPORT_TOTAL_TARIFF_4: ["2.8.4"],
    FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_1: ["3.8.1"],
    FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_2: ["3.8.2"],
    FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_3: ["3.8.3"],
    FIELD_REACTIVE_POWER_IMPORT_TOTAL_TARIFF_4: ["3.8.4"],
    FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_1: ["4.8.1"],
    FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_2: ["4.8.2"],
    FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_3: ["4.8.3"],
    FIELD_REACTIVE_POWER_EXPORT_TOTAL_TARIFF_4: ["4.8.4"],
    FIELD_REACTIVE_POWER_Q1: ["5.7.0"],
    FIELD_REACTIVE_POWER_Q2: ["6.7.0"],
    FIELD_REACTIVE_POWER_Q3: ["7.7.0"],
    FIELD_REACTIVE_POWER_Q4: ["8.7.0"],
    FIELD_REACTIVE_POWER_Q1_TOTAL: ["5.8.0"],
    FIELD_REACTIVE_POWER_Q2_TOTAL: ["6.8.0"],
    FIELD_REACTIVE_POWER_Q3_TOTAL: ["7.8.0"],
    FIELD_REACTIVE_POWER_Q4_TOTAL: ["8.8.0"],
    FIELD_ACTIVE_POWER_ABSOLUTE_TOTAL: ["15.8.0"],
    FIELD_APPARENT_POWER_IMPORT: ["9.7.0"],
    FIELD_APPARENT_POWER_EXPORT: ["10.7.0"],
    FIELD_ACTIVE_POWER_IMPORT_CURRENT_AVERAGE: ["1.4.0"],
    FIELD_FREQUENCY: ["14.7.0"],
    FIELD_ACTIVE_TARIFF: ["96.14.0"],
    FIELD_POWER_FAILURES: ["96.7.21"],
    FIELD_LONG_POWER_FAILURES: ["96.7.9"],
    FIELD_VOLTAGE_SAGS_L1: ["32.32.0"],
    FIELD_VOLTAGE_SAGS_L2: ["52.32.0"],
    FIELD_VOLTAGE_SAGS_L3: ["72.32.0"],
    FIELD_VOLTAGE_SWELLS_L1: ["32.36.0"],
    FIELD_VOLTAGE_SWELLS_L2: ["52.36.0"],
    FIELD_VOLTAGE_SWELLS_L3: ["72.36.0"],
}

obis_name_map: dict[str, str] = {}
for name, obis_values in name_obis_map.items():
    for obis in obis_values:
        obis_name_map[obis] = name
