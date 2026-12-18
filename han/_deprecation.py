"""Warnings for names and ways of calling that go in amshan 3.0."""

from __future__ import annotations

import warnings
from asyncio import AbstractEventLoop, get_running_loop
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


def warn_deprecation(message: str, *, stacklevel: int = 1) -> None:
    """Give a DeprecationWarning with message.

    stacklevel 1 points the warning at the caller of the function that calls this,
    which is where the deprecated thing is used.
    """
    warnings.warn(message, DeprecationWarning, stacklevel=stacklevel + 2)


def warn_deprecated(what: str, instead: str | None, *, stacklevel: int = 1) -> None:
    """Warn that what goes in amshan 3.0, and what to use instead, if anything.

    stacklevel is as for warn_deprecation.
    """
    message = f"{what} is deprecated and goes in amshan 3.0"
    message += (
        f"; use {instead} instead." if instead else ", with nothing in its place."
    )
    warn_deprecation(message, stacklevel=stacklevel + 1)


def renamed_names(
    module: str, renamed: Mapping[str, tuple[str | None, object]]
) -> Callable[[str], object]:
    """Return a module __getattr__ (PEP 562) that gives renamed names, with a warning.

    renamed maps each old name to what to use instead, or None for nothing, and the
    object. A module that uses this should also bind the old names under
    TYPE_CHECKING, and set __getattr__ only otherwise: a type checker takes any name
    as valid in a module it sees with __getattr__, and would no longer report unknown
    names there.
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


# Default of arguments that are deprecated, to tell one not given from one given as
# None or False. Typed Any so that the argument keeps its type.
UNSET: Any = object()


def factory_loop(
    function: str, loop: AbstractEventLoop | None, args: tuple[Any, ...]
) -> AbstractEventLoop:
    """Return the loop for a connection factory, and warn of the old ways to call it.

    The factories took loop and readers first, by position, and passed further
    arguments to the transport by position. 3.0 takes only keywords after the queue,
    and uses the running loop. A loop given is still used until then.
    """
    if loop is not UNSET:
        warn_deprecated(
            f"The loop argument of {function}()",
            "no loop argument; the running loop is used",
            stacklevel=2,
        )
    if args:
        warn_deprecated(
            f"Passing transport arguments to {function}() by position",
            "keywords",
            stacklevel=2,
        )
    if loop is UNSET or loop is None:
        return get_running_loop()
    return loop
