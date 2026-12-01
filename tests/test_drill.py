from pathlib import Path

from restore_drill.drill import create_backup, run_drill
from restore_drill.instance import EnvironmentFailure
from restore_drill.manifest import load_manifest
from restore_drill.report import ERROR, FAIL, PASS
from restore_drill.runner import CommandResult
from restore_drill.simulated import SimulatedRunner

from .helpers import EXAMPLES, ScriptedRunner, fake_clock

IMAGE = "postgres:16-alpine"
MANIFEST = load_manifest(EXAMPLES / "manifest.json")


def make_backup(tmp_path: Path, seed: str, name: str = "b.dump") -> Path:
    out = tmp_path / name
    create_backup(EXAMPLES / seed, out, SimulatedRunner(), IMAGE, clock=fake_clock(), env={})
    return out


def test_valid_backup_passes_and_container_removed(tmp_path: Path) -> None:
    backup = make_backup(tmp_path, "seed_valid.sql")
    sim = SimulatedRunner()
    report = run_drill(backup, MANIFEST, sim, IMAGE, clock=fake_clock(), env={})
    assert report.status == PASS
    assert report.summary() == {"pass": 6, "fail": 0, "skipped": 0}
    assert report.backup is not None and report.backup.size_bytes == backup.stat().st_size
    assert sim.containers == {}
    assert [s.name for s in report.steps] == [
        "preflight",
        "start_instance",
        "restore",
        "verify",
        "cleanup",
    ]


