"""A SIMULATED engine that stands in for Docker + PostgreSQL.

It is NOT PostgreSQL. It understands only the restricted SQL in `examples/seed_*.sql` and the
handful of statements the verifier issues. Its purpose is to exercise the whole pipeline
(commands, restore failure handling, checks, report) without a Docker daemon. A passing run
here says nothing about real `pg_restore` behaviour.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .runner import CommandResult

Value = int | str
_INSERT = re.compile(r"^INSERT INTO (\w+) \((.*?)\) VALUES \((.*)\);$")
_CREATE = re.compile(r"^CREATE TABLE (\w+) \((.*)\);$")
_COUNT = re.compile(r'^SELECT count\(\*\) FROM "public"\."([^"]+)"(?: WHERE (.*))?$')
_COND = re.compile(r'^"([^"]+)" = (\d+|\'(?:[^\']|\'\')*\')$')


def _literal(tok: str) -> Value:
    tok = tok.strip()
    if tok.startswith("'"):
        return tok[1:-1].replace("''", "'")
    return int(tok)


def _split_top(text: str) -> list[str]:
    parts, buf, quoted = [], "", False
    for ch in text:
        if ch == "'":
            quoted = not quoted
        if ch == "," and not quoted:
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    parts.append(buf)
    return parts


def parse_seed(sql: str) -> dict[str, dict[str, Any]]:
    tables: dict[str, dict[str, Any]] = {}
    for line in sql.splitlines():
        line = line.strip()
        if m := _CREATE.match(line):
            cols = [c.strip().split()[0] for c in _split_top(m.group(2))]
            tables[m.group(1)] = {"columns": cols, "rows": []}
        elif m := _INSERT.match(line):
            cols = [c.strip() for c in m.group(2).split(",")]
            vals = [_literal(v) for v in _split_top(m.group(3))]
            tables[m.group(1)]["rows"].append(dict(zip(cols, vals, strict=True)))
    return tables


class SimulatedRunner:
    def __init__(self) -> None:
        self.containers: dict[str, dict[str, bytes]] = {}
        self.tables: dict[str, dict[str, dict[str, Any]]] = {}
        self.calls: list[list[str]] = []

    def run(self, argv: Sequence[str], timeout: float | None = None) -> CommandResult:
        a = list(argv)
        self.calls.append(a)
        if a[:2] == ["docker", "version"]:
            return CommandResult(0, "simulated\n")
        if a[:3] == ["docker", "context", "inspect"]:
            return CommandResult(0, "unix:///simulated.sock\n")
        if a[:2] == ["docker", "run"]:
            name = a[a.index("--name") + 1]
            self.containers[name] = {}
            self.tables[name] = {}
            return CommandResult(0, name + "\n")
        if a[:2] == ["docker", "rm"]:
            self.containers.pop(a[-1], None)
            self.tables.pop(a[-1], None)
            return CommandResult(0, a[-1] + "\n")
        if a[:2] == ["docker", "cp"]:
            return self._cp(a[2], a[3])
        if a[:2] == ["docker", "exec"]:
            return self._exec(a[2], a[3:])
        return CommandResult(127, "", f"simulated runner: unsupported command {a[:2]}")

    def _cp(self, src: str, dst: str) -> CommandResult:
        for name, files in self.containers.items():
            if dst.startswith(name + ":"):
                files[dst.split(":", 1)[1]] = Path(src).read_bytes()
                return CommandResult(0)
            if src.startswith(name + ":"):
                path = src.split(":", 1)[1]
                if path not in files:
                    return CommandResult(1, "", f"no such file in container: {path}")
                Path(dst).write_bytes(files[path])
                return CommandResult(0)
        return CommandResult(1, "", "simulated docker cp: unknown container")

    def _exec(self, name: str, cmd: list[str]) -> CommandResult:
        if name not in self.containers:
            return CommandResult(1, "", f"No such container: {name}")
        files, tables = self.containers[name], self.tables[name]
        tool = cmd[0]
        if tool == "pg_isready":
            return CommandResult(0, "accepting connections\n")
        if tool == "psql":
            if "-f" in cmd:
                tables.update(parse_seed(files[cmd[cmd.index("-f") + 1]].decode()))
                return CommandResult(0)
            return self._query(tables, cmd[cmd.index("-c") + 1])
        if tool == "pg_dump":
            dump = {"format": "restore-drill-sim-v1", "tables": tables, "end": True}
            files[cmd[cmd.index("-f") + 1]] = json.dumps(dump).encode()
            return CommandResult(0)
        if tool == "pg_restore":
            raw = files[cmd[-1]]
            try:
                dump = json.loads(raw)
                if dump.get("format") != "restore-drill-sim-v1" or dump.get("end") is not True:
                    raise ValueError("bad trailer")
            except ValueError:
                return CommandResult(1, "", "pg_restore: error: [simulated] unexpected end of file")
            tables.update(dump["tables"])
            return CommandResult(0)
        return CommandResult(127, "", f"simulated runner: unsupported tool {tool}")

    def _query(self, tables: dict[str, dict[str, Any]], sql: str) -> CommandResult:
        if sql.startswith("SELECT table_name FROM information_schema.tables"):
            return CommandResult(0, "".join(f"{t}\n" for t in sorted(tables)))
        m = _COUNT.match(sql)
        if not m:
            return CommandResult(1, "", f"simulated runner: unsupported SQL: {sql}")
        table, where = m.group(1), m.group(2)
        if table not in tables:
            return CommandResult(1, "", f'ERROR:  relation "public.{table}" does not exist')
        conds: list[tuple[str, Value]] = []
        if where:
            for part in where.split(" AND "):
                cm = _COND.match(part)
                if not cm:
                    return CommandResult(1, "", f"simulated runner: unsupported WHERE: {part}")
                conds.append((cm.group(1), _literal(cm.group(2))))
        n = sum(1 for row in tables[table]["rows"] if all(row.get(c) == v for c, v in conds))
        return CommandResult(0, f"{n}\n")
