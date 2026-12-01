"""Safety guards: the tool only ever talks to a local Docker daemon."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class UnsafeTargetError(RuntimeError):
    """Raised when the configured target is not a local, disposable environment."""


def ensure_local_host(host: str) -> None:
    if host.strip().lower() not in LOCAL_HOSTS:
        raise UnsafeTargetError(f"refusing non-local host: {host!r}")


def ensure_local_endpoint(value: str) -> None:
    """Accept an empty value, unix://, npipe:// or tcp/http(s) to a loopback host."""
    value = value.strip()
    if not value:
        return
    parsed = urlparse(value)
    if parsed.scheme in ("unix", "npipe"):
        return
    if parsed.scheme == "ssh":
        raise UnsafeTargetError("refusing ssh:// Docker endpoint")
    if parsed.scheme in ("tcp", "http", "https"):
        ensure_local_host(parsed.hostname or "")
        return
    raise UnsafeTargetError(f"refusing unrecognised Docker endpoint: {value!r}")


def ensure_local_docker(env: Mapping[str, str]) -> None:
    """Refuse a remote Docker daemon named by the environment.

    DOCKER_HOST must be unset, unix://, npipe:// or loopback. DOCKER_CONTEXT must be unset or
    "default", because a named context can point at a remote daemon. The context that the Docker
    config selects is checked separately, through the runner, in DockerInstance.start().
    """
    ensure_local_endpoint(env.get("DOCKER_HOST", ""))
    context = env.get("DOCKER_CONTEXT", "").strip()
    if context and context != "default":
        raise UnsafeTargetError(f"refusing DOCKER_CONTEXT {context!r}: it may be a remote daemon")
