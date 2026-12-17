"""Supabase-backed persistent memory for VENOM (stdlib only).

Talks to Supabase PostgREST directly with :mod:`urllib`, so it adds no
dependency to the stdlib-only ``venom`` layer. Configuration is read from the
environment:

* ``VENOM_SUPABASE_URL``  — project URL, e.g. ``https://xxxx.supabase.co``
* ``VENOM_SUPABASE_KEY``  — service-role or anon key (never logged)

The schema it expects lives in ``supabase/migrations/``. All methods are
best-effort: on any transport/HTTP error they log at debug level and return a
safe empty value instead of raising, so a memory outage never breaks a chat.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("venom.memory")

_TIMEOUT = 8  # seconds; memory must never hang a request


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class MemoryConfig:
    url: str = ""
    key: str = ""
    schema: str = "public"

    @property
    def configured(self) -> bool:
        return bool(self.url and self.key)

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "MemoryConfig":
        e = env if env is not None else os.environ
        url = (e.get("VENOM_SUPABASE_URL") or e.get("SUPABASE_URL") or "").strip().rstrip("/")
        # Only the service-role key is accepted: the memory tables enable RLS
        # with no anon policies (0001_venom_memory.sql), so an anon key would be
        # rejected on every read/write while memory still reported "enabled".
        # If only an anon key is present, stay disabled (honest no-op) and warn.
        key = (
            e.get("VENOM_SUPABASE_KEY")
            or e.get("SUPABASE_SERVICE_ROLE_KEY")
            or ""
        ).strip()
        if not key and (e.get("SUPABASE_ANON_KEY") or "").strip():
            logger.warning(
                "SUPABASE_ANON_KEY presente mas RLS bloqueia a anon key; "
                "defina VENOM_SUPABASE_KEY (service-role). Memoria desativada."
            )
        return cls(url=url, key=key)


class SupabaseMemory:
    """Minimal PostgREST client for the VENOM memory tables."""

    def __init__(self, config: MemoryConfig | None = None) -> None:
        self.config = config or MemoryConfig.from_env()

    # -- status ------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return self.config.configured

    # -- low-level transport ----------------------------------------------
    def _headers(self, *, prefer: str | None = None) -> dict[str, str]:
        h = {
            "apikey": self.config.key,
            "Authorization": f"Bearer {self.config.key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if prefer:
            h["Prefer"] = prefer
        return h

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: Any | None = None,
        prefer: str | None = None,
    ) -> Any:
        if not self.enabled:
            return None
        url = f"{self.config.url}/rest/v1/{path.lstrip('/')}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(  # noqa: S310 - fixed https Supabase host
            url, data=data, method=method, headers=self._headers(prefer=prefer)
        )
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:  # noqa: S310
                raw = resp.read().decode("utf-8") or "null"
                return json.loads(raw)
        except urllib.error.HTTPError as exc:
            # Never log the response body verbatim (could echo the key).
            logger.debug("Supabase %s %s -> HTTP %s", method, path, exc.code)
            return None
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            logger.debug("Supabase %s %s failed: %s", method, path, type(exc).__name__)
            return None

    def _insert(self, table: str, row: dict[str, Any]) -> dict[str, Any] | None:
        res = self._request(
            "POST", table, body=[row], prefer="return=representation"
        )
        if isinstance(res, list) and res:
            return res[0]
        return None

    def _select(self, table: str, query: str) -> list[dict[str, Any]]:
        res = self._request("GET", f"{table}?{query.lstrip('?')}")
        return res if isinstance(res, list) else []

    # -- sessions ----------------------------------------------------------
    def start_session(
        self, *, title: str = "", operator: str = "", scope: str = ""
    ) -> str | None:
        """Create a session row and return its id, or ``None`` if disabled."""
        row = self._insert(
            "venom_sessions",
            {
                "title": title or "Sessao VENOM",
                "operator": operator,
                "scope": scope,
                "started_at": _now(),
            },
        )
        return str(row["id"]) if row and "id" in row else None

    def recent_sessions(self, limit: int = 10) -> list[dict[str, Any]]:
        return self._select(
            "venom_sessions",
            f"select=*&order=started_at.desc&limit={int(limit)}",
        )

    # -- messages ----------------------------------------------------------
    def log_message(
        self,
        *,
        session_id: str | None,
        role: str,
        agent: str,
        content: str,
    ) -> dict[str, Any] | None:
        return self._insert(
            "venom_messages",
            {
                "session_id": session_id,
                "role": role,
                "agent": agent,
                "content": content,
                "created_at": _now(),
            },
        )

    def session_messages(self, session_id: str, limit: int = 50) -> list[dict[str, Any]]:
        return self._select(
            "venom_messages",
            f"select=*&session_id=eq.{session_id}&order=created_at.asc&limit={int(limit)}",
        )

    # -- findings ----------------------------------------------------------
    def log_finding(
        self,
        *,
        session_id: str | None,
        title: str,
        severity: str,
        verified: bool,
        description: str = "",
        evidence: str = "",
    ) -> dict[str, Any] | None:
        return self._insert(
            "venom_findings",
            {
                "session_id": session_id,
                "title": title,
                "severity": severity,
                "verified": verified,
                "description": description,
                "evidence": evidence,
                "created_at": _now(),
            },
        )

    def session_findings(self, session_id: str) -> list[dict[str, Any]]:
        return self._select(
            "venom_findings",
            f"select=*&session_id=eq.{session_id}&order=created_at.asc",
        )

    # -- command audit -----------------------------------------------------
    def log_command(
        self,
        *,
        session_id: str | None,
        command: str,
        risk: str,
        event: str,
        exit_code: int | None = None,
    ) -> dict[str, Any] | None:
        return self._insert(
            "venom_commands",
            {
                "session_id": session_id,
                "command": command,
                "risk": risk,
                "event": event,
                "exit_code": exit_code,
                "created_at": _now(),
            },
        )


def load_memory(env: dict[str, str] | None = None) -> SupabaseMemory:
    """Build a :class:`SupabaseMemory` from the environment."""
    return SupabaseMemory(MemoryConfig.from_env(env))
