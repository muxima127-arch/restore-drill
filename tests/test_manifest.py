import pytest

from restore_drill.manifest import ManifestError, parse_manifest


def test_parses_counts_and_controls() -> None:
    m = parse_manifest(
        {
            "expected_tables": ["a"],
            "row_counts": {"a": 3, "b": {"min": 1, "max": 5}},
            "control_records": [{"table": "a", "key": {"id": 1}, "expect": {"s": "x"}}],
        }
    )
    assert m.database == "drill"
    assert m.row_counts[0].describe() == "exactly 3"
    assert m.row_counts[1].accepts(5) and not m.row_counts[1].accepts(6)
    assert m.control_records[0].name.startswith("a ")


@pytest.mark.parametrize(
    "bad",
    [
        [],
        {},
        {"expected_tables": "a"},
        {"row_counts": {"a": -1}},
        {"row_counts": {"a": {"min": 5, "max": 1}}},
        {"row_counts": {"a": {"avg": 1}}},
        {"control_records": [{"table": "a", "key": {}}]},
        {"control_records": [{"table": "a", "key": {"id": 1.5}}]},
        {"control_records": [{"table": "a", "key": {"id": True}}]},
    ],
)
def test_rejects_invalid(bad: object) -> None:
    with pytest.raises(ManifestError):
        parse_manifest(bad)


def test_key_and_expect_may_not_disagree_on_a_column() -> None:
    with pytest.raises(ManifestError, match="id"):
        parse_manifest(
            {"control_records": [{"table": "o", "key": {"id": 1003}, "expect": {"id": 9999}}]}
        )


def test_key_and_expect_may_repeat_the_same_value() -> None:
    m = parse_manifest(
        {"control_records": [{"table": "o", "key": {"id": 1003}, "expect": {"id": 1003}}]}
    )
    assert m.control_records[0].key == {"id": 1003}
