"""Post for Me webhook verification + translation — Layer 3 (ADR-016).

Post for Me POSTs ``{"event_type": "...", "data": {...}}`` and authenticates
with a static shared secret in the ``Post-For-Me-Webhook-Secret`` header
(not an HMAC over the body). We compare it in constant time, fail closed
when unconfigured, and translate the events we care about into the
provider-neutral events applied by ``ReconcileProviderEventUseCase``.

Account payloads carry platform tokens — never log a raw payload.
"""

from __future__ import annotations

import hmac
from typing import Any

from modules.channels.shared.use_cases.reconcile_provider_event import (
    AccountLostEvent,
    PostResultEvent,
)

from .postforme_gateway import PostForMeGateway

WEBHOOK_SECRET_HEADER = "Post-For-Me-Webhook-Secret"

EVENT_POST_RESULT_CREATED = "social.post.result.created"
EVENT_ACCOUNT_UPDATED = "social.account.updated"
SUBSCRIBED_EVENTS = (EVENT_POST_RESULT_CREATED, EVENT_ACCOUNT_UPDATED)
"""Event types to subscribe the webhook to."""


def secret_matches(provided: str | None, configured: str) -> bool:
    """Return ``True`` when the header secret equals the configured one.

    Constant-time; an empty configured secret never matches (fail closed).
    """
    if not configured or not provided:
        return False
    return hmac.compare_digest(provided.encode(), configured.encode())


def translate_event(payload: dict[str, Any]) -> PostResultEvent | AccountLostEvent | None:
    """Map a verified Post for Me webhook payload to a provider-neutral event.

    Returns ``None`` for events we don't act on or payloads missing ids.
    """
    event_type = payload.get("event_type")
    data = payload.get("data")
    if not isinstance(data, dict):
        return None

    if event_type == EVENT_POST_RESULT_CREATED:
        post_id = data.get("post_id")
        if not post_id:
            return None
        mapped = PostForMeGateway.result_to_publish_result(str(post_id), data)
        account_id = data.get("social_account_id")
        return PostResultEvent(
            provider="postforme",
            provider_post_id=str(post_id),
            success=mapped.success,
            provider_account_id=str(account_id) if account_id else None,
            platform_post_id=mapped.platform_post_id if mapped.success else None,
            platform_url=mapped.platform_url,
            error=mapped.error,
        )

    if event_type == EVENT_ACCOUNT_UPDATED:
        account_id = data.get("id")
        if account_id and data.get("status") == "disconnected":
            return AccountLostEvent(
                provider="postforme",
                provider_account_id=str(account_id),
                reason="Post for Me reports the account disconnected — reconnect the channel",
            )
    return None
