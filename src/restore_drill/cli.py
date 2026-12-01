"""Command line interface."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .drill import Clock, create_backup, run_drill
from .guard import UnsafeTargetError
from .instance import EnvironmentFailure
from .manifest import ManifestError, load_manifest
from .report import ERROR, FAIL, PASS
from .runner import Runner, SubprocessRunner
from .simulated import SimulatedRunner

DEFAULT_IMAGE = "postgres:16-alpine"
EXIT = {PASS: 0, FAIL: 1, ERROR: 3}


def _runner(engine: str) -> Runner:
    return SimulatedRunner() if engine == "simulated" else SubprocessRunner()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="restore-drill", description=__doc__)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument(
            "--image", default=DEFAULT_IMAGE, help="PostgreSQL image (default: %(default)s)"
        )
        sp.add_argument(
            "--engine",
            choices=["docker", "simulated"],
            default="docker",
            help="'simulated' is an in-memory stand-in, not PostgreSQL",
        )

    b = sub.add_parser(
        "backup", help="load a seed SQL file into a throwaway container and pg_dump it"
    )
    common(b)
    b.add_argument("--seed", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--database", default="drill")

    v = sub.add_parser("verify", help="restore a backup into a throwaway container and check it")
    common(v)
    v.add_argument("--backup", type=Path, required=True)
    v.add_argument("--manifest", type=Path, required=True)
    v.add_argument("--report", type=Path, required=True, help="where to write the JSON report")
    return p


def main(argv: Sequence[str] | None = None, runner: Runner | None = None) -> int:
    args = build_parser().parse_args(argv)
    runner = runner or _runner(args.engine)
    try:
        if args.command == "backup":
            res = create_backup(args.seed, args.out, runner, args.image, args.database)
            print(f"backup written: {res.path} ({res.size_bytes} bytes, sha256 {res.sha256[:12]})")
            return 0
        manifest = load_manifest(args.manifest)
        if not args.report.parent.is_dir():
            print(f"error: report directory does not exist: {args.report.parent}", file=sys.stderr)
            return 2
        report = run_drill(
            args.backup, manifest, runner, args.image, shown_as=str(args.backup), clock=Clock()
        )
        try:
            report.write(args.report)
        except OSError as exc:
            print(f"error: cannot write report: {exc}", file=sys.stderr)
            return 2
        for c in report.checks:
            detail = f" - {c.message}" if c.message else ""
            print(f"[{c.status.upper():7}] {c.name}{detail}")
        failing = [s for s in report.steps if s.status in (FAIL, ERROR)]
        for s in failing:
            print(f"step {s.name}: {s.status}: {s.detail}")
        print(
            f"RESULT: {report.status.upper()} in {report.duration_seconds}s, report: {args.report}"
        )
        return EXIT[report.status]
    except ManifestError as exc:
        print(f"manifest error: {exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (UnsafeTargetError, EnvironmentFailure) as exc:
        print(f"environment error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
