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


def ensure_local_docker(env: Mapping[str, str]) -> None:
    """Refuse a remote Docker daemon. DOCKER_HOST must be unset, unix:// or loopback."""
    value = env.get("DOCKER_HOST", "").strip()
    if not value:
        return
    parsed = urlparse(value)
    if parsed.scheme in ("unix", "npipe"):
        return
    if parsed.scheme in ("tcp", "http", "https", "ssh"):
        ensure_local_host(parsed.hostname or "")
        if parsed.scheme == "ssh":
            raise UnsafeTargetError("refusing ssh:// DOCKER_HOST")
        return
    raise UnsafeTargetError(f"refusing unrecognised DOCKER_HOST: {value!r}")
