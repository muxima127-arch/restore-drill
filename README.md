# restore-drill

CLI that restores a PostgreSQL backup into a disposable Docker container and checks that the
result is usable: expected tables exist, row counts are in range, and control records are present.
It writes a JSON report with the duration and every check it ran.

Status: **prototype / MVP**. Real restores against PostgreSQL have **not been run locally** (the
Docker daemon was down on the development machine). They run in CI on a GitHub runner, and that
job has **not run yet**. See "What was and was not verified".

## The problem

A backup file existing is not a recovery. Teams find out the dump is truncated, was taken from
the wrong database, or silently lacks last week's data only on the day they need it. A restore
drill answers one question on a schedule: "if I restore this file now, do I get the data I expect?"

`restore-drill` automates that drill for the test environment:

1. start a throwaway `postgres` container (no network, no published ports);
2. `pg_restore --exit-on-error` the backup into it;
3. run the checks from a manifest (tables, row counts, control records);
4. remove the container, write `report.json`, exit non-zero if anything is wrong.

An existing backup is not a verified recovery. A pass here means the file restored and matched your
manifest, on the image you chose, on that day. It does not prove your production restore procedure,
permissions, extensions, RTO or point-in-time recovery.

## Install

Requires Python 3.10+ and, for real runs, the Docker CLI with a running daemon. No runtime
Python dependencies.

```bash
uv sync                   # uses uv.lock, creates .venv
source .venv/bin/activate # or prefix commands with `uv run`
restore-drill --version
```

Without uv: `python3 -m venv .venv && .venv/bin/pip install -e . pytest ruff mypy`
(versions are then not pinned; `uv.lock` is the reproducible path).

## Usage

```bash
# 1. dump a synthetic demo database (loads the seed in a throwaway container, runs pg_dump -Fc)
restore-drill backup --seed examples/seed_valid.sql --out demo-out/valid.dump

# 2. restore it into another throwaway container and verify against the manifest
restore-drill verify --backup demo-out/valid.dump --manifest examples/manifest.json \
  --report demo-out/valid.report.json
```

Options: `--image` (default `postgres:16-alpine`; use the same major version as the server that
produced the backup), `--engine docker|simulated`.

Exit codes: `0` pass, `1` the backup is bad (restore failed or a check failed), `2` bad input
(manifest or file), `3` the drill could not run (Docker down, remote `DOCKER_HOST`, non-default `DOCKER_CONTEXT`, remote current Docker context, query error).
The report status distinguishes `fail` (the backup's fault) from `error` (the environment's fault).

### Manifest

```json
{
  "database": "drill",
  "expected_tables": ["customers", "orders"],
  "row_counts": { "customers": 5, "orders": { "min": 8 } },
  "control_records": [
    { "name": "order 1003 paid", "table": "orders", "key": { "id": 1003 },
      "expect": { "status": "paid", "total_cents": 4599 } }
  ]
}
```

A control record passes when exactly one row in `public.<table>` matches `key` and `expect`
(string and integer values only). Row counts take an exact integer or `{min, max}`.

## Reproducible example with synthetic data

`examples/` holds two seeds of invented people (`@example.test` addresses): `seed_valid.sql` and
`seed_missing_records.sql`, which has the same row counts but order 1003 replaced by an unrelated
order 1009. `examples/demo.sh` builds both backups, truncates a copy of the valid one to half its
size, and verifies all three.

```bash
ENGINE=docker    bash examples/demo.sh   # real PostgreSQL: needs a Docker daemon (PENDING, see below)
ENGINE=simulated bash examples/demo.sh   # in-memory stand-in, runs anywhere
```

### Output I generated: simulated engine

This is the **simulated engine** (`src/restore_drill/simulated.py`), not PostgreSQL. It validates
the pipeline (command construction, restore-failure handling, checks, report, exit codes). It says
nothing about how real `pg_restore` behaves, and the error text for the truncated file is the
simulator's own. Command: `ENGINE=simulated bash examples/demo.sh` (the `RESULT` durations are
near zero because nothing real runs).
The simulator rejects any backup that is not valid JSON, so the truncated scenario here proves only that a
restore failure is handled, not that real `pg_restore` fails on a half-written dump.

