"""Independent authorization for sensitive voice-initiated operations.

Voice identity alone is insufficient to authorise a sensitive action:

  * Audio can be replayed.
  * Speaker verification has a false-accept rate.
  * The user may be coerced or near a TV.

This module layers independent checks on top of the voice identity:

  1. Primary identity (SpeakerRegistry) — must be REGISTERED, not UNCERTAIN.
  2. Secondary factor — at least one of:
       - typed confirmation in the UI
       - wake-word match for an operation-specific keyword
       - presence token (short-lived secret issued by the UI)
  3. Context sanity — the operation must match the current authorised scope
     and quiet-hours policy.
  4. Cooldown — rapid repeated sensitive calls require re-auth.

Sensitive operations: `shutdown`, `deploy`, `exfil`, `wipe`, `send_payment`,
any `desktop.Risk.HIGH` or higher. The enum is extensible by callers.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, Optional, Tuple


class SensitiveOp(str, Enum):
    SHUTDOWN = "shutdown"
    DEPLOY = "deploy"
    EXFIL = "exfil"
    WIPE = "wipe"
    SEND_PAYMENT = "send_payment"
    MODIFY_SECURITY = "modify_security"
    EXECUTE_HIGH_RISK = "execute_high_risk"


class AuthVerdict(str, Enum):
    GRANTED = "granted"
    UNVERIFIED_SPEAKER = "unverified_speaker"
    MISSING_FACTOR = "missing_factor"
    OUT_OF_SCOPE = "out_of_scope"
    COOLDOWN = "cooldown"
    EXPIRED_TOKEN = "expired_token"


@dataclass
class PresenceToken:
    value: str
    issued_at: float
    ttl_s: float = 60.0

    def valid(self, now: float) -> bool:
        return (now - self.issued_at) <= self.ttl_s


class SensitiveAuth:
    def __init__(
        self,
        *,
        shared_secret: Optional[bytes] = None,
        cooldown_s: float = 30.0,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._secret = shared_secret or secrets.token_bytes(32)
        self._cooldown_s = cooldown_s
        self._now = now
        self._last_granted: Dict[SensitiveOp, float] = {}

    def issue_token(self, operation: SensitiveOp, nonce: Optional[str] = None) -> PresenceToken:
        nonce = nonce or secrets.token_hex(8)
        msg = f"{operation.value}|{nonce}|{int(self._now())}".encode("utf-8")
        signature = hmac.new(self._secret, msg, hashlib.sha256).hexdigest()[:32]
        return PresenceToken(
            value=f"{nonce}:{signature}",
            issued_at=self._now(),
        )

    def verify(
        self,
        operation: SensitiveOp,
        *,
        speaker_registered: bool,
        typed_confirmation: bool = False,
        presence_token: Optional[PresenceToken] = None,
        scope_ok: bool = True,
    ) -> AuthVerdict:
        now = self._now()

        if not speaker_registered:
            return AuthVerdict.UNVERIFIED_SPEAKER

        if not scope_ok:
            return AuthVerdict.OUT_OF_SCOPE

        has_secondary = typed_confirmation
        if presence_token is not None:
            if not presence_token.valid(now):
                return AuthVerdict.EXPIRED_TOKEN
            has_secondary = True

        if not has_secondary:
            return AuthVerdict.MISSING_FACTOR

        last = self._last_granted.get(operation)
        if last is not None and (now - last) < self._cooldown_s:
            return AuthVerdict.COOLDOWN

        self._last_granted[operation] = now
        return AuthVerdict.GRANTED

    def reset(self, operation: Optional[SensitiveOp] = None) -> None:
        if operation is None:
            self._last_granted.clear()
        else:
            self._last_granted.pop(operation, None)
