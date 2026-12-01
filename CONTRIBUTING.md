# Contributing

Small project, small rules.

## Setup

```bash
uv sync            # creates .venv from uv.lock
uv run pytest -q   # no Docker needed
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

## Rules

- Unit tests must not need Docker, a database or the network. Inject a `Runner`
  (see `tests/helpers.py`) instead.
- Anything that needs a real Docker daemon goes in `tests/test_integration.py` and is guarded by
  `RESTORE_DRILL_INTEGRATION=1`.
- The tool must only ever act on the disposable container it creates. Do not add options that
  point it at an existing database or a remote Docker host.
- Fixtures and seeds must be synthetic. No real names, emails or secret-shaped strings.
- Keep `uv.lock` in sync (`uv lock`) when you change dependencies.
