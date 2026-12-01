"""Real Docker + PostgreSQL tests. Skipped unless RESTORE_DRILL_INTEGRATION=1.

Run in CI (GitHub runner has a Docker daemon). Not run locally while the daemon is down.
"""

import os
from pathlib import Path

import pytest

from restore_drill.drill import create_backup, run_drill
from restore_drill.manifest import load_manifest
from restore_drill.report import FAIL, PASS
from restore_drill.runner import SubprocessRunner

from .helpers import EXAMPLES

pytestmark = pytest.mark.skipif(
    os.environ.get("RESTORE_DRILL_INTEGRATION") != "1",
    reason="set RESTORE_DRILL_INTEGRATION=1 with a running Docker daemon",
)
IMAGE = os.environ.get("RESTORE_DRILL_IMAGE", "postgres:16-alpine")


def backup(tmp_path: Path, seed: str, name: str) -> Path:
    out = tmp_path / name
    create_backup(EXAMPLES / seed, out, SubprocessRunner(), IMAGE)
    return out


def test_valid_backup_passes(tmp_path: Path) -> None:
    report = run_drill(
        backup(tmp_path, "seed_valid.sql", "v.dump"),
        load_manifest(EXAMPLES / "manifest.json"),
        SubprocessRunner(),
        IMAGE,
    )
    assert report.status == PASS, report.to_dict()


def test_truncated_backup_fails(tmp_path: Path) -> None:
    good = backup(tmp_path, "seed_valid.sql", "v.dump")
    cut = tmp_path / "cut.dump"
    cut.write_bytes(good.read_bytes()[: good.stat().st_size // 2])
    report = run_drill(cut, load_manifest(EXAMPLES / "manifest.json"), SubprocessRunner(), IMAGE)
    assert report.status == FAIL, report.to_dict()
    assert any(s.name == "restore" and s.status == FAIL for s in report.steps)


def test_missing_records_fails(tmp_path: Path) -> None:
    report = run_drill(
        backup(tmp_path, "seed_missing_records.sql", "m.dump"),
        load_manifest(EXAMPLES / "manifest.json"),
        SubprocessRunner(),
        IMAGE,
    )
    assert report.status == FAIL, report.to_dict()
    assert [c.name for c in report.checks if c.status == FAIL] == [
        "control record: order 1003 paid"
    ]
