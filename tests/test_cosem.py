"""COSEM data type tests."""

from __future__ import annotations

import pytest

from han import cosem
from tests import frames


@pytest.mark.parametrize(
    ("encoded", "expected"),
    [
        (frames.double_long_unsigned(4_294_967_295), 4_294_967_295),
        (frames.long_unsigned(65_535), 65_535),
        pytest.param(
            frames.double_long(-(2**31)),
            -(2**31),
            id="double-long",
        ),
        pytest.param(frames.unsigned(255), 255, id="unsigned"),
        pytest.param(frames.long64(-(2**63)), -(2**63), id="long64"),
        pytest.param(
            frames.long64_unsigned(2**64 - 1),
            2**64 - 1,
            id="long64-unsigned",
        ),
    ],
)
def test_field_decodes_each_data_type(encoded: bytes, expected: object) -> None:
    assert cosem.Field.parse(encoded) == expected
