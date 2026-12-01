import pytest

from restore_drill.guard import UnsafeTargetError, ensure_local_docker, ensure_local_host


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", " LOCALHOST "])
def test_local_hosts_pass(host: str) -> None:
    ensure_local_host(host)


@pytest.mark.parametrize("host", ["db.prod.example", "10.0.0.5", "0.0.0.0", ""])
def test_non_local_hosts_refused(host: str) -> None:
    with pytest.raises(UnsafeTargetError):
        ensure_local_host(host)


@pytest.mark.parametrize(
    "env",
    [{}, {"DOCKER_HOST": "unix:///var/run/docker.sock"}, {"DOCKER_HOST": "tcp://127.0.0.1:2375"}],
)
def test_local_docker_ok(env: dict[str, str]) -> None:
    ensure_local_docker(env)


@pytest.mark.parametrize(
    "value", ["tcp://build.example:2376", "ssh://root@server", "ssh://localhost", "weird"]
)
def test_remote_docker_refused(value: str) -> None:
    with pytest.raises(UnsafeTargetError):
        ensure_local_docker({"DOCKER_HOST": value})


@pytest.mark.parametrize("value", ["remote", "prod-host", "  x  "])
def test_non_default_docker_context_refused(value: str) -> None:
    with pytest.raises(UnsafeTargetError, match="DOCKER_CONTEXT"):
        ensure_local_docker({"DOCKER_CONTEXT": value})


@pytest.mark.parametrize("env", [{"DOCKER_CONTEXT": ""}, {"DOCKER_CONTEXT": "default"}])
def test_default_or_empty_docker_context_ok(env: dict[str, str]) -> None:
    ensure_local_docker(env)


@pytest.mark.parametrize(
    ("endpoint", "ok"),
    [
        ("unix:///var/run/docker.sock", True),
        ("npipe:////./pipe/docker_engine", True),
        ("tcp://127.0.0.1:2375", True),
        ("", True),
        ("tcp://build.example:2376", False),
        ("ssh://root@server", False),
    ],
)
def test_context_endpoint_check(endpoint: str, ok: bool) -> None:
    from restore_drill.guard import ensure_local_endpoint

    if ok:
        ensure_local_endpoint(endpoint)
    else:
        with pytest.raises(UnsafeTargetError):
            ensure_local_endpoint(endpoint)
