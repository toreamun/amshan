"""Test obis module."""

from __future__ import annotations

import re

import pytest

from han import obis
from han.obis import Obis, _to_obis_tuple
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

        with pytest.warns(DeprecationWarning, match="OBIS_CODES is deprecated"):
            defined = {x.code.to_group_cde_str() for x in obis.OBIS_CODES}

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


@pytest.mark.parametrize(
    "name", ["OBIS_CODES", "ObisInfo", "ObisUnit", "RegisterCategory"]
)
def test_the_table_of_obis_codes_is_deprecated(name: str) -> None:
    """Nothing uses the table, and it goes in 3.0 with its types."""
    message = (
        f"han.obis.{name} is deprecated and goes in amshan 3.0, with nothing in its "
        "place."
    )
    with pytest.warns(DeprecationWarning, match=re.escape(message)):
        value = getattr(obis, name)

    assert value


def test_a_star_import_still_gives_the_table_with_a_warning() -> None:
    """Until 3.0, as before the table was deprecated."""
    namespace: dict[str, object] = {}
    with pytest.warns(DeprecationWarning, match="amshan 3.0") as record:
        exec("from han.obis import *", namespace)  # noqa: S102

    assert sorted(str(warning.message).split()[0] for warning in record) == [
        "han.obis.OBIS_CODES",
        "han.obis.ObisInfo",
        "han.obis.ObisUnit",
        "han.obis.RegisterCategory",
    ]
    assert namespace["OBIS_CODES"]


@pytest.mark.parametrize(
    ("code", "name"),
    [
        # Blue Book Ed. 13, 7.5.1, table 50: C 21 to 40 is L1, and C 2 is A-
        ("24.7.0", "Negative reactive instantaneous power (Q-) in phase L1"),
        ("2.8.0", "Negative active energy (A-) total"),
    ],
)
def test_the_table_names_the_phase_and_the_direction_of_the_code(
    code: str, name: str
) -> None:
    """The table is public until it goes, so its texts are right."""
    with pytest.warns(DeprecationWarning, match="OBIS_CODES is deprecated"):
        table = obis.OBIS_CODES
    assert {x.code.to_group_cde_str(): x.name for x in table}[code] == name
