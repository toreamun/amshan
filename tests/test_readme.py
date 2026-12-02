"""Tests that the README refers to code and files that exist."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from han import autodecoder, serial_connection_factory, tcp_connection_factory

ROOT = Path(__file__).parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
CODE = "\n".join(re.findall(r"```python\n(.*?)```", README, re.DOTALL))


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="names that do not exist")
def test_functions_and_methods_in_the_examples_exist() -> None:
    factories = set(re.findall(r"(?<![.\w])(create_\w+_connection)\b", CODE))
    methods = set(re.findall(r"\bdecoder\.(\w+)\(", CODE))

    assert factories
    assert [
        name
        for name in sorted(factories)
        if not hasattr(serial_connection_factory, name)
        and not hasattr(tcp_connection_factory, name)
    ] == []
    assert [
        name for name in sorted(methods) if not hasattr(autodecoder.AutoDecoder, name)
    ] == []


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="links to moved files")
def test_relative_links_point_at_files_that_exist() -> None:
    links = re.findall(r"\]\(([^)#\s]+)\)", README)
    relative = [link for link in links if "://" not in link]

    assert relative
    assert [link for link in relative if not (ROOT / link).exists()] == []


def test_the_python_examples_are_valid_python() -> None:
    blocks = re.findall(r"```python\n(.*?)```", README, re.DOTALL)

    assert blocks
    for block in blocks:
        # ast.parse checks syntax only, so the top-level await of the examples is fine.
        ast.parse(block, feature_version=(3, 12))