```text
backup written: valid.dump (1100 bytes, sha256 e81cf60645cf)
backup written: missing.dump (1102 bytes, sha256 1ee3526db249)

=== scenario: valid ===
[PASS   ] table exists: customers
[PASS   ] table exists: orders
[PASS   ] row count: customers
[PASS   ] row count: orders
[PASS   ] control record: customer 3 contact
[PASS   ] control record: order 1003 paid
RESULT: PASS in 0.001s, report: demo-out/valid.report.json
exit code: 0

=== scenario: truncated ===
[SKIPPED] table exists: customers - restore failed
[SKIPPED] table exists: orders - restore failed
[SKIPPED] row count: customers - restore failed
[SKIPPED] row count: orders - restore failed
[SKIPPED] control record: customer 3 contact - restore failed
[SKIPPED] control record: order 1003 paid - restore failed
step restore: fail: pg_restore exit 1: pg_restore: error: [simulated] unexpected end of file
RESULT: FAIL in 0.0s, report: demo-out/truncated.report.json
exit code: 1

=== scenario: missing ===
[PASS   ] table exists: customers
[PASS   ] table exists: orders
[PASS   ] row count: customers
[PASS   ] row count: orders
[PASS   ] control record: customer 3 contact
[FAIL   ] control record: order 1003 paid - expected exactly one row in public.orders matching {'id': 1003, 'status': 'paid', 'total_cents': 4599}, found 0
step verify: fail: 6 checks, 1 failed
RESULT: FAIL in 0.001s, report: demo-out/missing.report.json
exit code: 1
```

What the three scenarios show:

- `valid`: restores, all 6 checks pass, exit 0.
- `truncated` (deliberately provoked failure): the restore step fails, the 6 checks are recorded
  as `skipped` (not silently dropped), status `fail`, exit 1.
- `missing`: the restore succeeds and every table and row count passes, yet `control record:
  order 1003 paid` fails, so the run fails with exit 1. Counts alone would not have caught it.

Excerpt of `demo-out/missing.report.json` (simulated): `"status": "fail"`, `"backup": {"path":
"demo-out/missing.dump", "size_bytes": 1102, "sha256": "..."}`, `"steps"` with a duration per step,
and one object per check with `expected`, `actual` and `message`.

### Output I generated: real Docker engine, daemon down

Running the default engine on the development machine, where the Docker daemon is not running
(`$HOME` replaces the real home path in this paste):

```text
[SKIPPED] table exists: customers - drill did not run
[SKIPPED] table exists: orders - drill did not run
[SKIPPED] row count: customers - drill did not run
[SKIPPED] row count: orders - drill did not run
[SKIPPED] control record: customer 3 contact - drill did not run
[SKIPPED] control record: order 1003 paid - drill did not run
step start_instance: error: Docker daemon not reachable: failed to connect to the docker API at unix://$HOME/.docker/run/docker.sock; check if the path is correct and if the daemon is running: dial unix $HOME/.docker/run/docker.sock: connect: no such file or directory
RESULT: ERROR in 0.117s, report: demo-out/real.report.json
exit code: 3
```

The drill reports `error` (exit 3), not `fail`: an unreachable daemon says nothing about the backup.

Remote targets are refused before any command runs (`DOCKER_HOST=tcp://prod-db.example:2376`):

```text
[SKIPPED] table exists: customers - drill did not run
[SKIPPED] table exists: orders - drill did not run
[SKIPPED] row count: customers - drill did not run
[SKIPPED] row count: orders - drill did not run
[SKIPPED] control record: customer 3 contact - drill did not run
[SKIPPED] control record: order 1003 paid - drill did not run
step preflight: error: refusing non-local host: 'prod-db.example'
RESULT: ERROR in 0.0s, report: demo-out/x.json
exit code: 3
```

### Expected result on real PostgreSQL (PENDING, not yet run)

With `ENGINE=docker` the intended outcome is the same exit codes: `valid` 0, `truncated` 1 (restore
step fails because `pg_restore` reports an unexpected end of file; the exact message comes from
PostgreSQL and is not reproduced here), `missing` 1 (only the order 1003 control record fails).
The CI job `integration` runs this, fails if the three exit codes are not 0, 1, 1
(`examples/check_demo_exit_codes.sh`, itself unit-tested against the simulated demo) and uploads
the reports; until it has run, treat this as an expectation, not a result.

## Technical decision: `docker exec` into a no-network container, not Compose plus a host `psql`

