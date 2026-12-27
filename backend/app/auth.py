"""Password hashing and JWT issuance/verification.

Access-token-only (no refresh tokens) — see docs/auth-model-review.md for
the full reasoning, revisited now that commercial use is on the table.
Short version: refresh-token rotation is complexity nobody's confirmed
demand for yet, and this app's real revocation exposure is smaller than it
looks because the token only ever carries identity (`sub: user_id`), never
tier/permissions — those get checked against live DB state on every
request (see the entitlement layer in routers), so a stale-but-unexpired
token doesn't grant stale privileges, only continued access as that user.
Given that, the cheap lever that actually matters is a short expiry, not a
refresh-token system. Tokens are carried via the Authorization header, not
cookies, matching the frontend's CSR-only architecture.
"""

import hashlib
import os
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .demo_lifecycle import is_expired_demo
from .goals import attach_goals, replace_goals
from .models import Profile, User

DEV_JWT_SECRET = "dev-secret-change-me"  # never valid when APP_ENV=production — see _resolve_jwt_secret

MIN_JWT_SECRET_LENGTH = 32

# SHA-256 digests of secrets that have been published in this repository
# and must never be accepted again, whatever APP_ENV says. Digests rather
# than the values themselves so the source doesn't republish them.
#   - the JWT_SECRET literal that docker-compose.yml carried until it was
#     replaced with ${JWT_SECRET:?...}
PUBLISHED_JWT_SECRET_SHA256 = frozenset(
    {
        "8ff888cc9e6005c6f5e69e7f256de88a10768a52e06d396e5c161ef1667f1f3c",
    }
)


def _resolve_jwt_secret() -> str:
    """Return the HS256 signing secret.

    An explicitly set JWT_SECRET is always validated, in every environment:
    it must be at least MIN_JWT_SECRET_LENGTH characters and must not be a
    value that has been published in this repository. A short or public
    secret lets anyone forge a valid token for any user id, and production
    containers don't reliably carry APP_ENV, so this check can't depend on
    it.

    When JWT_SECRET is unset, the public dev fallback is used, except when
    APP_ENV=production, which refuses to start. That keeps the test suite
    and a bare `uvicorn app.main:app` working without any setup. See
    DEPLOYMENT.md for the full list of required production variables."""
    secret = os.environ.get("JWT_SECRET")
    if secret is not None:
        if len(secret) < MIN_JWT_SECRET_LENGTH:
            raise RuntimeError(
                f"JWT_SECRET is set but shorter than {MIN_JWT_SECRET_LENGTH} characters — "
                "refusing to start. Generate one with "
                "`python -c \"import secrets; print(secrets.token_hex(32))\"`. See DEPLOYMENT.md."
            )
        if hashlib.sha256(secret.encode("utf-8")).hexdigest() in PUBLISHED_JWT_SECRET_SHA256:
            raise RuntimeError(
                "JWT_SECRET is a value that has been published in this repository — "
                "refusing to start. Generate a new private one. See DEPLOYMENT.md."
            )
        return secret
    if os.environ.get("APP_ENV", "development") == "production":
        raise RuntimeError(
            "JWT_SECRET is not set and APP_ENV=production — refusing to start with the "
            "public dev fallback secret. Set JWT_SECRET to a real, private value. See DEPLOYMENT.md."
        )
    return DEV_JWT_SECRET


JWT_SECRET = _resolve_jwt_secret()
JWT_ALGORITHM = "HS256"
# Shortened from 7 days per docs/auth-model-review.md. Revocation is
# per account only (users.session_version: changing the password or
# "sign out other devices" ends every older token), not per token, so
# this is still the main lever against a stolen token staying valid. 24h balances that against not forcing
# a stuck-open frontend to re-prompt login mid-session.
JWT_EXPIRY = timedelta(hours=24)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_owner_profile(db: Session, user: User, name: str = "Me") -> Profile:
    """Every account needs exactly one is_account_owner Profile from the
    moment it's created — register() and demo_data.create_demo_account()
    both call this; migrate_profiles.py does the equivalent for accounts
    that predate this feature. Copies whatever bio fields the User row
    already has (typically none, for a fresh registration) rather than
    leaving the new profile blank when the caller already knows them (see
    demo_data.py, which sets these on User before this runs)."""
    profile = Profile(
        user_id=user.id,
        name=name,
        is_account_owner=True,
        sex=user.sex,
        birth_year=user.birth_year,
        activity_level=user.activity_level,
        is_pregnant=user.is_pregnant,
        is_lactating=user.is_lactating,
        weight_kg=user.weight_kg,
        height_cm=user.height_cm,
        dietary_pattern=user.dietary_pattern,
    )
    db.add(profile)
    db.flush()
    # prompt 2.1: ProfileGoal, not Profile.goal, is the real source of
    # truth — without this, a demo account created with user.goal already
    # set (see demo_data.py) would carry the legacy mirror column but no
    # actual active goal, silently losing e.g. the weight-loss deficit.
    replace_goals(db, profile, [user.goal] if user.goal else [])
    return profile


