"""Self-Healing Engine.

Deterministic resilience primitives:

  * ComponentHealth with status + last-check time
  * CircuitBreaker with closed / open / half-open states
  * exponential backoff with cap and jitter-off (deterministic)
  * IncidentLog for post-mortems

No external dependencies; a monotonic clock function is injected for
testability.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional


class HealthStatus(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


class BreakerState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class ComponentHealth:
    name: str
    status: HealthStatus = HealthStatus.UNKNOWN
    last_check: float = 0.0
    consecutive_failures: int = 0
    message: str = ""


@dataclass
class Incident:
    ts: float
    component: str
    severity: str  # "low" | "medium" | "high" | "critical"
    summary: str
    recovered: bool = False
    recovery_ts: Optional[float] = None


class CircuitBreaker:
    """Classic three-state breaker.

    ``failure_threshold`` consecutive failures trip the breaker to OPEN.
    After ``cooldown_s`` the breaker enters HALF_OPEN and allows a single
    probe. A successful probe closes it; a failure reopens it.
    """

    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        cooldown_s: float = 30.0,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if cooldown_s <= 0:
            raise ValueError("cooldown_s must be > 0")
        self.name = name
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self._clock = clock or (lambda: 0.0)
        self.state: BreakerState = BreakerState.CLOSED
        self._failures: int = 0
        self._opened_at: float = 0.0

    def allow(self) -> bool:
        now = self._clock()
        if self.state == BreakerState.OPEN:
            if now - self._opened_at >= self.cooldown_s:
                self.state = BreakerState.HALF_OPEN
                return True
            return False
        return True  # CLOSED or HALF_OPEN

    def on_success(self) -> None:
        self._failures = 0
        self.state = BreakerState.CLOSED

    def on_failure(self) -> None:
        self._failures += 1
        if self.state == BreakerState.HALF_OPEN or self._failures >= self.failure_threshold:
            self.state = BreakerState.OPEN
            self._opened_at = self._clock()


def exponential_backoff(attempt: int, base_s: float = 1.0, cap_s: float = 60.0) -> float:
    """Deterministic (jitter-free) exponential backoff.

    attempt starts at 1. Returns min(base * 2**(attempt-1), cap).
    """
    if attempt < 1:
        raise ValueError("attempt must be >= 1")
    delay = base_s * (2 ** (attempt - 1))
    return min(delay, cap_s)


@dataclass
class RecoveryPolicy:
    """Declarative policy for a component."""
    max_retries: int = 3
    backoff_base_s: float = 1.0
    backoff_cap_s: float = 60.0
    on_exhaustion: str = "escalate"  # "escalate" | "degrade" | "quarantine"


class HealingEngine:
    """Tracks components, breakers, incidents, and recovery policies."""

    def __init__(self, clock: Optional[Callable[[], float]] = None) -> None:
        self._clock = clock or (lambda: 0.0)
        self._components: Dict[str, ComponentHealth] = {}
        self._breakers: Dict[str, CircuitBreaker] = {}
        self._policies: Dict[str, RecoveryPolicy] = {}
        self.incidents: List[Incident] = []

    def register(
        self,
        name: str,
        policy: Optional[RecoveryPolicy] = None,
        breaker: Optional[CircuitBreaker] = None,
    ) -> None:
        self._components[name] = ComponentHealth(name=name)
        self._policies[name] = policy or RecoveryPolicy()
        self._breakers[name] = breaker or CircuitBreaker(name, clock=self._clock)

    def health(self, name: str) -> ComponentHealth:
        return self._components[name]

    def breaker(self, name: str) -> CircuitBreaker:
        return self._breakers[name]

    def policy(self, name: str) -> RecoveryPolicy:
        return self._policies[name]

    def record_success(self, name: str) -> None:
        h = self._components[name]
        h.status = HealthStatus.HEALTHY
        h.consecutive_failures = 0
        h.last_check = self._clock()
        h.message = ""
        self._breakers[name].on_success()

    def record_failure(self, name: str, severity: str, summary: str) -> Incident:
        h = self._components[name]
        h.consecutive_failures += 1
        h.last_check = self._clock()
        h.message = summary
        h.status = HealthStatus.DEGRADED if h.consecutive_failures < 3 else HealthStatus.UNHEALTHY
        self._breakers[name].on_failure()
        incident = Incident(
            ts=self._clock(),
            component=name,
            severity=severity,
            summary=summary,
        )
        self.incidents.append(incident)
        return incident

    def recover(self, incident: Incident) -> None:
        incident.recovered = True
        incident.recovery_ts = self._clock()
