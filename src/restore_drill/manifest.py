"""Verification manifest: what a restored database must contain."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class RowCountRule:
    table: str
    min: int | None = None
    max: int | None = None

    def describe(self) -> str:
        if self.min is not None and self.min == self.max:
            return f"exactly {self.min}"
        parts = []
        if self.min is not None:
            parts.append(f">= {self.min}")
        if self.max is not None:
            parts.append(f"<= {self.max}")
        return " and ".join(parts)

    def accepts(self, count: int) -> bool:
        return (self.min is None or count >= self.min) and (self.max is None or count <= self.max)


@dataclass(frozen=True)
class ControlRecord:
    name: str
    table: str
    key: dict[str, str | int]
    expect: dict[str, str | int] = field(default_factory=dict)


@dataclass(frozen=True)
class Manifest:
    database: str
    expected_tables: list[str]
    row_counts: list[RowCountRule]
    control_records: list[ControlRecord]


def _scalar_map(obj: Any, where: str) -> dict[str, str | int]:
    if not isinstance(obj, dict):
        raise ManifestError(f"{where} must be an object")
    out: dict[str, str | int] = {}
    for k, v in obj.items():
        if isinstance(v, bool) or not isinstance(v, (str, int)):
            raise ManifestError(f"{where}.{k} must be a string or integer")
        out[str(k)] = v
    return out


def _int(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ManifestError(f"{where} must be a non-negative integer")
    return value


def parse_manifest(data: Any) -> Manifest:
    if not isinstance(data, dict):
        raise ManifestError("manifest must be a JSON object")
    database = data.get("database", "drill")
    if not isinstance(database, str) or not database:
        raise ManifestError("database must be a non-empty string")
    tables = data.get("expected_tables", [])
    if not isinstance(tables, list) or not all(isinstance(t, str) and t for t in tables):
        raise ManifestError("expected_tables must be a list of table names")

    rules: list[RowCountRule] = []
    raw_counts = data.get("row_counts", {})
    if not isinstance(raw_counts, dict):
        raise ManifestError("row_counts must be an object")
    for table, spec in raw_counts.items():
        if isinstance(spec, int) and not isinstance(spec, bool):
            rules.append(RowCountRule(table, _int(spec, f"row_counts.{table}"), spec))
        elif isinstance(spec, dict) and spec and set(spec) <= {"min", "max"}:
            lo = _int(spec["min"], f"row_counts.{table}.min") if "min" in spec else None
            hi = _int(spec["max"], f"row_counts.{table}.max") if "max" in spec else None
            if lo is not None and hi is not None and lo > hi:
                raise ManifestError(f"row_counts.{table}: min is greater than max")
            rules.append(RowCountRule(table, lo, hi))
        else:
            raise ManifestError(f"row_counts.{table} must be an integer or {{min,max}}")

    controls: list[ControlRecord] = []
    raw_controls = data.get("control_records", [])
    if not isinstance(raw_controls, list):
        raise ManifestError("control_records must be a list")
    for i, item in enumerate(raw_controls):
        if not isinstance(item, dict) or not isinstance(item.get("table"), str):
            raise ManifestError(f"control_records[{i}] needs a table")
        key = _scalar_map(item.get("key"), f"control_records[{i}].key")
        if not key:
            raise ManifestError(f"control_records[{i}].key must not be empty")
        expect = _scalar_map(item.get("expect", {}), f"control_records[{i}].expect")
        clash = sorted(c for c in key if c in expect and expect[c] != key[c])
        if clash:
            raise ManifestError(
                f"control_records[{i}]: expect disagrees with key on column(s) {', '.join(clash)}"
            )
        name = item.get("name") or f"{item['table']} {json.dumps(key, sort_keys=True)}"
        controls.append(ControlRecord(str(name), item["table"], key, expect))

    if not (tables or rules or controls):
        raise ManifestError("manifest defines no checks")
    return Manifest(database, list(tables), rules, controls)


def load_manifest(path: Path) -> Manifest:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ManifestError(f"cannot read manifest: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ManifestError(f"manifest is not valid JSON: {exc}") from exc
    return parse_manifest(data)
