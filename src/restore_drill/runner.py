"""Injectable command runner. All process execution goes through this interface."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0


class Runner(Protocol):
    def run(self, argv: Sequence[str], timeout: float | None = None) -> CommandResult: ...


class SubprocessRunner:
    """Runs argv lists without a shell. A missing binary yields returncode 127."""

    def run(self, argv: Sequence[str], timeout: float | None = None) -> CommandResult:
        try:
            proc = subprocess.run(  # noqa: S603
                list(argv),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except FileNotFoundError:
            return CommandResult(127, "", f"command not found: {argv[0]}")
        except subprocess.TimeoutExpired:
            return CommandResult(124, "", f"timed out after {timeout}s: {argv[0]}")
        return CommandResult(proc.returncode, proc.stdout, proc.stderr)
