"""Throttles for the two requests that still reveal whether an email address
has an account, where a uniform response isn't practical:

- Sharing a recipe (`POST /api/recipes/{id}/shares`) only works with a
  registered address, so the answer differs. Every attempt counts, per
  account.
- Registering (`POST /api/auth/register`) with a taken address fails with
  "Email already registered"; hiding that needs an email-verified sign-up
  flow, which the app doesn't have. Only those failed attempts count, per
  client IP, but every attempt from an IP over its budget is refused. That
  way a genuine new user is only blocked after repeated collisions from
  their address, even if TRUSTED_PROXY_HOP_COUNT is unset and every
  request appears to come from the reverse proxy.

Clinician invites need no throttle here: they now answer identically
either way (routers/clinician.py).

Same backend selection and failure policy as demo_protection.py: the
shared Redis limiter when REDIS_URL is set, the in-process fallback
otherwise, and a 503 rather than an unlimited pass if Redis errors. Keys
are scoped ("share:", "register-conflict:") before hashing, so they never
share a bucket with the demo limiter's per-IP keys.
"""

import logging
import os

from fastapi import HTTPException, Request

from .demo_protection import _client_ip
from .rate_limit import SlidingWindowRateLimiter
from .redis_rate_limit import RateLimitStoreError, get_redis_rate_limiter, hash_rate_limit_key

_logger = logging.getLogger("app.enumeration")

SHARE_PER_ACCOUNT_LIMIT = int(os.environ.get("SHARE_RATE_LIMIT_PER_ACCOUNT", "20"))
SHARE_PER_ACCOUNT_WINDOW_SECONDS = int(os.environ.get("SHARE_RATE_LIMIT_PER_ACCOUNT_WINDOW_SECONDS", "3600"))
REGISTER_CONFLICT_PER_IP_LIMIT = int(os.environ.get("REGISTER_CONFLICT_RATE_LIMIT_PER_IP", "10"))
REGISTER_CONFLICT_PER_IP_WINDOW_SECONDS = int(
    os.environ.get("REGISTER_CONFLICT_RATE_LIMIT_PER_IP_WINDOW_SECONDS", "3600")
)

_share_fallback = SlidingWindowRateLimiter()
_register_conflict_fallback = SlidingWindowRateLimiter()

_SHARE_DETAIL = "Too many share attempts. Try again later."
_REGISTER_DETAIL = "Too many sign-up attempts. Try again later."
_STORE_UNAVAILABLE_DETAIL = "Temporarily unavailable. Try again shortly."


def _backend(fallback: SlidingWindowRateLimiter, scope: str, raw_key: str):
    redis_limiter = get_redis_rate_limiter()
    if redis_limiter is not None:
        return redis_limiter, hash_rate_limit_key(f"{scope}:{raw_key}")
    return fallback, f"{scope}:{raw_key}"


def _too_many(event: str, detail: str, retry_after: int) -> HTTPException:
    _logger.warning(event, extra={"retry_after_seconds": retry_after})
    return HTTPException(status_code=429, detail=detail, headers={"Retry-After": str(retry_after)})


def enforce_share_rate_limit(user_id: int) -> None:
    """Records one share attempt for this account; 429 once over budget."""
    limiter, key = _backend(_share_fallback, "share", str(user_id))
    try:
        allowed, retry_after = limiter.hit(key, SHARE_PER_ACCOUNT_LIMIT, SHARE_PER_ACCOUNT_WINDOW_SECONDS)
    except RateLimitStoreError as exc:
        _logger.error("share_rate_limit_store_error", extra={"error": str(exc)})
        raise HTTPException(status_code=503, detail=_STORE_UNAVAILABLE_DETAIL) from exc
    if not allowed:
        raise _too_many("share_rate_limited", _SHARE_DETAIL, retry_after)


def check_register_conflict_budget(request: Request) -> None:
    """Before any registration: refuse (429) if this IP has already used
    its budget of taken-address attempts. Records nothing."""
    limiter, key = _backend(_register_conflict_fallback, "register-conflict", _client_ip(request))
    try:
        allowed = limiter.peek(key, REGISTER_CONFLICT_PER_IP_LIMIT, REGISTER_CONFLICT_PER_IP_WINDOW_SECONDS)
    except RateLimitStoreError as exc:
        _logger.error("register_rate_limit_store_error", extra={"error": str(exc)})
        raise HTTPException(status_code=503, detail=_STORE_UNAVAILABLE_DETAIL) from exc
    if not allowed:
        raise _too_many("register_conflict_rate_limited", _REGISTER_DETAIL, 1)


def record_register_conflict(request: Request) -> None:
    """After a registration fails because the address is taken."""
    limiter, key = _backend(_register_conflict_fallback, "register-conflict", _client_ip(request))
    try:
        limiter.hit(key, REGISTER_CONFLICT_PER_IP_LIMIT, REGISTER_CONFLICT_PER_IP_WINDOW_SECONDS)
    except RateLimitStoreError as exc:
        # the 409 is still the right answer to this request; the next
        # request's budget check fails closed if the store stays down
        _logger.error("register_rate_limit_store_error", extra={"error": str(exc)})


def reset_enumeration_rate_limits() -> None:
    """Test-only: same contract as demo_protection.reset_demo_rate_limits."""
    _share_fallback.reset()
    _register_conflict_fallback.reset()
    redis_limiter = get_redis_rate_limiter()
    if redis_limiter is not None:
        redis_limiter.flush_all_test_only()
