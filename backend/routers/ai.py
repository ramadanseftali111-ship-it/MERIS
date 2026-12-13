"""AI provider registry (OpenAI, Abacus RouteLLM, Emergent universal key, custom OpenAI-compatible APIs).

Keys are encrypted at rest (lib/secrets_box) and never returned or logged. Connection tests send one tiny real
request to the provider. Jarvis chat is NOT wired to these providers yet (user decision) — settings only.
"""

import time
import uuid

from fastapi import APIRouter, Depends, HTTPException

from lib.audit import record
from lib.data_sqlite import AIProvidersSQLiteRepository
from lib.auth_store import get_auth_repository
from lib.llm import LlmError, complete, emergent_key, provider_key
from lib.secrets_box import encrypt, mask
from lib.security import require_admin
from lib.settings_store import get_system, set_system_section
from lib.settings_sqlite import SettingsSQLiteRepository
from models.core import utcnow
from lib.model_router import classify, route_status
from lib.security import require_user
from models.settings import (AiRoute, AiRouting, AiRoutingView, RouteTestResult, AiDefault, AiOverview, AiProvider, AiProviderCreate, AiProviderUpdate, AiTestRequest,
                             AiTestResult)

router = APIRouter(prefix="/ai", tags=["ai"])

EMERGENT_MODELS = [
    "openai/gpt-6-luna", "openai/gpt-5.2", "openai/gpt-5.4", "openai/gpt-5.6-terra",
    "anthropic/claude-opus-5-5", "anthropic/claude-sonnet-5-5", "anthropic/claude-sonnet-4-6", "anthropic/claude-haiku-5-5",
    "gemini/gemini-3.1-pro-preview", "gemini/gemini-3-flash-preview",
]
SEED = [
    {"slug": "ramadan-jarvis-routellm", "name": "Abacus RouteLLM", "kind": "routellm",
     "endpoint_url": "https://routellm.abacus.ai/v1/chat/completions", "model": "route-llm", "models": ["route-llm"]},
    {"slug": "openai", "name": "OpenAI", "kind": "openai", "endpoint_url": "https://api.openai.com/v1/chat/completions",
     "model": "gpt-5.2", "models": ["gpt-5.2", "gpt-5.4", "gpt-5-mini", "gpt-4.1"]},
    {"slug": "emergent", "name": "Emergent Evrensel Anahtar", "kind": "emergent", "endpoint_url": "",
     "model": "openai/gpt-5.2", "models": EMERGENT_MODELS},
]
TEST_PROMPT = "Bağlantı testi. Sadece OK yaz."


async def ensure_ai_providers() -> None:
    """Seeds the three built-in providers once (by slug). Existing records — and their keys — are never touched."""
    now = utcnow()
    for seed in SEED:
        AIProvidersSQLiteRepository(get_auth_repository().runtime).upsert_seed({**seed,
            "id": str(uuid.uuid4()), "api_key_enc": None, "key_mask": "", "enabled": True, "builtin": True,
            "status": "untested", "last_tested_at": None, "last_latency_ms": None, "last_error": "",
            "created_at": now, "updated_at": now})
    # newly supported universal-key models (verified against the Emergent model list) are added, never removed
    AIProvidersSQLiteRepository(get_auth_repository().runtime).add_models("emergent", EMERGENT_MODELS)
    # task routing defaults, once: fast GPT-6 Luna for simple chat (owner's choice), stronger models for heavy work
    sys_doc = SettingsSQLiteRepository(get_auth_repository().runtime).get_system()
    em = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_slug("emergent")
    if "ai_routing" not in sys_doc and em:
        await set_system_section("ai_routing", AiRouting(
            simple=AiRoute(provider_id=em["id"], model="openai/gpt-6-luna"),
            complex=AiRoute(provider_id=em["id"], model="anthropic/claude-sonnet-5-5"),
            coding=AiRoute(provider_id=em["id"], model="anthropic/claude-sonnet-5-5"),
            research=AiRoute(provider_id=em["id"], model="gemini/gemini-3.1-pro-preview")).model_dump())


def to_public(doc: dict) -> AiProvider:
    emergent = doc["kind"] == "emergent"
    has_key = bool(emergent_key()) if emergent else bool(doc.get("api_key_enc"))
    status = doc.get("status", "untested") if has_key else "no_key"
    fields = {k: v for k, v in doc.items() if k in AiProvider.model_fields}
    return AiProvider(**{**fields, "has_key": has_key, "status": status,
                         "key_mask": "Emergent yönetimli" if emergent else doc.get("key_mask", "")})


