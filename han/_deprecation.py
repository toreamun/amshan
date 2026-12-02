"""Warnings for names and ways of calling that go in amshan 3.0."""

from __future__ import annotations

import warnings
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


def warn_deprecation(message: str, *, stacklevel: int = 1) -> None:
    """Give a DeprecationWarning with message.

    stacklevel 1 points the warning at the caller of the function that calls this,
    which is where the deprecated thing is used.
    """
    warnings.warn(message, DeprecationWarning, stacklevel=stacklevel + 2)


def warn_deprecated(what: str, instead: str, *, stacklevel: int = 1) -> None:
    """Warn that what goes in amshan 3.0, and what to use instead.

    stacklevel is as for warn_deprecation.
    """
    warn_deprecation(
        f"{what} is deprecated and goes in amshan 3.0; use {instead} instead.",
        stacklevel=stacklevel + 1,
    )


def renamed_names(
    module: str, renamed: Mapping[str, tuple[str, object]]
) -> Callable[[str], object]:
    """Return a module __getattr__ (PEP 562) that gives renamed names, with a warning.

    renamed maps each old name to what to use instead and the object. A module that
    uses this should also bind the old names under TYPE_CHECKING, and set __getattr__
    only otherwise: a type checker takes any name as valid in a module it sees with
    __getattr__, and would no longer report unknown names there.
    """

    def get_renamed(name: str) -> object:
        try:
            instead, value = renamed[name]
        except KeyError:
            msg = f"module {module!r} has no attribute {name!r}"
            raise AttributeError(msg) from None
        warn_deprecated(f"{module}.{name}", instead)
        return value

    return get_renamed
