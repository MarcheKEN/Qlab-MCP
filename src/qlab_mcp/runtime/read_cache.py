"""Short-lived shared cache for read-only QLab calls and saved Group projections."""

from __future__ import annotations

from dataclasses import dataclass
import threading
import time
from typing import Any, Callable, Hashable


SENSITIVE_CACHE_PROFILES = {"technical", "full_sensitive"}


@dataclass
class _CacheEntry:
    expires_at: float
    value: Any


@dataclass
class _InflightEntry:
    event: threading.Event
    value: Any = None
    error: BaseException | None = None

    def cancel(self) -> None:
        self.error = RuntimeError("Read cache cleared while request was in flight")
        self.event.set()


class ReadCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[Hashable, _CacheEntry] = {}
        self._next_expiry = 0.0
        self._inflight: dict[Hashable, _InflightEntry] = {}

    def get_or_set(
        self,
        key: Hashable,
        ttl: float,
        factory: Callable[[], Any],
        *,
        wait_timeout: float | None = None,
        cache_if: Callable[[Any], bool] | None = None,
    ) -> Any:
        if ttl <= 0:
            return factory()

        with self._lock:
            now = time.monotonic()
            if now >= self._next_expiry:
                expired_keys = [cache_key for cache_key, entry in self._entries.items() if entry.expires_at <= now]
                for cache_key in expired_keys:
                    self._entries.pop(cache_key, None)
                self._next_expiry = min((entry.expires_at for entry in self._entries.values()), default=float("inf"))
            entry = self._entries.get(key)
            if entry is not None and entry.expires_at > now:
                return entry.value
            inflight = self._inflight.get(key)
            if inflight is None:
                inflight = _InflightEntry(event=threading.Event())
                self._inflight[key] = inflight
                owner = True
            else:
                owner = False

        if not owner:
            if not inflight.event.wait(wait_timeout):
                raise TimeoutError("Timed out waiting for in-flight read cache request")
            if inflight.error is not None:
                raise inflight.error
            return inflight.value

        try:
            value = factory()
            store = cache_if is None or cache_if(value)
        except BaseException as exc:
            with self._lock:
                if self._inflight.get(key) is inflight:
                    inflight.error = exc
                    self._inflight.pop(key, None)
                    inflight.event.set()
            raise
        with self._lock:
            # Invalidation can replace the owner while its read is in progress.
            if self._inflight.get(key) is inflight:
                if store:
                    expires_at = time.monotonic() + ttl
                    self._entries[key] = _CacheEntry(expires_at=expires_at, value=value)
                    self._next_expiry = min(self._next_expiry, expires_at)
                inflight.value = value
                self._inflight.pop(key, None)
                inflight.event.set()
        return value

    def invalidate_workspace(self, client: Any, workspace_id: str) -> None:
        # Reply ports and passcodes partition reads, but share the same workspace.
        endpoint = client_cache_namespace(client)[:2]
        workspace = workspace_id.casefold()
        with self._lock:
            for mapping in (self._entries, self._inflight):
                for key in list(mapping):
                    if (isinstance(key, tuple) and len(key) >= 2 and isinstance(key[0], tuple)
                            and key[0][:2] == endpoint and isinstance(key[1], str)
                            and key[1].casefold() == workspace):
                        entry = mapping.pop(key)
                        if isinstance(entry, _InflightEntry):
                            entry.cancel()

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._next_expiry = 0.0
            inflight = list(self._inflight.values())
            self._inflight.clear()
            for entry in inflight:
                entry.cancel()


_SHARED_CACHE = ReadCache()


def shared_read_cache() -> ReadCache:
    return _SHARED_CACHE


def invalidate_workspace_reads(reader: Any, workspace_id: str) -> None:
    cache = getattr(reader, "_read_cache", None)
    if cache is not None:
        cache.invalidate_workspace(reader.client, workspace_id)


def cache_profile_is_safe(profile: str | None) -> bool:
    if profile is None:
        return True
    return profile.strip().lower() not in SENSITIVE_CACHE_PROFILES


def client_cache_namespace(client: Any) -> tuple[Any, ...]:
    config = getattr(client, "config", None)
    if config is None:
        return (client,)
    if client.__class__.__module__ != "qlab_mcp.osc.client":
        return (client,)
    passcode = getattr(config, "passcode", None)
    return (
        getattr(config, "host", None),
        getattr(config, "osc_port", None),
        getattr(config, "reply_port", None),
        None if not passcode else hash(passcode),
    )
