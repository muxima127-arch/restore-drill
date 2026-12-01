"""A disposable PostgreSQL container driven only through `docker` CLI calls.

The container has no network (`--network none`) and no published ports, so nothing can
reach it, and it can reach nothing. All SQL runs through `docker exec ... psql`.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from pathlib import Path
from types import TracebackType

from .guard import UnsafeTargetError, ensure_local_endpoint
from .runner import CommandResult, Runner

LABEL = "restore-drill=1"
FIELD_SEP = "\x1f"


class EnvironmentFailure(RuntimeError):
    """Docker or the container is not usable. This is not the backup's fault."""


class QueryError(RuntimeError):
    pass


class DockerInstance:
    def __init__(
        self,
        runner: Runner,
        image: str,
        database: str,
        sleep: Callable[[float], None] = time.sleep,
        ready_attempts: int = 60,
        ready_interval: float = 1.0,
        name: str | None = None,
    ) -> None:
        self.runner = runner
        self.image = image
        self.database = database
        self.sleep = sleep
        self.ready_attempts = ready_attempts
        self.ready_interval = ready_interval
        self.name = name or f"restore-drill-{secrets.token_hex(4)}"
        self._started = False

    def _ensure_local_context(self) -> None:
        """Refuse a Docker context (from the config file) that points at a remote daemon."""
        res = self.runner.run(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], 30
        )
        if res.ok:
            try:
                ensure_local_endpoint(res.stdout)
            except UnsafeTargetError as exc:
                raise EnvironmentFailure(f"{exc} (current Docker context)") from exc

    def start(self) -> None:
        try:
            self._start()
        except EnvironmentFailure:
            self.stop()  # `with` does not call __exit__ when __enter__ raises
            raise

    def _start(self) -> None:
        self._ensure_local_context()
        daemon = self.runner.run(["docker", "version", "--format", "{{.Server.Version}}"], 30)
        if not daemon.ok:
            raise EnvironmentFailure(
                "Docker daemon not reachable: " + (daemon.stderr.strip() or "no output")
            )
        # Set before `docker run`: a timeout can leave a container the daemon did create.
        self._started = True
        res = self.runner.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                self.name,
                "--label",
                LABEL,
                "--network",
                "none",
                "-e",
                "POSTGRES_HOST_AUTH_METHOD=trust",
                "-e",
                f"POSTGRES_DB={self.database}",
                self.image,
            ],
            300,
        )
        if not res.ok:
            raise EnvironmentFailure("docker run failed: " + res.stderr.strip())
        self._wait_ready()

    def _wait_ready(self) -> None:
        # TCP on loopback: the entrypoint's temporary init server listens on the socket only.
        probe = [
            "docker",
            "exec",
            self.name,
            "pg_isready",
            "-h",
            "127.0.0.1",
            "-U",
            "postgres",
            "-d",
            self.database,
        ]
        for _ in range(self.ready_attempts):
            if self.runner.run(probe, 30).ok:
                return
            self.sleep(self.ready_interval)
        raise EnvironmentFailure(f"PostgreSQL not ready after {self.ready_attempts} attempts")

    def stop(self) -> bool:
        """Remove only the container this object created. Returns True when it is gone."""
        if not self._started:
            return True
        res = self.runner.run(["docker", "rm", "-f", self.name], 60)
        gone = res.ok or "no such container" in res.stderr.lower()
        self._started = not gone
        return gone

    def __enter__(self) -> DockerInstance:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.stop()

    def exec(self, *args: str, timeout: float | None = 600) -> CommandResult:
        return self.runner.run(["docker", "exec", self.name, *args], timeout)

    def copy_in(self, host_path: Path, container_path: str) -> None:
        res = self.runner.run(
            ["docker", "cp", str(host_path), f"{self.name}:{container_path}"], 300
        )
        if not res.ok:
            raise EnvironmentFailure("docker cp (in) failed: " + res.stderr.strip())

    def copy_out(self, container_path: str, host_path: Path) -> None:
        res = self.runner.run(
            ["docker", "cp", f"{self.name}:{container_path}", str(host_path)], 300
        )
        if not res.ok:
            raise EnvironmentFailure("docker cp (out) failed: " + res.stderr.strip())

    def psql(self, *extra: str) -> CommandResult:
        return self.exec(
            "psql", "-U", "postgres", "-d", self.database, "-X", "-v", "ON_ERROR_STOP=1", *extra
        )

    def query(self, sql: str) -> list[list[str]]:
        res = self.psql("-A", "-t", "-F", FIELD_SEP, "-c", sql)
        if not res.ok:
            raise QueryError(res.stderr.strip() or f"psql exited with {res.returncode}")
        return [line.split(FIELD_SEP) for line in res.stdout.splitlines() if line != ""]
