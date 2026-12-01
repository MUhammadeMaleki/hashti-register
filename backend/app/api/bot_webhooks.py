"""Bale webhook endpoint and Uvicorn access log secret redaction filter."""

import hmac
import logging
import re

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from app.api.dependencies import get_settings
from app.bot.clients.bale import BaleBotClient
from app.bot.dispatcher import schedule_outbox_dispatch
from app.bot.router import UpdateResult, process_update
from app.core.config import Settings

router = APIRouter(tags=["bot-webhooks"])

_WEBHOOK_SECRET_RE = re.compile(r"(/api/bot/webhooks/[^/\s]+/)([^/\s?\"']+)")


def redact_webhook_secrets(value: str) -> str:
    return _WEBHOOK_SECRET_RE.sub(r"\1[REDACTED]", value)


class WebhookSecretRedactionFilter(logging.Filter):
    """Scrub secret path segments from Uvicorn access logs before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_webhook_secrets(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                redact_webhook_secrets(arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        elif isinstance(record.args, dict):
            record.args = {
                key: redact_webhook_secrets(val) if isinstance(val, str) else val
                for key, val in record.args.items()
            }
        return True


def install_webhook_log_filter() -> None:
    access_logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, WebhookSecretRedactionFilter) for f in access_logger.filters):
        access_logger.addFilter(WebhookSecretRedactionFilter())


@router.post("/api/bot/webhooks/bale/{webhook_secret}")
async def bale_webhook(
    webhook_secret: str,
    request: Request,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
) -> dict:
    configured_secret = (
        settings.bale_webhook_secret.get_secret_value()
        if settings.bale_bot_enabled and settings.bale_webhook_secret is not None
        else None
    )
    if configured_secret is None or not hmac.compare_digest(webhook_secret, configured_secret):
        raise HTTPException(status_code=403, detail="invalid_webhook_secret")

    try:
        payload = await request.json()
    except ValueError:
        return {"ok": True, "result": UpdateResult.FAILED_PERMANENT}

    handler = getattr(request.app.state, "bot_update_handler", None)
    injected_client = getattr(request.app.state, "bale_bot_client", None)

    if injected_client is not None:
        result = process_update(
            request.app.state.sessions,
            platform="bale",
            raw_update=payload,
            client=injected_client,
            handler=handler,
        )
    else:
        with BaleBotClient.from_settings(settings) as client:
            result = process_update(
                request.app.state.sessions,
                platform="bale",
                raw_update=payload,
                client=client,
                handler=handler,
            )

    if result == UpdateResult.TRANSIENT_ERROR:
        raise HTTPException(status_code=503, detail="temporary_bot_error")
    if result == UpdateResult.PROCESSED:
        schedule_outbox_dispatch(background_tasks, request)
    return {"ok": True, "result": result.value}
