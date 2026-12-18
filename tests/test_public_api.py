"""Tests for the public API: __all__ in each module."""

from __future__ import annotations

import importlib
import pkgutil

import pytest

import han

MODULES = sorted(
    m.name for m in pkgutil.iter_modules(han.__path__) if not m.name.startswith("_")
)


# Names in __all__ that are deprecated, kept there until amshan 3.0 so that a star
# import gives them with the warning
DEPRECATED_IN_ALL = {
    "obis": ["OBIS_CODES", "ObisInfo", "ObisUnit", "RegisterCategory"],
}


def test_every_public_module_is_checked() -> None:
    assert "autodecoder" in MODULES
    assert "meter_connection" in MODULES


@pytest.mark.filterwarnings("error::DeprecationWarning")
@pytest.mark.parametrize("name", MODULES)
def test_all_names_exist_are_sorted_and_not_deprecated(name: str) -> None:
    module = importlib.import_module(f"han.{name}")

    assert module.__all__
    assert list(module.__all__) == sorted(module.__all__)
    deprecated = DEPRECATED_IN_ALL.get(name, [])
    for public in module.__all__:
        if public not in deprecated:
            getattr(module, public)  # raises for a missing or deprecated name


@pytest.mark.parametrize(
    ("module_name", "name"),
    [(module, name) for module, names in DEPRECATED_IN_ALL.items() for name in names],
)
def test_a_deprecated_name_in_all_warns(module_name: str, name: str) -> None:
    module = importlib.import_module(f"han.{module_name}")

    assert name in module.__all__
    with pytest.warns(DeprecationWarning, match=f"han.{module_name}.{name} is"):
        getattr(module, name)
