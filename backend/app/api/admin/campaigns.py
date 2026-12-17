"""Admin campaign endpoints (equal access for active super_admin and secretary)."""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    get_settings,
    require_active_admin,
    require_browser_origin,
    require_csrf,
)
from app.core.config import Settings
from app.schemas.campaigns import (
    AttendanceHistoryFilter,
    AudienceSelectRequest,
    CampaignPreviewRequest,
    CampaignRetryRequest,
    ChannelFilter,
    FinanceFilter,
)
from app.services.auth import Actor
from app.services.campaigns import (
    campaign_defaults,
    cancel_campaign,
    confirm_campaign,
    create_campaign_preview,
    get_campaign_detail,
    list_audience,
    list_campaigns,
    retry_campaign_deliveries,
    select_audience,
)

router = APIRouter(prefix="/api/admin/campaigns", tags=["campaigns"])


@router.get("/defaults")
def get_defaults(
    event_id: int | None = Query(default=None, ge=1),
    _: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return campaign_defaults(session, event_id=event_id, settings=settings)


@router.get("/audience")
def get_audience(
    q: str = Query(default="", max_length=200),
    interest_tag_ids: list[int] = Query(default_factory=list),
    attended_event_ids: list[int] = Query(default_factory=list),
    attendance_history: AttendanceHistoryFilter = Query(default="all"),
    finance_filter: FinanceFilter = Query(default="all"),
    channel_filter: ChannelFilter = Query(default="all"),
    age_min: int | None = Query(default=None, ge=0, le=130),
    age_max: int | None = Query(default=None, ge=0, le=130),
    gender: str | None = Query(default=None, max_length=30),
    target_event_id: int | None = Query(default=None, ge=1),
    exclude_registered: bool = Query(default=True),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return list_audience(
        session,
        q=q,
        interest_tag_ids=interest_tag_ids,
        attended_event_ids=attended_event_ids,
        attendance_history=attendance_history,
        finance_filter=finance_filter,
        channel_filter=channel_filter,
        age_min=age_min,
        age_max=age_max,
        gender=gender,
        target_event_id=target_event_id,
        exclude_registered=exclude_registered,
        limit=limit,
        offset=offset,
        settings=settings,
    )


@router.post(
    "/audience/select",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def post_audience_select(
    body: AudienceSelectRequest,
    _: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return select_audience(session, body=body, settings=settings)


@router.post(
    "/previews",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def post_preview(
    body: CampaignPreviewRequest,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return create_campaign_preview(session, body=body, actor=actor, settings=settings)


@router.post(
    "/{campaign_id}/confirm",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def post_confirm(
    campaign_id: int,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return confirm_campaign(session, campaign_id=campaign_id, actor=actor, settings=settings)


@router.post(
    "/{campaign_id}/cancel",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def post_cancel(
    campaign_id: int,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return cancel_campaign(session, campaign_id=campaign_id, actor=actor)


@router.post(
    "/{campaign_id}/retry",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def post_retry(
    campaign_id: int,
    body: CampaignRetryRequest,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return retry_campaign_deliveries(
        session, campaign_id=campaign_id, body=body, actor=actor, settings=settings
    )


@router.get("")
def get_campaigns(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return list_campaigns(session, limit=limit, offset=offset)


@router.get("/{campaign_id}")
def get_campaign(
    campaign_id: int,
    status: Literal[
        "queued", "processing", "sent", "delivered", "failed", "unknown", "stale", "cancelled"
    ]
    | None = Query(default=None),
    channel: Literal["telegram", "bale", "sms"] | None = Query(default=None),
    failure_kind: Literal["retryable", "permanent"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return get_campaign_detail(
        session,
        campaign_id=campaign_id,
        status=status,
        channel=channel,
        failure_kind=failure_kind,
        limit=limit,
        offset=offset,
    )
