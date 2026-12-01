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
