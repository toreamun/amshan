"""
OBject Identification System (OBIS).

An OBIS code identifies a data item with six value groups A to F (Blue Book Ed. 13,
7.2.1, table 38): A the media (1 is electricity, 0 abstract data; 7.3.1, table 40),
B the channel, C the quantity, D how it is processed, E a further classification, and
F historical values or a further classification.

Codes are written in a standard form with all six groups, ``1.0.1.7.0.255``, or in
the reduced form used in P1 readouts, ``1-0:1.7.0``, where value group F is not used
(DSMR P1 4.2.2, 5.4 and 5.9).

See docs/references.md for the documents referred to.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from re import Pattern
from re import compile as compile_regex
from typing import TYPE_CHECKING

from han._deprecation import renamed_names, warn_deprecated, warn_deprecation

__all__ = [
    "OBIS_CODES",
    "Obis",
    "ObisInfo",
    "ObisTuple",
    "ObisUnit",
    "RegisterCategory",
]


REDUCED_OBIS_PATTERN = r"((?P<AR>\d{0,3}){1}-)?((?P<BR>\d{0,3}){1}:)?((?P<CR>\d{0,3})\.)(?P<DR>\d{0,3})?(\.(?P<ER>\d{0,3}))?(\*(?P<FR>\d{0,3}))?"
STANDARD_OBIS_PATTERN = r"(?P<AS>\d{0,3})\.(?P<BS>\d{0,3})\.(?P<CS>\d{0,3})\.(?P<DS>\d{0,3})\.(?P<ES>\d{0,3})\.(?P<FS>\d{0,3})?"
OBIS_PATTERN_BOTH = (
    f"(?P<STANDARD>{STANDARD_OBIS_PATTERN})|(?P<REDUCED>{REDUCED_OBIS_PATTERN})"
)

# Compiled obis regex
_obis_pattern: Pattern[str] = compile_regex(OBIS_PATTERN_BOTH)

ObisTuple = tuple[int | None, int | None, int, int, int | None, int | None]
"""6 part tuple value of all elements in order A, B, C, D, E, and F."""


def _to_obis_tuple(
    obis_code: str,
) -> ObisTuple:
    """Create a 6 part tuple from obis-code string."""
    match = _obis_pattern.match(obis_code)
    if match:
        if match.group("REDUCED"):
            obis = match.group("AR", "BR", "CR", "DR", "ER", "FR")
            return (
                int(obis[0]) if obis[0] else None,
                int(obis[1]) if obis[1] else None,
                int(obis[2]),
                int(obis[3]),
                int(obis[4]) if obis[4] else None,
                int(obis[5]) if obis[5] else None,
            )

        if match.group("STANDARD"):
            obis = match.group("AS", "BS", "CS", "DS", "ES", "FS")
            return (
                int(obis[0]),
                int(obis[1]),
                int(obis[2]),
                int(obis[3]),
                int(obis[4]),
                int(obis[5]) if obis[5] else None,
            )

    raise ValueError(f"Not a valid obis code: '{obis_code}'")


class Obis:
    """
    Object Identification System (OBIS) code.

    OBIS codes identify data items used in energy metering equipment, in a hierarchical
    structure using six value groups A to F.

    OBIS Reduced ID is supported: <A-><B:>[C.][D]<.E><*F>
    """

    def __init__(
        self,
        obis_tupple: ObisTuple,
    ) -> None:
        """Init Obis."""
        self._groups: ObisTuple = obis_tupple

    @property
    def a(self) -> int | None:
        """
        Get group A.

        The value group A defines the media (energy type) to which the metering is related.
        """
        return self._groups[0]

    @property
    def b(self) -> int | None:
        """
        Get group B.

        The value group B defines the channel number, i.e. the number of the input of a metering
        equipment having several inputs for the measurement of energy of the same or different types
        (for example in data concentrators, registration units). Data from different sources can thus be
        identified. The definitions for this value group are independent from the value group A.
        """
        return self._groups[1]

    @property
    def c(self) -> int:
        """
        Get group C.

        The value group C defines the abstract or physical data items related to the information source
        concerned, for example current, voltage, power, volume, temperature. The definitions depend
        on the value of the value group A .

        Further processing, classification and storage methods are defined by value groups D, E and
        F.

        For abstract data, value groups D to F provide further classification of data identified by value
        groups A to C.
        """
        return self._groups[2]

    @property
    def d(self) -> int:
        """
        Get group D.

        The value group D defines types, or the result of the processing of physical quantities
        identified with the value groups A and C, according to various specific algorithms.
        The algorithms can deliver energy and demand quantities as well as other physical quantities.
        """
        return self._groups[3]

    @property
    def e(self) -> int | None:
        """
        Get group E.

        The value group E defines further processing or classification of quantities identified
        by value groups A to D.
        """
        return self._groups[4]

    @property
    def f(self) -> int | None:
        """
        Get group F.

        The value group F defines the storage of data, identified by value groups A to E,
        according to different billing periods. Where this is not relevant, this value group
        can be used for further classification.
        """
        return self._groups[5]

    def as_tuple(self) -> ObisTuple:
        """Obis as ObisTuple."""
        return self._groups

    def as_tupple(self) -> ObisTuple:
        """Obis as ObisTuple. Deprecated: use as_tuple()."""
        warn_deprecated("Obis.as_tupple()", "Obis.as_tuple()")
        return self.as_tuple()

    def to_reduced_str(self) -> str:
        """Return the OBIS code in reduced form, with every group that is given (also 0)."""
        obis_code = ""
        if self._groups[0] is not None:
            obis_code += f"{self._groups[0]}-"
        if self._groups[1] is not None:
            obis_code += f"{self._groups[1]}:"
        obis_code += f"{self._groups[2]}.{self._groups[3]}"
        if self._groups[4] is not None:
            obis_code += f".{self._groups[4]}"
        if self._groups[5] is not None:
            obis_code += f"*{self._groups[5]}"

        return obis_code

    def __eq__(self, other: object) -> bool:
        """Return True if both represent the same OBIS code.

        Comparing with a str is deprecated: it reads the text as an OBIS code, with a
        DeprecationWarning, and from 3.0 gives False. Other types are not equal.
        """
        if isinstance(other, Obis):
            return self._groups == other._groups
        if not isinstance(other, str):
            return NotImplemented
        warn_deprecation(
            "Comparing an Obis with a str is deprecated and gives False from amshan"
            " 3.0; compare with Obis.from_string(text) instead."
        )
        try:
            other_obis = Obis.from_string(other)
        except ValueError:
            return False
        return self._groups == other_obis._groups

    def __hash__(self) -> int:
        """Return instance hash code."""
        return hash(self._groups)

    def __str__(self) -> str:
        """Return the OBIS code with all six groups, or in reduced form when a group is not given."""
        if None not in self._groups:
            return f"{self._groups[0]}.{self._groups[1]}.{self._groups[2]}.{self._groups[3]}.{self._groups[4]}.{self._groups[5]}"

        return self.to_reduced_str()

    def __repr__(self) -> str:
        """Return the “official” string representation."""
        return str(self)

    @classmethod
    def from_string(cls, obis_code: str) -> Obis:
        """Create from obis-code string."""
        return Obis(_to_obis_tuple(obis_code))

    def filter_group_cde(self) -> Obis:
        """Keep only groups C, D and E."""
        return Obis(
            (None, None, self._groups[2], self._groups[3], self._groups[4], None)
        )

    def to_group_cde_str(self) -> str:
        """To OBIS C.D.E string."""
        return f"{self._groups[2]}.{self._groups[3]}.{self._groups[4]}"

    def to_group_cdr_str(self) -> str:
        """To OBIS C.D.E string. Deprecated: use to_group_cde_str()."""
        warn_deprecated("Obis.to_group_cdr_str()", "Obis.to_group_cde_str()")
        return self.to_group_cde_str()


class RegisterCategory(Enum):
    """Register categories."""

    ACTIVE_ENERGY = auto()
    """Active energy registers"""

    REACTIVE_ENERGY = auto()
    """Reactive energy registers"""

    APPARENT_ENERGY = auto()
    """Apparent energy registers"""

    ACTIVE_ENERGY_PHASES = auto()
    """Registers of active energy per phases"""

    MAX_DEMAND = auto()
    """Maximum demand registers"""

    CUM_MAX_DEMAND = auto()
    """Cumulative maximum demand registers"""

    CURRENT_PERIOD_DEMAND = auto()
    """Demands in a current demand period"""

    PREVIOUS_PERIOD_DEMAND = auto()
    """Demands in the last completed demand period"""

    INSTANTANEOUS_POWER = auto()
    """Instantaneous power registers"""

    EL_NET_QUALITY = auto()
    """Electricity network quality registers"""

    MISC = auto()
    """Miscellaneous registers used in sequences"""


class ObisUnit(Enum):
    """Unit used by OBIS codes."""

    KW = "kW"
    KWH = "kWh"
    KVAR = "kvar"
    KVARH = "kvarh"
    KVA = "kVA"
    AMPERE = "A"
    VOLT = "V"
    HERTZ = "Hz"


@dataclass(frozen=True)
class ObisInfo:
    """OBIS code information."""

    code: Obis
    category: RegisterCategory
    name: str
    unit: ObisUnit | None
    phase: int | None = None


OBIS_CODES = [
    ObisInfo(
        Obis.from_string("1.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Positive active instantaneous power (A+)",
        ObisUnit.KW,
    ),
    ObisInfo(
        Obis.from_string("2.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Negative active instantaneous power (A-)",
        ObisUnit.KW,
    ),
    ObisInfo(
        Obis.from_string("3.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Positive reactive instantaneous power (Q+)",
        ObisUnit.KVAR,
    ),
    ObisInfo(
        Obis.from_string("4.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Negative reactive instantaneous power (Q-)",
        ObisUnit.KVAR,
    ),
    ObisInfo(
        Obis.from_string("21.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Positive active instantaneous power (A+) in phase L1",
        ObisUnit.KW,
        1,
    ),
    ObisInfo(
        Obis.from_string("22.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Negative active instantaneous power (A-) in phase L1",
        ObisUnit.KW,
        1,
    ),
    ObisInfo(
        Obis.from_string("41.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Positive active instantaneous power (A+) in phase L2",
        ObisUnit.KW,
        2,
    ),
    ObisInfo(
        Obis.from_string("42.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Negative active instantaneous power (A-) in phase L2",
        ObisUnit.KW,
        2,
    ),
    ObisInfo(
        Obis.from_string("61.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Positive active instantaneous power (A+) in phase L3",
        ObisUnit.KW,
        3,
    ),
    ObisInfo(
        Obis.from_string("62.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Negative active instantaneous power (A-) in phase L3",
        ObisUnit.KW,
        3,
    ),
    ObisInfo(
        Obis.from_string("23.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Positive reactive instantaneous power (Q+) in phase L1",
        ObisUnit.KVAR,
        1,
    ),
    ObisInfo(
        Obis.from_string("24.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Negative reactive instantaneous power (Q-) in phase L2",
        ObisUnit.KVAR,
        1,
    ),
    ObisInfo(
        Obis.from_string("43.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Positive reactive instantaneous power (Q+) in phase L2",
        ObisUnit.KVAR,
        2,
    ),
    ObisInfo(
        Obis.from_string("44.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Negative reactive instantaneous power (Q-) in phase L2",
        ObisUnit.KVAR,
        2,
    ),
    ObisInfo(
        Obis.from_string("63.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Positive reactive instantaneous power (Q+) in phase L3",
        ObisUnit.KVAR,
        3,
    ),
    ObisInfo(
        Obis.from_string("64.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Negative reactive instantaneous power (Q-) in phase L3",
        ObisUnit.KVAR,
        3,
    ),
    ObisInfo(
        Obis.from_string("31.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Instantaneous current (I) in phase L1",
        ObisUnit.AMPERE,
        1,
    ),
    ObisInfo(
        Obis.from_string("51.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Instantaneous current (I) in phase L2",
        ObisUnit.AMPERE,
        2,
    ),
    ObisInfo(
        Obis.from_string("71.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Instantaneous current (I) in phase L3",
        ObisUnit.AMPERE,
        3,
    ),
    ObisInfo(
        Obis.from_string("32.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Instantaneous voltage (U) in phase L1",
        ObisUnit.VOLT,
        1,
    ),
    ObisInfo(
        Obis.from_string("52.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Instantaneous voltage (U) in phase L2",
        ObisUnit.VOLT,
        2,
    ),
    ObisInfo(
        Obis.from_string("72.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Instantaneous voltage (U) in phase L3",
        ObisUnit.VOLT,
        3,
    ),
    ObisInfo(
        Obis.from_string("33.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Instantaneous power factor in phase L1",
        None,
        1,
    ),
    ObisInfo(
        Obis.from_string("53.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Instantaneous power factor in phase L2",
        None,
        2,
    ),
    ObisInfo(
        Obis.from_string("73.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Instantaneous power factor in phase L3",
        None,
        3,
    ),
    ObisInfo(
        Obis.from_string("13.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Instantaneous power factor",
        None,
    ),
    ObisInfo(
        Obis.from_string("1.8.0"),
        RegisterCategory.ACTIVE_ENERGY,
        "Positive active energy (A+) total",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("2.8.0"),
        RegisterCategory.ACTIVE_ENERGY,
        "Negative active energy (A+) total",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("3.8.0"),
        RegisterCategory.REACTIVE_ENERGY,
        "Positive reactive energy (Q+) total",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("4.8.0"),
        RegisterCategory.REACTIVE_ENERGY,
        "Negative reactive energy (Q-) total",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("22.8.0"),
        RegisterCategory.ACTIVE_ENERGY_PHASES,
        "Negative active energy (A-) in phase L1 total",
        ObisUnit.KWH,
        1,
    ),
    ObisInfo(
        Obis.from_string("42.8.0"),
        RegisterCategory.ACTIVE_ENERGY_PHASES,
        "Negative active energy (A-) in phase L2 total",
        ObisUnit.KWH,
        2,
    ),
    ObisInfo(
        Obis.from_string("62.8.0"),
        RegisterCategory.ACTIVE_ENERGY_PHASES,
        "Negative active energy (A-) in phase L3 total",
        ObisUnit.KWH,
        3,
    ),
    ObisInfo(
        Obis.from_string("21.8.0"),
        RegisterCategory.ACTIVE_ENERGY_PHASES,
        "Positive active energy (A+) in phase L1 total",
        ObisUnit.KWH,
        1,
    ),
    ObisInfo(
        Obis.from_string("41.8.0"),
        RegisterCategory.ACTIVE_ENERGY_PHASES,
        "Positive active energy (A+) in phase L2 total",
        ObisUnit.KWH,
        2,
    ),
    ObisInfo(
        Obis.from_string("61.8.0"),
        RegisterCategory.ACTIVE_ENERGY_PHASES,
        "Positive active energy (A+) in phase L3 total",
        ObisUnit.KWH,
        3,
    ),
    ObisInfo(
        Obis.from_string("1.8.1"),
        RegisterCategory.ACTIVE_ENERGY,
        "Positive active energy (A+) in tariff 1",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("1.8.2"),
        RegisterCategory.ACTIVE_ENERGY,
        "Positive active energy (A+) in tariff 2",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("1.8.3"),
        RegisterCategory.ACTIVE_ENERGY,
        "Positive active energy (A+) in tariff 3",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("1.8.4"),
        RegisterCategory.ACTIVE_ENERGY,
        "Positive active energy (A+) in tariff 4",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("2.8.1"),
        RegisterCategory.ACTIVE_ENERGY,
        "Negative active energy (A-) in tariff 1",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("2.8.2"),
        RegisterCategory.ACTIVE_ENERGY,
        "Negative active energy (A-) in tariff 2",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("2.8.3"),
        RegisterCategory.ACTIVE_ENERGY,
        "Negative active energy (A-) in tariff 3",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("2.8.4"),
        RegisterCategory.ACTIVE_ENERGY,
        "Negative active energy (A-) in tariff 4",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("3.8.1"),
        RegisterCategory.REACTIVE_ENERGY,
        "Positive reactive energy (Q+) in tariff 1",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("3.8.2"),
        RegisterCategory.REACTIVE_ENERGY,
        "Positive reactive energy (Q+) in tariff 2",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("3.8.3"),
        RegisterCategory.REACTIVE_ENERGY,
        "Positive reactive energy (Q+) in tariff 3",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("3.8.4"),
        RegisterCategory.REACTIVE_ENERGY,
        "Positive reactive energy (Q+) in tariff 4",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("4.8.1"),
        RegisterCategory.REACTIVE_ENERGY,
        "Negative reactive energy (Q-) in tariff 1",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("4.8.2"),
        RegisterCategory.REACTIVE_ENERGY,
        "Negative reactive energy (Q-) in tariff 2",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("4.8.3"),
        RegisterCategory.REACTIVE_ENERGY,
        "Negative reactive energy (Q-) in tariff 3",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("4.8.4"),
        RegisterCategory.REACTIVE_ENERGY,
        "Negative reactive energy (Q-) in tariff 4",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("5.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Reactive instantaneous power in quadrant I (QI)",
        ObisUnit.KVAR,
    ),
    ObisInfo(
        Obis.from_string("6.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Reactive instantaneous power in quadrant II (QII)",
        ObisUnit.KVAR,
    ),
    ObisInfo(
        Obis.from_string("7.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Reactive instantaneous power in quadrant III (QIII)",
        ObisUnit.KVAR,
    ),
    ObisInfo(
        Obis.from_string("8.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Reactive instantaneous power in quadrant IV (QIV)",
        ObisUnit.KVAR,
    ),
    ObisInfo(
        Obis.from_string("5.8.0"),
        RegisterCategory.REACTIVE_ENERGY,
        "Reactive energy in quadrant I (QI) total",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("6.8.0"),
        RegisterCategory.REACTIVE_ENERGY,
        "Reactive energy in quadrant II (QII) total",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("7.8.0"),
        RegisterCategory.REACTIVE_ENERGY,
        "Reactive energy in quadrant III (QIII) total",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("8.8.0"),
        RegisterCategory.REACTIVE_ENERGY,
        "Reactive energy in quadrant IV (QIV) total",
        ObisUnit.KVARH,
    ),
    ObisInfo(
        Obis.from_string("15.8.0"),
        RegisterCategory.ACTIVE_ENERGY,
        "Absolute active energy (|A+|+|A-|) total",
        ObisUnit.KWH,
    ),
    ObisInfo(
        Obis.from_string("9.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Positive apparent instantaneous power (S+)",
        ObisUnit.KVA,
    ),
    ObisInfo(
        Obis.from_string("10.7.0"),
        RegisterCategory.INSTANTANEOUS_POWER,
        "Negative apparent instantaneous power (S-)",
        ObisUnit.KVA,
    ),
    ObisInfo(
        Obis.from_string("1.4.0"),
        RegisterCategory.CURRENT_PERIOD_DEMAND,
        "Positive active demand (A+) in the current demand period",
        ObisUnit.KW,
    ),
    ObisInfo(
        Obis.from_string("14.7.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Frequency",
        ObisUnit.HERTZ,
    ),
    ObisInfo(
        Obis.from_string("96.14.0"),
        RegisterCategory.MISC,
        "Tariff indicator electricity",
        None,
    ),
    ObisInfo(
        Obis.from_string("96.7.21"),
        RegisterCategory.EL_NET_QUALITY,
        "Number of power failures in any phase",
        None,
    ),
    ObisInfo(
        Obis.from_string("96.7.9"),
        RegisterCategory.EL_NET_QUALITY,
        "Number of long power failures in any phase",
        None,
    ),
    ObisInfo(
        Obis.from_string("32.32.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Number of voltage sags in phase L1",
        None,
        1,
    ),
    ObisInfo(
        Obis.from_string("52.32.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Number of voltage sags in phase L2",
        None,
        2,
    ),
    ObisInfo(
        Obis.from_string("72.32.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Number of voltage sags in phase L3",
        None,
        3,
    ),
    ObisInfo(
        Obis.from_string("32.36.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Number of voltage swells in phase L1",
        None,
        1,
    ),
    ObisInfo(
        Obis.from_string("52.36.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Number of voltage swells in phase L2",
        None,
        2,
    ),
    ObisInfo(
        Obis.from_string("72.36.0"),
        RegisterCategory.EL_NET_QUALITY,
        "Number of voltage swells in phase L3",
        None,
        3,
    ),
]


# Misspelled names, kept until amshan 3.0.
if TYPE_CHECKING:
    ObisTupple = ObisTuple
    to_obis_tupple = _to_obis_tuple
else:
    __getattr__ = renamed_names(
        __name__,
        {
            "ObisTupple": (f"{__name__}.ObisTuple", ObisTuple),
            "to_obis_tupple": (
                f"{__name__}.Obis.from_string(code).as_tuple()",
                _to_obis_tuple,
            ),
        },
    )