Alternative considered: a `docker compose` service with a published port, with the tool connecting
from the host using `psql`/`pg_restore`. Chosen instead: `docker run --network none` and everything
(`pg_isready`, `pg_restore`, `psql`) via `docker exec`, files moved with `docker cp`.

Why: the container is unreachable from any network, so "never connect to anything except the
disposable instance" holds for the container itself (no network, no published port) without checking
a host name; the host needs no PostgreSQL client tools; and there is no port to collide with a
developer's local database.

Which Docker daemon receives the container is guarded separately, in three checks that run before
`docker run`: a `DOCKER_HOST` that is not unix, npipe or loopback is refused; a `DOCKER_CONTEXT`
other than `default` is refused; and the context the Docker config currently selects is read with
`docker context inspect` and refused if its endpoint is not local. These are unit-tested with a
scripted runner. On the one real Docker CLI available here (daemon down), `docker context inspect
--format '{{.Endpoints.docker.Host}}'` printed a `unix://` path and `DOCKER_CONTEXT=remote` was refused
with exit 3; a context with a remote endpoint was never tested against a real CLI (PENDING). Anything that changes the daemon in a way those three
checks cannot see (for example a wrapper script named `docker`) is out of scope.

Trade-off accepted: the client tools are the ones inside the image, so the restore runs with that
image's `pg_restore` version, which must match the server version that made the dump; each query is a
`docker exec` round trip (fine for a handful of checks, wrong for thousands); and it depends on the
Docker CLI being present, so there is no Compose file in this repo. This departs from the original brief (Python, PostgreSQL and Docker Compose); it is a deliberate deviation that the project owner has not yet signed off on. Checks only issue `count(*)`
queries, which keeps the output parsing trivial.

## Tests

```bash
uv run pytest -q                                   # unit tests, no Docker, no network
RESTORE_DRILL_INTEGRATION=1 uv run pytest -q tests/test_integration.py   # real Docker (CI)
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

The command runner is injected (`restore_drill.runner.Runner`), so the verification logic, the
orchestration (including "container removed even when restore fails", readiness retries, Docker-down
as `error`, remote host refusal) and the CLI are unit-tested with scripted fakes and the simulated
engine.

## What was and was not verified

Ran locally (macOS arm64, Apple M2, Python 3.12.13 in the uv venv, uv-locked ruff and mypy):

- `uv run pytest -q`: 67 passed, 3 skipped (the 3 real-Docker integration tests), after a clean reinstall from the lockfile.
- `ruff check`, `ruff format --check`, `mypy --strict` (20 files): clean.
- `examples/check_demo_exit_codes.sh` on the simulated demo: exit codes 0 1 1.
- The simulated demo above, and the Docker-down and remote-host outputs above.

**PENDING, not run on any machine yet** (they run in the CI `integration` job on a GitHub runner):

- Real `pg_dump -Fc` and `pg_restore` against `postgres:16-alpine`.
- Container startup and the readiness probe (`pg_isready -h 127.0.0.1`) against the real image.
- `docker cp`, `docker exec ... psql` output parsing against real psql.
- The three demo scenarios and the three integration tests on real PostgreSQL.
- The GitHub Actions workflow itself (the YAML parses; the pipeline has never executed, and
  action versions were not checked against the marketplace).

Mocked or simulated only: Docker (scripted runner and simulated engine) and PostgreSQL (simulated
engine, which understands only the SQL in `examples/` and the verifier's three query shapes).

## Limitations

- MVP for a test environment only. It never connects to an existing database; the only supported
  target is the container it creates.
- A pass is not a proof of production recoverability (see the problem section).
- Postgres custom-format dumps only (`pg_dump -Fc`); plain SQL and directory dumps are not handled.
- Checks cover tables in schema `public`, row counts and control rows matched by equality on
  string/integer columns. No checksums of table contents, sequences, constraints, indexes, roles or
  extensions.
- `--no-owner` is used on restore, so ownership and grants are not verified.
- The simulated engine is a test double and can diverge from real PostgreSQL.
- Large backups: `docker cp` plus restore time scale with size; default readiness wait is 60 s.
- No scheduling, alerting or retention logic.

## Next steps

Run the CI integration job and fix whatever real PostgreSQL shows; add a content checksum check;
support `.sql` dumps; add a `--keep` flag for debugging a failed restore.

## License

MIT, see `LICENSE`.
