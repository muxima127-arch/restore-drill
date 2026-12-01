"""Report data model and JSON serialisation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

PASS = "pass"
FAIL = "fail"
ERROR = "error"
SKIPPED = "skipped"


@dataclass
class StepResult:
    name: str
    status: str
    duration_seconds: float
    detail: str = ""


@dataclass
class CheckResult:
    name: str
    kind: str
    status: str
    expected: str = ""
    actual: str = ""
    message: str = ""


@dataclass
class BackupInfo:
    path: str
    size_bytes: int
    sha256: str


@dataclass
class Report:
    tool_version: str
    status: str = PASS
    started_at: str = ""
    duration_seconds: float = 0.0
    backup: BackupInfo | None = None
    image: str = ""
    steps: list[StepResult] = field(default_factory=list)
    checks: list[CheckResult] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        counts = {PASS: 0, FAIL: 0, SKIPPED: 0}
        for c in self.checks:
            counts[c.status] = counts.get(c.status, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["summary"] = self.summary()
        return data

    def write(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")


def describe_file(path: Path, shown_as: str) -> BackupInfo:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
            size += len(chunk)
    return BackupInfo(shown_as, size, h.hexdigest())
