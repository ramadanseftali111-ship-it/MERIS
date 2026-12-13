"""Live security feed for admins: recent security-relevant audit events + 24 h counters."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from lib.audit_sqlite import AuditSQLiteRepository
from lib.auth_store import get_auth_repository
from lib.security import idle_minutes, require_admin
from models.core import AuditEvent, utcnow

router = APIRouter(prefix="/security", tags=["security"])

# events that indicate an attack, a misuse or an account change worth watching
SECURITY_EVENTS = [
    "auth.login_failed", "auth.login_locked", "auth.login_succeeded", "auth.logout", "auth.password_changed",
    "auth.password_change_failed", "authz.denied", "security.csrf_rejected", "security.origin_rejected",
    "security.agent_enrollment_rejected", "security.agent_auth_failed", "user.created", "user.disabled", "user.enabled",
    "agent.revoked", "agent.token_rotated", "agent.enrollment_created",
]
THREAT_EVENTS = {
    "auth.login_failed", "auth.login_locked", "authz.denied", "security.csrf_rejected", "security.origin_rejected",
    "security.agent_enrollment_rejected", "security.agent_auth_failed", "auth.password_change_failed",
}


class SecurityCounts(BaseModel):
    failed_logins: int
    lockouts: int
    denied: int
    csrf_rejected: int
    origin_rejected: int
    agent_rejected: int
    active_sessions: int


class SecurityFeed(BaseModel):
    server_time: str
    counts_24h: SecurityCounts
    events: list[AuditEvent]
    threat_events: list[str]


@router.get("/events", response_model=SecurityFeed)
async def security_events(limit: int = Query(default=40, ge=1, le=200), _: dict = Depends(require_admin)) -> SecurityFeed:
    now = utcnow()
    since = now - timedelta(hours=24)

    async def count(*events: str) -> int:
        return AuditSQLiteRepository(get_auth_repository().runtime).count_events(events, since)

    docs = AuditSQLiteRepository(get_auth_repository().runtime).list_events(limit, events=SECURITY_EVENTS)
    active_sessions = get_auth_repository().count_active_sessions(now, idle_minutes())
    counts = SecurityCounts(
        failed_logins=await count("auth.login_failed"),
        lockouts=await count("auth.login_locked"),
        denied=await count("authz.denied"),
        csrf_rejected=await count("security.csrf_rejected"),
        origin_rejected=await count("security.origin_rejected"),
        agent_rejected=await count("security.agent_enrollment_rejected", "security.agent_auth_failed"),
        active_sessions=active_sessions,
    )
    return SecurityFeed(server_time=now.isoformat(), counts_24h=counts, events=[AuditEvent(**d) for d in docs],
                        threat_events=sorted(THREAT_EVENTS))
