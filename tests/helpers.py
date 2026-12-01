from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from restore_drill.drill import Clock
from restore_drill.runner import CommandResult

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"


class ScriptedRunner:
    """Records every argv and answers via a handler; default answer is success."""

    def __init__(self, handler: Callable[[list[str]], CommandResult | None] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.handler = handler

    def run(self, argv: Sequence[str], timeout: float | None = None) -> CommandResult:
        a = list(argv)
        self.calls.append(a)
        if self.handler:
            res = self.handler(a)
            if res is not None:
                return res
        return CommandResult(0, "")


def fake_clock() -> Clock:
    ticks = iter(float(i) for i in range(10_000))
    from datetime import datetime, timezone

    return Clock(
        monotonic=lambda: next(ticks),
        now=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc),
        sleep=lambda _s: None,
    )