async def load(provider_id: str) -> dict:
    doc = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_id(provider_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Sağlayıcı bulunamadı")
    return doc


@router.get("/overview", response_model=AiOverview)
async def overview() -> AiOverview:
    docs = AIProvidersSQLiteRepository(get_auth_repository().runtime).list()
    return AiOverview(providers=[to_public(d) for d in docs], default=(await get_system()).ai_default)


@router.post("/providers", response_model=AiProvider, status_code=201)
async def create_provider(body: AiProviderCreate, user: dict = Depends(require_admin)) -> AiProvider:
    existing = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_slug(body.slug)
    if existing:
        raise HTTPException(status_code=409, detail="Bu sağlayıcı kimliği zaten kayıtlı")
    now = utcnow()
    key = body.api_key.strip() if body.api_key else None
    doc = {**body.model_dump(exclude={"api_key"}), "id": str(uuid.uuid4()),
           "models": body.models or [body.model], "api_key_enc": encrypt(key) if key else None,
           "key_mask": mask(key) if key else "", "enabled": True, "builtin": False, "status": "untested",
           "last_tested_at": None, "last_latency_ms": None, "last_error": "", "created_at": now, "updated_at": now}
    if body.model not in doc["models"]:
        doc["models"] = [body.model, *doc["models"]]
    AIProvidersSQLiteRepository(get_auth_repository().runtime).upsert_seed(doc)
    await record(actor=user["username"], event="ai.provider_created", entity_type="ai_provider", entity_id=doc["id"],
                 summary=f"Yapay zekâ sağlayıcısı eklendi: {body.name}", details={"slug": body.slug, "has_key": bool(key)})
    return to_public(doc)


@router.patch("/providers/{provider_id}", response_model=AiProvider)
async def update_provider(provider_id: str, body: AiProviderUpdate, user: dict = Depends(require_admin)) -> AiProvider:
    doc = await load(provider_id)
    emergent = doc["kind"] == "emergent"
    if emergent and (body.api_key or body.clear_key or body.endpoint_url):
        raise HTTPException(status_code=400, detail="Emergent sağlayıcısının adresi ve anahtarı platform tarafından yönetilir")
    changes: dict = {k: v for k, v in body.model_dump(exclude={"api_key", "clear_key"}).items() if v is not None}
    if body.api_key:
        key = body.api_key.strip()
        changes.update(api_key_enc=encrypt(key), key_mask=mask(key), status="untested", last_error="")
    elif body.clear_key:
        changes.update(api_key_enc=None, key_mask="", status="untested", last_error="")
    if "endpoint_url" in changes or "model" in changes:
        changes.setdefault("status", "untested")
    models = changes.get("models", doc.get("models", []))
    model = changes.get("model", doc["model"])
    if model not in models:
        changes["models"] = [model, *models]
    if changes.get("enabled") is False and (await get_system()).ai_default.provider_id == provider_id:
        raise HTTPException(status_code=409, detail="Bu sağlayıcı varsayılan model olarak seçili. Devre dışı bırakmadan önce başka bir varsayılan seçin.")
    if (body.clear_key and doc["kind"] != "emergent") and (await get_system()).ai_default.provider_id == provider_id:
        raise HTTPException(status_code=409, detail="Varsayılan sağlayıcının anahtarı silinemez. Önce başka bir varsayılan seçin.")
    changes["updated_at"] = utcnow()
    AIProvidersSQLiteRepository(get_auth_repository().runtime).update(provider_id, changes)
    await record(actor=user["username"], event="ai.provider_updated", entity_type="ai_provider", entity_id=provider_id,
                 summary=f"Yapay zekâ sağlayıcısı güncellendi: {doc['name']}",
                 details={"fields": sorted(k for k in changes if k not in ("api_key_enc", "key_mask", "updated_at")),
                          "key_changed": bool(body.api_key or body.clear_key)})
    return to_public(await load(provider_id))


@router.delete("/providers/{provider_id}", status_code=204)
async def delete_provider(provider_id: str, user: dict = Depends(require_admin)) -> None:
    doc = await load(provider_id)
    if doc.get("builtin"):
        raise HTTPException(status_code=409, detail="Yerleşik sağlayıcı silinemez; devre dışı bırakabilirsiniz")
    AIProvidersSQLiteRepository(get_auth_repository().runtime).delete(provider_id)
    system = await get_system()
    if system.ai_default.provider_id == provider_id:
        await set_system_section("ai_default", AiDefault().model_dump())
    from lib.core_sqlite import AIAgentsSQLiteRepository
    profiles = AIAgentsSQLiteRepository(get_auth_repository().runtime)
    for profile in profiles.list():
        if profile["provider_id"] == provider_id:
            profiles.update(profile["id"], {"provider_id": None, "model": None, "updated_at": utcnow().isoformat(timespec="seconds")})
    await record(actor=user["username"], event="ai.provider_deleted", entity_type="ai_provider", entity_id=provider_id,
                 summary=f"Yapay zekâ sağlayıcısı silindi: {doc['name']}")


@router.post("/providers/{provider_id}/test", response_model=AiTestResult)
async def test_provider(provider_id: str, body: AiTestRequest, user: dict = Depends(require_admin)) -> AiTestResult:
    doc = await load(provider_id)
    model = body.model or doc["model"]
    if not provider_key(doc):
        return AiTestResult(provider_id=provider_id, ok=False, status="no_key", model=model,
                            message="API anahtarı girilmemiş" if doc["kind"] != "emergent" else "Emergent anahtarı sunucuda tanımlı değil")
    started = time.perf_counter()
    try:
        reply = await complete(doc, model, "Kısa cevap ver.", [{"role": "user", "content": TEST_PROMPT}], timeout=40, source="test")
        ok, message = True, "Bağlantı başarılı"
        if not doc.get("enabled", True):
            message += " — ancak sağlayıcı devre dışı; sohbette kullanmak için etkinleştirin"
    except LlmError as exc:
        ok, message, reply = False, str(exc), ""
    latency = int((time.perf_counter() - started) * 1000)
    status = "ok" if ok else "error"
    AIProvidersSQLiteRepository(get_auth_repository().runtime).update(provider_id, {
        "status": status, "last_tested_at": utcnow(), "last_latency_ms": latency if ok else None,
        "last_error": "" if ok else message})
    await record(actor=user["username"], event="ai.provider_tested", entity_type="ai_provider", entity_id=provider_id,
                 summary=f"Bağlantı testi {'başarılı' if ok else 'başarısız'}: {doc['name']} · {model}",
                 details={"ok": ok, "latency_ms": latency, "model": model})
    return AiTestResult(provider_id=provider_id, ok=ok, status=status, model=model, latency_ms=latency if ok else None,
                        message=message, reply_preview=reply.strip()[:120])


@router.put("/default", response_model=AiDefault)
async def set_default(body: AiDefault, user: dict = Depends(require_admin)) -> AiDefault:
    if body.provider_id:
        doc = await load(body.provider_id)
        if not doc.get("enabled", True):
            raise HTTPException(status_code=400, detail="Devre dışı bir sağlayıcı varsayılan yapılamaz. Önce sağlayıcıyı etkinleştirin.")
        if not provider_key(doc):
            raise HTTPException(status_code=400, detail="Bu sağlayıcının API anahtarı girilmemiş; varsayılan yapılamaz.")
        if not body.model:
            body.model = doc["model"]
        if body.model not in doc.get("models", []):
            raise HTTPException(status_code=400, detail="Seçilen model bu sağlayıcının model listesinde yok")
    else:
        body.model = None
    await set_system_section("ai_default", body.model_dump())
    await record(actor=user["username"], event="ai.default_changed", entity_type="settings", entity_id="global",
                 summary=f"Varsayılan model: {body.model or 'yok'}", details=body.model_dump())
    return body


@router.get("/routing", response_model=AiRoutingView)
async def get_routing(user: dict = Depends(require_user)) -> AiRoutingView:
    return AiRoutingView(routing=(await get_system()).ai_routing, effective=await route_status())


@router.put("/routing", response_model=AiRoutingView)
async def put_routing(body: AiRouting, user: dict = Depends(require_admin)) -> AiRoutingView:
    for task in ("simple", "complex", "coding", "research"):
        route: AiRoute = getattr(body, task)
        if route.provider_id:
            doc = AIProvidersSQLiteRepository(get_auth_repository().runtime).get_id(route.provider_id)
            if not doc:
                raise HTTPException(status_code=400, detail=f"{task}: sağlayıcı bulunamadı")
            if route.model and route.model not in doc.get("models", []):
                raise HTTPException(status_code=400, detail=f"{task}: {route.model} {doc['name']} listesinde yok")
    await set_system_section("ai_routing", body.model_dump())
    await record(actor=user["username"], event="ai.routing_changed", entity_type="settings", entity_id="ai_routing",
                 summary="Görev bazlı model seçimi güncellendi", details={t: getattr(body, t).model for t in ("simple", "complex", "coding", "research")})
    return await get_routing(user)


@router.get("/routing/classify", response_model=RouteTestResult)
async def classify_preview(q: str, user: dict = Depends(require_user)) -> RouteTestResult:
    task, reason = classify(q[:2000])
    return RouteTestResult(task=task, reason=reason)
