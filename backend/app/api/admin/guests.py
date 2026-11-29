from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_active_admin, require_browser_origin, require_csrf
from app.schemas.guests import GuestFields, GuestPatch, NoteBody, TagBody, TagsBody
from app.services.auth import Actor
from app.services.guests import (
    add_guest_note,
    create_guest,
    create_interest_tag,
    delete_guest,
    get_guest,
    guest_filter_options,
    list_guests,
    list_interest_tags,
    set_guest_tags,
    update_guest,
)

router = APIRouter(prefix="/api/admin", tags=["guests"])


@router.get("/guests")
def guests(
    q: str = Query(default="", max_length=200),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    interest_tag_id: int | None = Query(default=None, ge=1),
    age_min: int | None = Query(default=None, ge=0, le=130),
    age_max: int | None = Query(default=None, ge=0, le=130),
    gender: str | None = Query(default=None, max_length=30),
    _: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return list_guests(
        session,
        q=q,
        limit=limit,
        offset=offset,
        interest_tag_id=interest_tag_id,
        age_min=age_min,
        age_max=age_max,
        gender=gender,
    )


@router.get("/guests/filter-options")
def filter_options(
    _: Actor = Depends(require_active_admin), session: Session = Depends(get_db)
) -> dict:
    return guest_filter_options(session)


@router.get("/guests/{guest_id}")
def guest_detail(
    guest_id: int, _: Actor = Depends(require_active_admin), session: Session = Depends(get_db)
) -> dict:
    return get_guest(session, guest_id)


@router.post(
    "/guests",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def create(
    body: GuestFields,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return create_guest(session, body, actor)


@router.patch(
    "/guests/{guest_id}", dependencies=[Depends(require_browser_origin), Depends(require_csrf)]
)
def update(
    guest_id: int,
    body: GuestPatch,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return update_guest(session, guest_id, body, actor)


@router.delete(
    "/guests/{guest_id}",
    status_code=204,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def delete(
    guest_id: int,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> None:
    delete_guest(session, guest_id, actor)


@router.get("/interest-tags")
def interest_tags(
    _: Actor = Depends(require_active_admin), session: Session = Depends(get_db)
) -> list[dict]:
    return list_interest_tags(session)


@router.post(
    "/interest-tags",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def create_tag(
    body: TagBody, _: Actor = Depends(require_active_admin), session: Session = Depends(get_db)
) -> dict:
    return create_interest_tag(session, body)


@router.put(
    "/guests/{guest_id}/tags", dependencies=[Depends(require_browser_origin), Depends(require_csrf)]
)
def update_tags(
    guest_id: int,
    body: TagsBody,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return set_guest_tags(session, guest_id, body, actor)


@router.post(
    "/guests/{guest_id}/notes",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def add_note(
    guest_id: int,
    body: NoteBody,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return add_guest_note(session, guest_id, body, actor)
