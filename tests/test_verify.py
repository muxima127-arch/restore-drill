from restore_drill.manifest import parse_manifest
from restore_drill.report import FAIL, PASS, SKIPPED
from restore_drill.sqlutil import quote_ident, quote_literal
from restore_drill.verify import TABLES_SQL, control_sql, run_checks, skipped_checks


class FakeDb:
    """Answers the verifier's three query shapes from a dict of tables."""

    def __init__(self, counts: dict[str, int], controls: dict[str, int] | None = None) -> None:
        self.counts = counts
        self.controls = controls or {}
        self.queries: list[str] = []

    def __call__(self, sql: str) -> list[list[str]]:
        self.queries.append(sql)
        if sql == TABLES_SQL:
            return [[t] for t in sorted(self.counts)]
        if " WHERE " in sql:
            return [[str(self.controls.get(sql, 0))]]
        table = sql.rsplit('"."', 1)[1].rstrip('"')
        return [[str(self.counts[table])]]


MANIFEST = parse_manifest(
    {
        "expected_tables": ["customers", "orders"],
        "row_counts": {"customers": 5, "orders": {"min": 8}},
        "control_records": [
            {"name": "o", "table": "orders", "key": {"id": 1003}, "expect": {"status": "paid"}}
        ],
    }
)
CONTROL = control_sql("orders", {"id": 1003, "status": "paid"})


def test_all_pass() -> None:
    db = FakeDb({"customers": 5, "orders": 9}, {CONTROL: 1})
    results = run_checks(db, MANIFEST)
    assert [r.status for r in results] == [PASS] * 5


def test_missing_table_fails_dependent_checks_without_querying_it() -> None:
    db = FakeDb({"customers": 5}, {})
    results = {r.name: r for r in run_checks(db, MANIFEST)}
    assert results["table exists: orders"].status == FAIL
    assert results["row count: orders"].actual == "table missing"
    assert results["control record: o"].status == FAIL
    assert not any('"orders"' in q for q in db.queries)


def test_row_count_edges() -> None:
    low = run_checks(FakeDb({"customers": 4, "orders": 8}, {CONTROL: 1}), MANIFEST)
    assert [r.name for r in low if r.status == FAIL] == ["row count: customers"]
    empty = run_checks(FakeDb({"customers": 0, "orders": 0}), MANIFEST)
    assert sum(r.status == FAIL for r in empty) == 3


def test_control_record_duplicate_is_a_failure() -> None:
    results = run_checks(FakeDb({"customers": 5, "orders": 8}, {CONTROL: 2}), MANIFEST)
    ctrl = results[-1]
    assert ctrl.status == FAIL and ctrl.actual == "2 matching rows"


def test_missing_control_record_with_matching_counts() -> None:
    results = run_checks(FakeDb({"customers": 5, "orders": 8}, {CONTROL: 0}), MANIFEST)
    assert [r.status for r in results] == [PASS, PASS, PASS, PASS, FAIL]


def test_sql_is_quoted() -> None:
    sql = control_sql("o'rders", {'na"me': "x' OR '1'='1"})
    assert (
        sql == "SELECT count(*) FROM \"public\".\"o'rders\" WHERE \"na\"\"me\" = 'x'' OR ''1''=''1'"
    )
    assert quote_literal(7) == "7" and quote_ident("a") == '"a"'


def test_skipped_checks_cover_every_planned_check() -> None:
    skipped = skipped_checks(MANIFEST, "restore failed")
    assert len(skipped) == 5 and {c.status for c in skipped} == {SKIPPED}
