"""Tests for the public API: __all__ in each module."""

from __future__ import annotations

import importlib
import pkgutil
import subprocess
import sys
from pathlib import Path

import pytest

import han
from han import obis_map

MODULES = sorted(
    m.name for m in pkgutil.iter_modules(han.__path__) if not m.name.startswith("_")
)


def test_every_public_module_is_checked() -> None:
    assert "autodecoder" in MODULES
    assert "meter_connection" in MODULES


@pytest.mark.filterwarnings("error::DeprecationWarning")
@pytest.mark.parametrize("name", MODULES)
def test_all_names_exist_are_sorted_and_not_deprecated(name: str) -> None:
    module = importlib.import_module(f"han.{name}")

    assert module.__all__
    assert list(module.__all__) == sorted(module.__all__)
    for public in module.__all__:
        getattr(module, public)  # raises for a missing or deprecated name


def test_every_field_name_is_public() -> None:
    fields = {name for name in vars(obis_map) if name.startswith("FIELD_")}
    assert fields <= set(obis_map.__all__)


def test_han_is_imported_without_cryptography() -> None:
    """Only decrypting needs cryptography: han.common imports han.protection."""
    blocker = (
        "import sys\n"
        "class Block:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.partition('.')[0] == 'cryptography':\n"
        "            raise ModuleNotFoundError(name)\n"
        "sys.meta_path.insert(0, Block())\n"
        "import han.autodecoder, han.common, han.dlde, han.hdlc, han.meter_connection\n"
        "from han.common import DlmsMessage\n"
        "apdu = bytes.fromhex('db085359535449544c45052000000001')\n"
        "assert DlmsMessage(apdu).describe_protection().manufacturer_id == 'SYS'\n"
    )
    subprocess.run(  # noqa: S603 - the code run is the fixed text above
        [sys.executable, "-c", blocker],
        check=True,
        cwd=Path(__file__).parent.parent,
    )
