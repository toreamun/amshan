"""Test obis module."""

from __future__ import annotations

from collections import Counter

import pytest

from han import obis, obis_map
from han.obis import (
    OBIS_CODES,
    Obis,
    ObisInfo,
    ObisUnit,
    RegisterCategory,
    _to_obis_tuple,
)
from han.obis_map import (
    FIELD_METER_DATETIME,
    FIELD_METER_ID,
    FIELD_METER_TYPE,
    FIELD_OBIS_LIST_VER_ID,
    name_obis_map,
)


class TestObis:
    """Test obis class."""

    def test_obis(self) -> None:
        """Test from_string, str and eq."""
        obis_code_a = "1.2.3"
        obis_code_b = "4.5.6"
        obis_a = Obis.from_string(obis_code_a)
        obis_b = Obis.from_string(obis_code_b)

        assert obis_a == Obis.from_string(obis_code_a)
        assert str(obis_a) == obis_code_a
        assert obis_a != obis_b

    def test_all_from_obis_map_in_obis_codes(self) -> None:
        """Assert that all required obis codes from obis_map in OBIS_CODES."""
        remove = [
            FIELD_OBIS_LIST_VER_ID,
            FIELD_METER_ID,
            FIELD_METER_TYPE,
            FIELD_METER_DATETIME,
        ]
        expected = [val for key, val in name_obis_map.items() if key not in remove]
        expected_obis_codes = []
        for obis_values in expected:
            expected_obis_codes.extend(obis_values)

        defined = {x.code.to_group_cde_str() for x in OBIS_CODES}

        for code in expected_obis_codes:
            assert code in defined


class TestToTupple:
    """Test obis-to-tuple parsing."""

    def test_reduced(self) -> None:
        """Assert that reduced codes parse correctly."""
        assert _to_obis_tuple("3.4") == (None, None, 3, 4, None, None)
        assert _to_obis_tuple("3.4.5") == (None, None, 3, 4, 5, None)
        assert _to_obis_tuple("2:3.4.5") == (None, 2, 3, 4, 5, None)
        assert _to_obis_tuple("1-3.4.5") == (1, None, 3, 4, 5, None)
        assert _to_obis_tuple("3.4*6") == (None, None, 3, 4, None, 6)
        assert _to_obis_tuple("1-2:3.4*6") == (1, 2, 3, 4, None, 6)
        assert _to_obis_tuple("1-2:3.4.5*6") == (1, 2, 3, 4, 5, 6)

    def test_standard(self) -> None:
        """Assert that standard codes parse correctly."""
        assert _to_obis_tuple("1.2.3.4.5.6") == (1, 2, 3, 4, 5, 6)


@pytest.mark.parametrize(
    ("groups", "expected"),
    [
        ((None, 0, 1, 8, 1, None), "0:1.8.1"),
        ((1, 1, 1, 8, 1, None), "1-1:1.8.1"),
        ((None, None, 1, 8, 0, None), "1.8.0"),
        ((0, 0, 1, 8, 0, 0), "0-0:1.8.0*0"),
    ],
)
def test_obis_reduced_string(groups: tuple[int | None, ...], expected: str) -> None:
    assert Obis(groups).to_reduced_str() == expected  # type: ignore[arg-type]


def test_obis_str_with_zero_group() -> None:
    assert str(Obis.from_string("1.0.1.8.0.255")) == "1.0.1.8.0.255"


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("1.0.1.8.0.0", "1.0.1.8.0.0"),
        ("0-0:1.0.0", "0-0:1.0.0"),
        ("1.8.0", "1.8.0"),
    ],
)
def test_obis_str_writes_every_given_group(code: str, expected: str) -> None:
    assert str(Obis.from_string(code)) == expected


CODE = Obis.from_string("1-0:31.7.0")


@pytest.mark.parametrize(
    ("old", "new"),
    [("ObisTupple", "ObisTuple"), ("to_obis_tupple", "_to_obis_tuple")],
)
def test_misspelled_module_names_are_deprecated(old: str, new: str) -> None:
    with pytest.warns(
        DeprecationWarning, match=rf"han\.obis\.{old} .*amshan 3\.0"
    ) as record:
        value = getattr(
            obis, old
        )  # getattr is C: a warning one frame too far lands in pytest

    assert value is getattr(obis, new)
    assert [w.filename for w in record] == [__file__]  # points at the caller


