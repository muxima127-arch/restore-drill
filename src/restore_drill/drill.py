"""Orchestration: create a backup from a seed, or restore one and verify it."""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .guard import ensure_local_docker
from .instance import DockerInstance, EnvironmentFailure, QueryError
from .manifest import Manifest
from .report import ERROR, FAIL, PASS, SKIPPED, Report, StepResult, describe_file
from .runner import Runner
from .verify import run_checks, skipped_checks

CONTAINER_BACKUP = "/tmp/restore-drill.dump"  # noqa: S108 (path inside the disposable container)
CONTAINER_SEED = "/tmp/restore-drill-seed.sql"  # noqa: S108


@dataclass
class Clock:
    monotonic: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)  # noqa: E731
    sleep: Callable[[float], None] = time.sleep


def _short(text: str, limit: int = 400) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def run_drill(
    backup: Path,
    manifest: Manifest,
    runner: Runner,
    image: str,
    shown_as: str | None = None,
    clock: Clock | None = None,
    env: Mapping[str, str] | None = None,
) -> Report:
    """Restore `backup` into a throwaway container and run the manifest checks.

    status "fail"  : the backup is bad (cannot restore, or contents do not match).
    status "error" : the drill itself could not run (Docker down, unsafe target, unreadable file).
    """
    clock = clock or Clock()
    env = os.environ if env is None else env
    t0 = clock.monotonic()
    report = Report(tool_version=__version__, image=image, started_at=clock.now().isoformat())

    def step(name: str, status: str, started: float, detail: str = "") -> StepResult:
        s = StepResult(name, status, round(clock.monotonic() - started, 3), detail)
        report.steps.append(s)
        return s

    def finish(status: str) -> Report:
        report.status = status
        report.duration_seconds = round(clock.monotonic() - t0, 3)
        return report

    s0 = clock.monotonic()
    try:
        ensure_local_docker(env)
    except RuntimeError as exc:
        step("preflight", ERROR, s0, str(exc))
        report.checks = skipped_checks(manifest, "drill did not run")
        return finish(ERROR)
    if not backup.is_file() or backup.stat().st_size == 0:
        step("preflight", FAIL, s0, "backup file is missing or empty")
        report.checks = skipped_checks(manifest, "no usable backup file")
        return finish(FAIL)
    report.backup = describe_file(backup, shown_as or backup.name)
    step("preflight", PASS, s0, "docker target is local, backup file present")

    instance = DockerInstance(runner, image, manifest.database, sleep=clock.sleep)
    try:
        s1 = clock.monotonic()
        try:
            instance.start()
            instance.copy_in(backup, CONTAINER_BACKUP)
        except EnvironmentFailure as exc:
            step("start_instance", ERROR, s1, str(exc))
            report.checks = skipped_checks(manifest, "drill did not run")
            return finish(ERROR)
        step("start_instance", PASS, s1, f"container {instance.name}, no network")

        s2 = clock.monotonic()
        res = instance.exec(
            "pg_restore",
            "-U",
            "postgres",
            "-d",
            manifest.database,
            "--no-owner",
            "--exit-on-error",
            CONTAINER_BACKUP,
        )
        if not res.ok:
            step("restore", FAIL, s2, f"pg_restore exit {res.returncode}: {_short(res.stderr)}")
            report.checks = skipped_checks(manifest, "restore failed")
            return finish(FAIL)
        step("restore", PASS, s2, "pg_restore completed with --exit-on-error")

        s3 = clock.monotonic()
        try:
            report.checks = run_checks(instance.query, manifest)
        except (QueryError, ValueError) as exc:
            step("verify", ERROR, s3, f"query failed: {_short(str(exc))}")
            report.checks = skipped_checks(manifest, "verification query failed")
            return finish(ERROR)
        failed = [c for c in report.checks if c.status == FAIL]
        step(
            "verify",
            FAIL if failed else PASS,
            s3,
            f"{len(report.checks)} checks, {len(failed)} failed",
        )
        return finish(FAIL if failed else PASS)
    finally:
        s4 = clock.monotonic()
        gone = instance.stop()
        step(
            "cleanup",
            PASS if gone else ERROR,
            s4,
            "container removed" if gone else f"could not remove container {instance.name}",
        )


@dataclass
class BackupResult:
    path: str
    size_bytes: int
    sha256: str
    duration_seconds: float


def create_backup(
    seed: Path,
    out: Path,
    runner: Runner,
    image: str,
    database: str = "drill",
    clock: Clock | None = None,
    env: Mapping[str, str] | None = None,
) -> BackupResult:
    """Load `seed` into a throwaway source container and `pg_dump -Fc` it to `out`."""
    clock = clock or Clock()
    env = os.environ if env is None else env
    t0 = clock.monotonic()
    ensure_local_docker(env)
    if not seed.is_file():
        raise FileNotFoundError(f"seed file not found: {seed}")
    with DockerInstance(runner, image, database, sleep=clock.sleep) as src:
        src.copy_in(seed, CONTAINER_SEED)
        load = src.psql("-q", "-f", CONTAINER_SEED)
        if not load.ok:
            raise EnvironmentFailure("seed failed to load: " + _short(load.stderr))
        dump = src.exec("pg_dump", "-U", "postgres", "-Fc", "-f", CONTAINER_BACKUP, database)
        if not dump.ok:
            raise EnvironmentFailure("pg_dump failed: " + _short(dump.stderr))
        src.copy_out(CONTAINER_BACKUP, out)
    info = describe_file(out, out.name)
    return BackupResult(info.path, info.size_bytes, info.sha256, round(clock.monotonic() - t0, 3))


__all__ = ["BackupResult", "Clock", "create_backup", "run_drill", "SKIPPED"]
