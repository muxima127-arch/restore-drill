import subprocess
import sys
from pathlib import Path

from .helpers import EXAMPLES, ROOT


def _bash(*args: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        ["bash", *args], cwd=ROOT, env=env, capture_output=True, text=True, check=False
    )


def test_simulated_demo_exit_codes_are_checked(tmp_path: Path) -> None:
    import os

    wrapper = tmp_path / "rd"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m restore_drill.cli "$@"\n')
    wrapper.chmod(0o755)
    env = {
        **os.environ,
        "ENGINE": "simulated",
        "OUT": str(tmp_path / "out"),
        "RD": str(wrapper),
        "PYTHONPATH": str(ROOT / "src"),
    }
    demo = _bash(str(EXAMPLES / "demo.sh"), env=env)
    log = tmp_path / "log.txt"
    log.write_text(demo.stdout)
    ok = _bash(str(EXAMPLES / "check_demo_exit_codes.sh"), str(log), env=env)
    assert ok.returncode == 0, ok.stderr


def test_check_rejects_wrong_exit_codes(tmp_path: Path) -> None:
    import os

    log = tmp_path / "log.txt"
    log.write_text("exit code: 0\nexit code: 0\nexit code: 1\n")
    res = _bash(str(EXAMPLES / "check_demo_exit_codes.sh"), str(log), env=dict(os.environ))
    assert res.returncode == 1 and "unexpected" in res.stderr
