import json
from pathlib import Path

import pytest

from restore_drill.cli import main

from .helpers import EXAMPLES


def run_cli(*args: str) -> int:
    return main(list(args))


def test_end_to_end_three_scenarios(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    valid, missing = tmp_path / "v.dump", tmp_path / "m.dump"
    assert (
        run_cli(
            "backup",
            "--engine",
            "simulated",
            "--seed",
            str(EXAMPLES / "seed_valid.sql"),
            "--out",
            str(valid),
        )
        == 0
    )
    assert (
        run_cli(
            "backup",
            "--engine",
            "simulated",
            "--seed",
            str(EXAMPLES / "seed_missing_records.sql"),
            "--out",
            str(missing),
        )
        == 0
    )
    cut = tmp_path / "t.dump"
    cut.write_bytes(valid.read_bytes()[:100])
    manifest = str(EXAMPLES / "manifest.json")
    codes = {}
    for name, path in (("valid", valid), ("cut", cut), ("missing", missing)):
        report = tmp_path / f"{name}.json"
        codes[name] = run_cli(
            "verify",
            "--engine",
            "simulated",
            "--backup",
            str(path),
            "--manifest",
            manifest,
            "--report",
            str(report),
        )
        data = json.loads(report.read_text())
        assert data["status"] == ("pass" if name == "valid" else "fail")
        assert "duration_seconds" in data and data["checks"]
    assert codes == {"valid": 0, "cut": 1, "missing": 1}
    assert "RESULT: PASS" in capsys.readouterr().out


def test_bad_manifest_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "m.json"
    bad.write_text("{not json")
    code = run_cli(
        "verify",
        "--engine",
        "simulated",
        "--backup",
        str(bad),
        "--manifest",
        str(bad),
        "--report",
        str(tmp_path / "r.json"),
    )
    assert code == 2 and "manifest error" in capsys.readouterr().err


def test_missing_seed_exit_2(tmp_path: Path) -> None:
    assert (
        run_cli(
            "backup",
            "--engine",
            "simulated",
            "--seed",
            str(tmp_path / "x.sql"),
            "--out",
            str(tmp_path / "o.dump"),
        )
        == 2
    )


def test_remote_docker_host_exit_3(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCKER_HOST", "tcp://prod.example:2376")
    dump = tmp_path / "b.dump"
    dump.write_bytes(b"x")
    code = run_cli(
        "verify",
        "--engine",
        "simulated",
        "--backup",
        str(dump),
        "--manifest",
        str(EXAMPLES / "manifest.json"),
        "--report",
        str(tmp_path / "r.json"),
    )
    assert code == 3
    assert json.loads((tmp_path / "r.json").read_text())["status"] == "error"


def test_unwritable_report_path_is_rejected_before_the_drill_runs(tmp_path: Path) -> None:
    from .helpers import ScriptedRunner

    backup = tmp_path / "b.dump"
    backup.write_bytes(b"x")
    runner = ScriptedRunner()
    code = main(
        [
            "verify",
            "--backup",
            str(backup),
            "--manifest",
            str(EXAMPLES / "manifest.json"),
            "--report",
            str(tmp_path / "no-such-dir" / "r.json"),
        ],
        runner=runner,
    )
    assert code == 2
    assert runner.calls == []


def test_report_write_oserror_is_reported_not_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    backup = tmp_path / "b.dump"
    backup.write_bytes(b"x")
    report_dir = tmp_path / "is-a-dir"
    report_dir.mkdir()
    code = run_cli(
        "verify",
        "--engine",
        "simulated",
        "--backup",
        str(backup),
        "--manifest",
        str(EXAMPLES / "manifest.json"),
        "--report",
        str(report_dir),
    )
    assert code == 2
    assert "cannot write report" in capsys.readouterr().err