def test_truncated_backup_fails_at_restore_and_skips_checks(tmp_path: Path) -> None:
    good = make_backup(tmp_path, "seed_valid.sql")
    cut = tmp_path / "cut.dump"
    cut.write_bytes(good.read_bytes()[: good.stat().st_size // 2])
    sim = SimulatedRunner()
    report = run_drill(cut, MANIFEST, sim, IMAGE, clock=fake_clock(), env={})
    assert report.status == FAIL
    assert report.summary() == {"pass": 0, "fail": 0, "skipped": 6}
    assert any(s.name == "restore" and s.status == FAIL for s in report.steps)
    assert sim.containers == {}


def test_restorable_but_missing_records_fails(tmp_path: Path) -> None:
    backup = make_backup(tmp_path, "seed_missing_records.sql")
    report = run_drill(backup, MANIFEST, SimulatedRunner(), IMAGE, clock=fake_clock(), env={})
    assert report.status == FAIL
    failed = [c.name for c in report.checks if c.status == FAIL]
    assert failed == ["control record: order 1003 paid"]


def test_empty_and_missing_backup_fail_without_touching_docker(tmp_path: Path) -> None:
    runner = ScriptedRunner()
    empty = tmp_path / "empty.dump"
    empty.write_bytes(b"")
    for path in (empty, tmp_path / "nope.dump"):
        report = run_drill(path, MANIFEST, runner, IMAGE, clock=fake_clock(), env={})
        assert report.status == FAIL and report.backup is None
    assert runner.calls == []


def test_docker_down_is_error_not_fail(tmp_path: Path) -> None:
    backup = make_backup(tmp_path, "seed_valid.sql")

    def handler(argv: list[str]) -> CommandResult | None:
        if argv[:2] == ["docker", "version"]:
            return CommandResult(1, "", "Cannot connect to the Docker daemon")
        return None

    runner = ScriptedRunner(handler)
    report = run_drill(backup, MANIFEST, runner, IMAGE, clock=fake_clock(), env={})
    assert report.status == ERROR
    assert "Docker daemon" in report.steps[1].detail
    assert all(c.status == "skipped" for c in report.checks)
    assert not any(a[:2] == ["docker", "run"] for a in runner.calls)


def test_remote_docker_host_refused_before_any_command(tmp_path: Path) -> None:
    backup = make_backup(tmp_path, "seed_valid.sql")
    runner = ScriptedRunner()
    report = run_drill(
        backup,
        MANIFEST,
        runner,
        IMAGE,
        clock=fake_clock(),
        env={"DOCKER_HOST": "tcp://prod-db.example:2376"},
    )
    assert report.status == ERROR and "non-local" in report.steps[0].detail
    assert runner.calls == []


def test_container_is_isolated_and_removed_even_when_restore_fails(tmp_path: Path) -> None:
    backup = make_backup(tmp_path, "seed_valid.sql")

    def handler(argv: list[str]) -> CommandResult | None:
        if "pg_restore" in argv:
            return CommandResult(1, "", "pg_restore: error: boom")
        return None

    runner = ScriptedRunner(handler)
    report = run_drill(backup, MANIFEST, runner, IMAGE, clock=fake_clock(), env={})
    assert report.status == FAIL
    run_cmd = next(a for a in runner.calls if a[:2] == ["docker", "run"])
    assert run_cmd[run_cmd.index("--network") + 1] == "none"
    assert "-p" not in run_cmd and "--publish" not in run_cmd
    name = run_cmd[run_cmd.index("--name") + 1]
    assert runner.calls[-1] == ["docker", "rm", "-f", name]
    restore = next(a for a in runner.calls if "pg_restore" in a)
    assert "--exit-on-error" in restore


def test_query_failure_is_error(tmp_path: Path) -> None:
    backup = make_backup(tmp_path, "seed_valid.sql")

    def handler(argv: list[str]) -> CommandResult | None:
        if "psql" in argv:
            return CommandResult(2, "", "psql: connection lost")
        return None

    report = run_drill(backup, MANIFEST, ScriptedRunner(handler), IMAGE, clock=fake_clock(), env={})
    assert report.status == ERROR
    assert report.steps[-1].name == "cleanup"


def test_readiness_retries_then_gives_up(tmp_path: Path) -> None:
    backup = make_backup(tmp_path, "seed_valid.sql")

    def handler(argv: list[str]) -> CommandResult | None:
        return CommandResult(1, "", "no response") if "pg_isready" in argv else None

    runner = ScriptedRunner(handler)
    report = run_drill(backup, MANIFEST, runner, IMAGE, clock=fake_clock(), env={})
    assert report.status == ERROR
    assert sum("pg_isready" in a for a in runner.calls) == 60
    assert runner.calls[-1][:3] == ["docker", "rm", "-f"]


def test_duration_comes_from_injected_clock(tmp_path: Path) -> None:
    backup = make_backup(tmp_path, "seed_valid.sql")
    report = run_drill(backup, MANIFEST, SimulatedRunner(), IMAGE, clock=fake_clock(), env={})
    assert report.duration_seconds > 0 and report.started_at.startswith("2026-01-01")


def test_remote_docker_context_in_config_refused_before_container_is_created(
    tmp_path: Path,
) -> None:
    """A `docker context use` pointing at a remote daemon must not get a container."""
    backup = make_backup(tmp_path, "seed_valid.sql")

    def handler(argv: list[str]) -> CommandResult | None:
        if argv[:3] == ["docker", "context", "inspect"]:
            return CommandResult(0, "tcp://prod-db.example:2376\n")
        return None

    runner = ScriptedRunner(handler)
    report = run_drill(backup, MANIFEST, runner, IMAGE, clock=fake_clock(), env={})
    assert report.status == ERROR
    assert "non-local" in report.steps[1].detail
    assert not any(a[:2] in (["docker", "run"], ["docker", "cp"]) for a in runner.calls)


def test_docker_run_failure_still_attempts_container_removal(tmp_path: Path) -> None:
    """If `docker run` times out after the daemon made the container, it must not leak."""
    backup = make_backup(tmp_path, "seed_valid.sql")

    def handler(argv: list[str]) -> CommandResult | None:
        if argv[:2] == ["docker", "run"]:
            return CommandResult(124, "", "timed out after 300s: docker")
        return None

    runner = ScriptedRunner(handler)
    report = run_drill(backup, MANIFEST, runner, IMAGE, clock=fake_clock(), env={})
    assert report.status == ERROR
    run_call = next(a for a in runner.calls if a[:2] == ["docker", "run"])
    name = run_call[run_call.index("--name") + 1]
    assert ["docker", "rm", "-f", name] in runner.calls
    assert report.steps[-1].name == "cleanup" and report.steps[-1].status == PASS


def test_docker_run_failure_with_no_container_is_not_a_cleanup_error(tmp_path: Path) -> None:
    backup = make_backup(tmp_path, "seed_valid.sql")

    def handler(argv: list[str]) -> CommandResult | None:
        if argv[:2] == ["docker", "run"]:
            return CommandResult(125, "", "pull access denied")
        if argv[:2] == ["docker", "rm"]:
            return CommandResult(
                1, "", f"Error response from daemon: No such container: {argv[-1]}"
            )
        return None

    runner = ScriptedRunner(handler)
    report = run_drill(backup, MANIFEST, runner, IMAGE, clock=fake_clock(), env={})
    assert report.steps[-1].name == "cleanup" and report.steps[-1].status == PASS


def test_create_backup_cleans_up_when_container_never_becomes_ready(tmp_path: Path) -> None:
    def handler(argv: list[str]) -> CommandResult | None:
        if argv[:2] == ["docker", "exec"] and "pg_isready" in argv:
            return CommandResult(2, "", "no response")
        return None

    runner = ScriptedRunner(handler)
    clock = fake_clock()
    try:
        create_backup(
            EXAMPLES / "seed_valid.sql", tmp_path / "o.dump", runner, IMAGE, clock=clock, env={}
        )
    except EnvironmentFailure:
        pass
    else:
        raise AssertionError("expected EnvironmentFailure")
    assert any(a[:3] == ["docker", "rm", "-f"] for a in runner.calls)