def create_access_token(user_id: int, session_version: int = 0) -> str:
    """`sv` is the account's session_version when the token was issued.
    Changing the password or signing out other devices bumps that number,
    which ends every token issued before it (see token_is_current)."""
    payload = {
        "sub": str(user_id),
        "sv": session_version,
        "exp": datetime.now(timezone.utc) + JWT_EXPIRY,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


class InvalidToken(ValueError):
    pass


def decode_access_token_claims(token: str) -> tuple[int, int]:
    """Returns (user id, session version), or raises InvalidToken. Tokens
    issued before session versions existed carry no `sv` and count as 0,
    the version every account started at, so they stay valid until the
    account's first password change or sign-out of other devices."""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return int(payload["sub"]), int(payload.get("sv", 0))
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError) as e:
        raise InvalidToken(str(e)) from e


def decode_access_token(token: str) -> int:
    """Returns the user id encoded in the token, or raises InvalidToken."""
    return decode_access_token_claims(token)[0]


def token_is_current(user: User, session_version: int) -> bool:
    return session_version == (user.session_version or 0)


_bearer = HTTPBearer()
_optional_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    try:
        user_id, session_version = decode_access_token_claims(credentials.credentials)
    except InvalidToken:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from None

    user = db.get(User, user_id)
    # a token from before the last password change / sign-out of other
    # devices gets the same generic answer as any other rejected token
    if user is None or is_expired_demo(user) or not token_is_current(user, session_version):
        # Same generic message as an actually-expired/invalid JWT — an
        # expired demo account must not be distinguishable from any other
        # rejected token (see demo_lifecycle.py).
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def get_owned_profile(
    profile_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Profile:
    """The 'which household member is this request for' dependency —
    every profile-scoped endpoint (diary, weight log, meal plan, dietary
    constraints) takes this instead of assuming current_user's own data
    directly. Omitting profile_id defaults to the caller's own owner
    profile, so an existing single-profile API caller/test keeps working
    unchanged. A profile_id belonging to a different account 404s, same
    shape as any other not-found/not-yours resource in this app — never
    a 403 that would confirm the id exists at all."""
    if profile_id is None:
        owner_profile = (
            db.query(Profile)
            .filter(Profile.user_id == current_user.id, Profile.is_account_owner.is_(True))
            .first()
        )
        if owner_profile is None:
            # every account gets one at registration/demo-creation, and
            # `python -m app.migrate_profiles` backfills pre-existing ones —
            # reaching this means that hasn't been run yet against this account
            raise HTTPException(status_code=500, detail="Account has no owner profile — run app.migrate_profiles")
        return attach_goals(db, owner_profile)
    profile = db.get(Profile, profile_id)
    if profile is None or profile.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Profile not found")
    return attach_goals(db, profile)


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
    db: Session = Depends(get_db),
) -> User | None:
    """For endpoints usable both signed-out and signed-in (e.g. food search)
    where a logged-in user's dietary constraints should apply but the
    endpoint itself doesn't require auth. Unlike get_current_user, a
    missing/invalid/expired token here just means "anonymous", never a 401
    — the caller gets an unfiltered result instead."""
    if credentials is None:
        return None
    try:
        user_id, session_version = decode_access_token_claims(credentials.credentials)
    except InvalidToken:
        return None
    user = db.get(User, user_id)
    if user is not None and (is_expired_demo(user) or not token_is_current(user, session_version)):
        return None
    return user


def get_optional_owned_profile(
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> Profile | None:
    """Optional-auth counterpart to get_owned_profile, for endpoints usable
    both signed-out and signed-in (food/recipe search, complement
    suggestions) that don't take an explicit profile_id today. Always
    resolves to the caller's OWNER profile when logged in — a documented
    limitation, not a bug: a household member other than the account owner
    doesn't get their own dietary filtering applied to these specific
    endpoints yet, only to the explicitly profile_id-scoped ones (diary,
    weight log, meal plan, dietary constraints)."""
    if current_user is None:
        return None
    profile = (
        db.query(Profile)
        .filter(Profile.user_id == current_user.id, Profile.is_account_owner.is_(True))
        .first()
    )
    return attach_goals(db, profile) if profile is not None else None
