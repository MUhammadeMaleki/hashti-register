from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    get_settings,
    require_active_admin,
    require_browser_origin,
    require_csrf,
    require_super_admin,
)
from app.core.config import Settings
from app.services.auth import Actor
from app.services.event_import import confirm_import as confirm_events
from app.services.event_import import preview_import as preview_events
from app.services.event_import import template_bytes as event_template_bytes
from app.services.guest_import import confirm_import, preview_import, template_bytes
from app.services.import_files import read_xlsx

router = APIRouter(prefix="/api/admin/import", tags=["import"])
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/template")
def template(_: Actor = Depends(require_active_admin)) -> Response:
    return Response(
        template_bytes(),
        media_type=XLSX_TYPE,
        headers={
            "Content-Disposition": 'attachment; filename="hashti-guests-template.xlsx"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/preview", dependencies=[Depends(require_browser_origin), Depends(require_csrf)])
async def preview(
    file: UploadFile = File(...),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return preview_import(session, await read_xlsx(file), actor, settings)


@router.post("/confirm", dependencies=[Depends(require_browser_origin), Depends(require_csrf)])
async def confirm(
    file: UploadFile = File(...),
    preview_token: str = Form(...),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return confirm_import(session, await read_xlsx(file), preview_token, actor, settings)


@router.get("/events/template")
def event_template(_: Actor = Depends(require_super_admin)) -> Response:
    return Response(
        event_template_bytes(),
        media_type=XLSX_TYPE,
        headers={
            "Content-Disposition": 'attachment; filename="hashti-events-template.xlsx"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/events/preview", dependencies=[Depends(require_browser_origin), Depends(require_csrf)]
)
async def event_preview(
    file: UploadFile = File(...),
    actor: Actor = Depends(require_super_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return preview_events(session, await read_xlsx(file), actor, settings)


@router.post(
    "/events/confirm", dependencies=[Depends(require_browser_origin), Depends(require_csrf)]
)
async def event_confirm(
    file: UploadFile = File(...),
    preview_token: str = Form(...),
    actor: Actor = Depends(require_super_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return confirm_events(session, await read_xlsx(file), preview_token, actor, settings)
