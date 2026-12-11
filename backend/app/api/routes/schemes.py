from fastapi import APIRouter, Query

from app.api.deps import BusDep, SessionDep, SettingsDep, WorkspaceDep
from app.db.models import AlertStatus
from app.schemas import ScanResult, SchemeDetail, SchemeOut, SchemePage, SchemePatch
from app.services import schemes as svc
from app.services.network import KINDS

router = APIRouter(prefix="/schemes", tags=["network schemes"])


@router.get("", response_model=SchemePage)
async def list_schemes(
    session: SessionDep,
    settings: SettingsDep,
    bus: BusDep,
    ws: WorkspaceDep,
    status_: AlertStatus | None = Query(None, alias="status"),
    kind: str | None = Query(None, pattern="^(" + "|".join(KINDS) + ")$"),
):
    """Laundering schemes across several transactions: round-tripping, mule collection, layering."""
    if not svc.scanned_recently(ws.id, 30):
        await svc.scan(session, ws.id, settings.reporting_threshold, bus)
    return await svc.list_schemes(session, ws.id, status=status_, kind=kind)


@router.post("/scan", response_model=ScanResult)
async def scan(session: SessionDep, settings: SettingsDep, bus: BusDep, ws: WorkspaceDep):
    return await svc.scan(session, ws.id, settings.reporting_threshold, bus)


@router.get("/{scheme_id}", response_model=SchemeDetail)
async def get_scheme(scheme_id: int, session: SessionDep, ws: WorkspaceDep):
    return await svc.get_scheme(session, ws.id, scheme_id)


@router.patch("/{scheme_id}", response_model=SchemeOut)
async def update_scheme(scheme_id: int, patch: SchemePatch, session: SessionDep, ws: WorkspaceDep):
    return await svc.update_status(session, ws.id, scheme_id, patch.status)
