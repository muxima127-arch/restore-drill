"""Verification logic. Depends only on a `Querier`, so it runs without Docker."""

from __future__ import annotations

from collections.abc import Callable

from .manifest import Manifest
from .report import FAIL, PASS, SKIPPED, CheckResult
from .sqlutil import quote_ident, quote_literal

Querier = Callable[[str], list[list[str]]]

TABLES_SQL = (
    "SELECT table_name FROM information_schema.tables "
    "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name"
)


def count_sql(table: str) -> str:
    return f"SELECT count(*) FROM {quote_ident('public')}.{quote_ident(table)}"


def control_sql(table: str, conditions: dict[str, str | int]) -> str:
    where = " AND ".join(f"{quote_ident(c)} = {quote_literal(v)}" for c, v in conditions.items())
    return f"SELECT count(*) FROM {quote_ident('public')}.{quote_ident(table)} WHERE {where}"


def _scalar(rows: list[list[str]]) -> int:
    return int(rows[0][0])


def run_checks(query: Querier, manifest: Manifest) -> list[CheckResult]:
    results: list[CheckResult] = []

    present = {r[0] for r in query(TABLES_SQL)}

    for table in manifest.expected_tables:
        ok = table in present
        results.append(
            CheckResult(
                name=f"table exists: {table}",
                kind="table",
                status=PASS if ok else FAIL,
                expected="present",
                actual="present" if ok else "missing",
                message="" if ok else f"table public.{table} not found after restore",
            )
        )

    for rule in manifest.row_counts:
        name = f"row count: {rule.table}"
        if rule.table not in present:
            results.append(
                CheckResult(
                    name,
                    "row_count",
                    FAIL,
                    rule.describe(),
                    "table missing",
                    f"cannot count rows, public.{rule.table} does not exist",
                )
            )
            continue
        count = _scalar(query(count_sql(rule.table)))
        ok = rule.accepts(count)
        results.append(
            CheckResult(
                name,
                "row_count",
                PASS if ok else FAIL,
                rule.describe(),
                str(count),
                "" if ok else f"public.{rule.table} has {count} rows, expected {rule.describe()}",
            )
        )

    for rec in manifest.control_records:
        name = f"control record: {rec.name}"
        if rec.table not in present:
            results.append(
                CheckResult(
                    name,
                    "control_record",
                    FAIL,
                    "1 matching row",
                    "table missing",
                    f"public.{rec.table} does not exist",
                )
            )
            continue
        found = _scalar(query(control_sql(rec.table, {**rec.key, **rec.expect})))
        ok = found == 1
        results.append(
            CheckResult(
                name,
                "control_record",
                PASS if ok else FAIL,
                "1 matching row",
                f"{found} matching rows",
                ""
                if ok
                else f"expected exactly one row in public.{rec.table} matching "
                f"{ {**rec.key, **rec.expect} }, found {found}",
            )
        )
    return results


def skipped_checks(manifest: Manifest, reason: str) -> list[CheckResult]:
    out = [
        CheckResult(f"table exists: {t}", "table", SKIPPED, message=reason)
        for t in manifest.expected_tables
    ]
    out += [
        CheckResult(f"row count: {r.table}", "row_count", SKIPPED, message=reason)
        for r in manifest.row_counts
    ]
    out += [
        CheckResult(f"control record: {c.name}", "control_record", SKIPPED, message=reason)
        for c in manifest.control_records
    ]
    return out
