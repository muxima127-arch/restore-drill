"""Minimal SQL quoting for identifiers and string literals."""

from __future__ import annotations


def quote_ident(name: str) -> str:
    if not name or "\x00" in name:
        raise ValueError(f"invalid identifier: {name!r}")
    return '"' + name.replace('"', '""') + '"'


def quote_literal(value: str | int) -> str:
    if isinstance(value, bool):
        raise ValueError("boolean values are not supported in control records")
    if isinstance(value, int):
        return str(value)
    if "\x00" in value:
        raise ValueError("NUL in literal")
    return "'" + value.replace("'", "''") + "'"
