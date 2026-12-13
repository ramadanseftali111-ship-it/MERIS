from fastapi import APIRouter, HTTPException, Query

from lib.audit import record
from lib.auth_store import get_auth_repository
from lib.tasks_sqlite import TasksSQLiteRepository
from models.core import PRIORITY_TR, Task, TaskCreate, TaskStatus, TaskStatusUpdate, TaskUpdate, utcnow

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("", response_model=Task, status_code=201)
async def create_task(body: TaskCreate) -> Task:
    task = Task(**body.model_dump())
    TasksSQLiteRepository(get_auth_repository().runtime).create(task.model_dump(mode="json"))
    await record(actor="dashboard", event="task.created", entity_type="task", entity_id=task.id,
                 summary=f"Görev oluşturuldu: {task.title}", details={"priority": task.priority, "due_date": task.due_date})
    return task


@router.get("", response_model=list[Task])
async def list_tasks(status: TaskStatus | None = Query(default=None)) -> list[Task]:
    docs = TasksSQLiteRepository(get_auth_repository().runtime).list(status)
    return [Task(**doc) for doc in docs]


@router.get("/{task_id}", response_model=Task)
async def get_task(task_id: str) -> Task:
    doc = TasksSQLiteRepository(get_auth_repository().runtime).get(task_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Görev bulunamadı")
    return Task(**doc)


@router.patch("/{task_id}/status", response_model=Task)
async def update_task_status(task_id: str, body: TaskStatusUpdate) -> Task:
    repo = TasksSQLiteRepository(get_auth_repository().runtime)
    current = repo.get(task_id)
    if not current:
        raise HTTPException(status_code=404, detail="Görev bulunamadı")
    previous = current["status"]
    if previous == body.status:
        return Task(**current)
    repo.update(task_id, {"status": body.status, "updated_at": utcnow().isoformat()})
    await record(actor="dashboard", event="task.status_changed", entity_type="task", entity_id=task_id,
                 summary=f"Görev durumu: {previous} → {body.status}", details={"from": previous, "to": body.status})
    return await get_task(task_id)


@router.patch("/{task_id}", response_model=Task)
async def update_task(task_id: str, body: TaskUpdate) -> Task:
    repo = TasksSQLiteRepository(get_auth_repository().runtime)
    current = repo.get(task_id)
    if not current:
        raise HTTPException(status_code=404, detail="Görev bulunamadı")
    changes = body.model_dump(exclude_none=True, exclude={"clear_due_date"})
    if body.clear_due_date:
        changes["due_date"] = None
    if not changes:
        raise HTTPException(status_code=400, detail="Değiştirilecek alan yok")
    repo.update(task_id, {**changes, "updated_at": utcnow().isoformat()})
    parts = [f"öncelik {PRIORITY_TR[changes['priority']]}" if "priority" in changes else "",
             f"son tarih {changes['due_date'] or 'kaldırıldı'}" if "due_date" in changes else "",
             "başlık" if "title" in changes else ""]
    await record(actor="dashboard", event="task.updated", entity_type="task", entity_id=task_id,
                 summary=f"Görev güncellendi: {current['title']} ({', '.join(p for p in parts if p)})", details=changes)
    return await get_task(task_id)


from lib.capabilities import static  # noqa: E402

static("tasks", "Görev yönetimi", "Görevler", "Görev ekleme, listeleme, geciken ve onay bekleyen görevler", module="tasks", status="active", detail="yazarak veya sesle")