@pytest.mark.parametrize(
    ("old", "new"),
    [("as_tupple", "as_tuple"), ("to_group_cdr_str", "to_group_cde_str")],
)
def test_misspelled_methods_are_deprecated(old: str, new: str) -> None:
    old_method = getattr(CODE, old)

    with pytest.warns(DeprecationWarning, match=rf"Obis\.{old}\(\).*{new}") as record:
        value = old_method()

    assert value == getattr(CODE, new)()
    assert [w.filename for w in record] == [__file__]  # points at the caller


def test_importing_a_misspelled_name_is_deprecated() -> None:
    with pytest.warns(DeprecationWarning, match=r"han\.obis\.ObisTupple"):
        from han.obis import ObisTupple  # noqa: PLC0415

    assert ObisTupple == obis.ObisTuple


def test_an_unknown_name_in_obis_is_still_an_error() -> None:
    with pytest.raises(AttributeError, match="no attribute 'Typo'"):
        obis.Typo  # type: ignore[attr-defined] # noqa: B018


@pytest.mark.filterwarnings("error::DeprecationWarning")
def test_the_new_names_give_no_warning() -> None:
    assert obis.ObisTuple is not None
    assert CODE.as_tuple() == (1, 0, 31, 7, 0, None)
    assert CODE.to_group_cde_str() == "31.7.0"


def test_each_code_has_one_name_and_one_entry() -> None:
    names = Counter(code for codes in name_obis_map.values() for code in codes)
    entries = Counter(info.code.to_group_cde_str() for info in OBIS_CODES)

    assert [code for code, count in names.items() if count > 1] == []
    assert [code for code, count in entries.items() if count > 1] == []


def _info(code: str) -> ObisInfo:
    """Return the one entry of OBIS_CODES with the groups C.D.E code."""
    (info,) = [x for x in OBIS_CODES if x.code.to_group_cde_str() == code]
    return info


# The codes read from P1, with the category, unit and phase of each
ACTIVE, REACTIVE = RegisterCategory.ACTIVE_ENERGY, RegisterCategory.REACTIVE_ENERGY
POWER, QUALITY = RegisterCategory.INSTANTANEOUS_POWER, RegisterCategory.EL_NET_QUALITY
P1_CODES = [
    *((f"{c}.8.{n}", ACTIVE, ObisUnit.KWH, None) for c in (1, 2) for n in range(1, 5)),
    *(
        (f"{c}.8.{n}", REACTIVE, ObisUnit.KVARH, None)
        for c in (3, 4)
        for n in range(1, 5)
    ),
    *((f"{c}.7.0", POWER, ObisUnit.KVAR, None) for c in range(5, 9)),
    *((f"{c}.8.0", REACTIVE, ObisUnit.KVARH, None) for c in range(5, 9)),
    ("15.8.0", ACTIVE, ObisUnit.KWH, None),
    ("9.7.0", POWER, ObisUnit.KVA, None),
    ("10.7.0", POWER, ObisUnit.KVA, None),
    ("1.4.0", RegisterCategory.CURRENT_PERIOD_DEMAND, ObisUnit.KW, None),
    ("14.7.0", QUALITY, ObisUnit.HERTZ, None),
    ("96.14.0", RegisterCategory.MISC, None, None),
    ("96.7.21", QUALITY, None, None),
    ("96.7.9", QUALITY, None, None),
    *(
        (f"{c}.{d}.0", QUALITY, None, phase)
        for d in (32, 36)
        for phase, c in ((1, 32), (2, 52), (3, 72))
    ),
]


@pytest.mark.parametrize(("code", "category", "unit", "phase"), P1_CODES)
def test_category_unit_and_phase_of_p1_codes(
    code: str, category: RegisterCategory, unit: ObisUnit | None, phase: int | None
) -> None:
    info = _info(code)

    assert (info.category, info.unit, info.phase) == (category, unit, phase)


def test_the_new_units_are_written_as_in_p1() -> None:
    assert (ObisUnit.HERTZ.value, ObisUnit.KVA.value) == ("Hz", "kVA")


def test_each_field_has_its_own_name() -> None:
    names = Counter(
        value for key, value in vars(obis_map).items() if key.startswith("FIELD_")
    )

    assert [name for name, count in names.items() if count > 1] == []
