"""AI agent profiles (definitions only — no execution engine yet) + live stats for registered Windows agents."""

from fastapi import APIRouter, Depends, HTTPException

from lib.audit import record
from lib.auth_store import get_auth_repository
from lib.core_sqlite import AIAgentsSQLiteRepository
from lib.data_sqlite import AIProvidersSQLiteRepository
from lib.security import require_admin
from models.core import utcnow
from models.settings import AiAgent, AiAgentCreate, AiAgentUpdate, MachineAgentStats
from routers.agents import to_view

router = APIRouter(prefix="/ai-agents", tags=["ai-agents"])


async def _check_provider(provider_id: str | None) -> None:
    if provider_id:
        provider = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_id(provider_id)
        if not provider:
            raise HTTPException(status_code=400, detail="Seçilen yapay zekâ sağlayıcısı bulunamadı")


@router.get("", response_model=list[AiAgent])
async def list_agents() -> list[AiAgent]:
    docs = AIAgentsSQLiteRepository(get_auth_repository().runtime).list()
    return [AiAgent(**d) for d in docs]


@router.get("/machines", response_model=list[MachineAgentStats])
async def machine_stats() -> list[MachineAgentStats]:
    from lib.core_sqlite import ActionsSQLiteRepository
    counts = ActionsSQLiteRepository(get_auth_repository().runtime).stats_by_agent()
    out = []
    from lib.agents_sqlite import AgentsSQLiteRepository
    for doc in AgentsSQLiteRepository(get_auth_repository().runtime).list_agents(200):
        v = to_view(doc)
        c = counts.get(v.id, {})
        out.append(MachineAgentStats(
            agent_id=v.id, name=v.name, hostname=v.hostname, status=v.status, revoked=v.revoked,
            last_heartbeat_at=v.last_heartbeat_at, heartbeat_count=v.heartbeat_count,
            actions_total=sum(n for k, n in c.items() if k != "last"), pending=c.get("pending_approval", 0),
            approved=c.get("approved", 0), rejected=c.get("rejected", 0), expired=c.get("expired", 0),
            last_action_at=c.get("last")))
    return out


@router.post("", response_model=AiAgent, status_code=201)
async def create_agent(body: AiAgentCreate, user: dict = Depends(require_admin)) -> AiAgent:
    await _check_provider(body.provider_id)
    agent = AiAgent(**body.model_dump())
    AIAgentsSQLiteRepository(get_auth_repository().runtime).create(agent.model_dump(mode="json"))
    await record(actor=user["username"], event="ai_agent.created", entity_type="ai_agent", entity_id=agent.id,
                 summary=f"Ajan profili oluşturuldu: {agent.name}")
    return agent


@router.patch("/{agent_id}", response_model=AiAgent)
async def update_agent(agent_id: str, body: AiAgentUpdate, user: dict = Depends(require_admin)) -> AiAgent:
    existing = AIAgentsSQLiteRepository(get_auth_repository().runtime).get(agent_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Ajan bulunamadı")
    changes = body.model_dump(exclude_unset=True)
    if "provider_id" in changes:
        await _check_provider(changes["provider_id"])
    AIAgentsSQLiteRepository(get_auth_repository().runtime).update(agent_id, {**changes, "updated_at": utcnow().isoformat(timespec="seconds")})
    await record(actor=user["username"], event="ai_agent.updated", entity_type="ai_agent", entity_id=agent_id,
                 summary="Ajan profili güncellendi", details={"fields": sorted(changes)})
    updated = AIAgentsSQLiteRepository(get_auth_repository().runtime).get(agent_id)
    return AiAgent(**updated)


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(agent_id: str, user: dict = Depends(require_admin)) -> None:
    doc = AIAgentsSQLiteRepository(get_auth_repository().runtime).get(agent_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Ajan bulunamadı")
    AIAgentsSQLiteRepository(get_auth_repository().runtime).delete(agent_id)
    await record(actor=user["username"], event="ai_agent.deleted", entity_type="ai_agent", entity_id=agent_id,
                 summary=f"Ajan profili silindi: {doc['name']}")
