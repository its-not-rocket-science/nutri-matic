"""Throttles for the self-service account endpoints (account_lifecycle.py):

- Export (`GET /api/account/export`) reads every row the account owns,
  so each request counts against a per-account budget.
- Deletion (`POST /api/account/delete`) asks for the password again.
  Only wrong passwords count, per account, so someone holding a stolen
  session token can't use it to guess the password; once over budget
  every attempt is refused until the window passes.

Same backend selection and failure policy as enumeration_protection.py:
the shared Redis limiter when REDIS_URL is set, the in-process fallback
otherwise, and a 503 rather than an unlimited pass if Redis errors.
"""

import logging
import os

from fastapi import HTTPException

from .rate_limit import SlidingWindowRateLimiter
from .redis_rate_limit import RateLimitStoreError, get_redis_rate_limiter, hash_rate_limit_key

_logger = logging.getLogger("app.account")

EXPORT_PER_ACCOUNT_LIMIT = int(os.environ.get("ACCOUNT_EXPORT_RATE_LIMIT_PER_ACCOUNT", "10"))
EXPORT_PER_ACCOUNT_WINDOW_SECONDS = int(os.environ.get("ACCOUNT_EXPORT_RATE_LIMIT_WINDOW_SECONDS", "3600"))
DELETE_PASSWORD_FAILURE_LIMIT = int(os.environ.get("ACCOUNT_DELETE_PASSWORD_FAILURE_LIMIT", "5"))
DELETE_PASSWORD_FAILURE_WINDOW_SECONDS = int(
    os.environ.get("ACCOUNT_DELETE_PASSWORD_FAILURE_WINDOW_SECONDS", "3600")
)

_export_fallback = SlidingWindowRateLimiter()
_delete_failure_fallback = SlidingWindowRateLimiter()

_STORE_UNAVAILABLE_DETAIL = "Temporarily unavailable. Try again shortly."


def _backend(fallback: SlidingWindowRateLimiter, scope: str, raw_key: str):
    redis_limiter = get_redis_rate_limiter()
    if redis_limiter is not None:
        return redis_limiter, hash_rate_limit_key(f"{scope}:{raw_key}")
    return fallback, f"{scope}:{raw_key}"


def _store_error(event: str, exc: RateLimitStoreError) -> HTTPException:
    _logger.error(event, extra={"error": str(exc)})
    return HTTPException(status_code=503, detail=_STORE_UNAVAILABLE_DETAIL)


def enforce_export_rate_limit(user_id: int) -> None:
    limiter, key = _backend(_export_fallback, "account-export", str(user_id))
    try:
        allowed, retry_after = limiter.hit(key, EXPORT_PER_ACCOUNT_LIMIT, EXPORT_PER_ACCOUNT_WINDOW_SECONDS)
    except RateLimitStoreError as exc:
        raise _store_error("account_export_rate_limit_store_error", exc) from exc
    if not allowed:
        _logger.warning("account_export_rate_limited", extra={"retry_after_seconds": retry_after})
        raise HTTPException(
            status_code=429,
            detail="Too many exports. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )


def check_delete_password_budget(user_id: int) -> None:
    """Before checking the password: 429 if this account has used its
    budget of wrong passwords. Records nothing."""
    limiter, key = _backend(_delete_failure_fallback, "account-delete-failure", str(user_id))
    try:
        allowed = limiter.peek(key, DELETE_PASSWORD_FAILURE_LIMIT, DELETE_PASSWORD_FAILURE_WINDOW_SECONDS)
    except RateLimitStoreError as exc:
        raise _store_error("account_delete_rate_limit_store_error", exc) from exc
    if not allowed:
        _logger.warning("account_delete_rate_limited")
        raise HTTPException(status_code=429, detail="Too many attempts. Try again later.")


def record_delete_password_failure(user_id: int) -> None:
    limiter, key = _backend(_delete_failure_fallback, "account-delete-failure", str(user_id))
    try:
        limiter.hit(key, DELETE_PASSWORD_FAILURE_LIMIT, DELETE_PASSWORD_FAILURE_WINDOW_SECONDS)
    except RateLimitStoreError as exc:
        # the 403 is still the right answer; the next attempt's budget
        # check fails closed if the store stays down
        _logger.error("account_delete_rate_limit_store_error", extra={"error": str(exc)})


def reset_account_rate_limits() -> None:
    """Test-only: same contract as enumeration_protection.reset_enumeration_rate_limits."""
    _export_fallback.reset()
    _delete_failure_fallback.reset()
    redis_limiter = get_redis_rate_limiter()
    if redis_limiter is not None:
        redis_limiter.flush_all_test_only()
