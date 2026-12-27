import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from .. import schemas
from ..account_lifecycle import AccountNotDeletable, build_account_export, delete_account
from ..account_protection import (
    check_password_recheck_budget,
    enforce_export_rate_limit,
    record_password_recheck_failure,
)
from ..auth import create_access_token, get_current_user, hash_password, verify_password
from ..database import get_db
from ..models import User

router = APIRouter(prefix="/api/account", tags=["account"])

_logger = logging.getLogger("app.account")


@router.get("", response_model=schemas.UserOut)
def get_account(current_user: User = Depends(get_current_user)):
    return current_user


@router.put("", response_model=schemas.UserOut)
def update_account(
    body: schemas.AccountUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.currency is not None and (len(body.currency) != 3 or not body.currency.isalpha()):
        raise HTTPException(status_code=422, detail="currency must be a 3-letter ISO 4217 code (e.g. USD, GBP)")

    current_user.currency = body.currency.upper() if body.currency is not None else None
    db.commit()
    db.refresh(current_user)
    return current_user


def _require_current_password(user: User, password: str, failure_event: str) -> None:
    """403 on a wrong password; wrong passwords count against the account's
    re-check budget (account_protection.py), shared by every caller."""
    check_password_recheck_budget(user.id)
    if not verify_password(password, user.password_hash):
        record_password_recheck_failure(user.id)
        _logger.warning(failure_event, extra={"reason": "invalid_password"})
        raise HTTPException(status_code=403, detail="Incorrect password")


_SESSION_ENDED_DETAIL = "Invalid or expired token"


def _end_other_sessions(user: User, db: Session, *, new_password_hash: str | None = None) -> schemas.TokenOut:
    """Bumps the session version, which ends every token issued before
    now, and returns a fresh token so this session carries on. With
    `new_password_hash`, the password changes in the same statement.

    One conditional UPDATE does both: it only matches while the version
    is still the one this request authenticated with (get_current_user
    checked the token against it). If an overlapping request (another
    device signing out, or a second password change) bumped it first,
    this request's own session has already been ended: nothing is
    written and it gets the same 401 as any other ended session, instead
    of both requests writing the same next version and one of them
    keeping a token that should have been revoked. The new token carries
    the version this UPDATE set (loaded + 1), not a re-read after commit,
    which could pick up a later request's version."""
    loaded_version = user.session_version or 0
    values: dict = {User.session_version: loaded_version + 1}
    if new_password_hash is not None:
        values[User.password_hash] = new_password_hash
    updated = (
        db.query(User)
        .filter(User.id == user.id, User.session_version == loaded_version)
        .update(values, synchronize_session=False)
    )
    if updated != 1:
        db.rollback()
        raise HTTPException(status_code=401, detail=_SESSION_ENDED_DETAIL)
    db.commit()
    return schemas.TokenOut(access_token=create_access_token(user.id, loaded_version + 1))


@router.post("/password", response_model=schemas.TokenOut)
def change_password(
    body: schemas.PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Changes the password after the current one is given again, and
    signs out every other session. Returns a new token for this one."""
    if current_user.is_demo:
        raise HTTPException(status_code=403, detail="Demo accounts have no password to change.")
    _require_current_password(current_user, body.current_password, "password_change_failed")
    if body.new_password == body.current_password:
        raise HTTPException(status_code=422, detail="Choose a password different from your current one.")
    token = _end_other_sessions(current_user, db, new_password_hash=hash_password(body.new_password))
    _logger.info("password_changed")
    return token


@router.post("/sign-out-other-sessions", response_model=schemas.TokenOut)
def sign_out_other_sessions(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Ends every session except this one (for example after losing a
    phone). Returns a new token for this session. API keys are separate
    and keep working; revoke them on their own page."""
    token = _end_other_sessions(current_user, db)
    _logger.info("other_sessions_signed_out")
    return token


@router.get("/export")
def export_account(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Everything stored about this account, as a JSON download (privacy
    audit step 6). See account_lifecycle.build_account_export for what is
    left out and why."""
    enforce_export_rate_limit(current_user.id)
    data = build_account_export(db, current_user)
    filename = f"nutri-matic-export-{datetime.now(timezone.utc).date().isoformat()}.json"
    return JSONResponse(
        content=data,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.post("/delete", status_code=204)
def delete_own_account(
    body: schemas.AccountDeleteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Deletes the account and everything that depends on it, after the
    password is given again. Demo accounts have no password anyone knows
    and are deleted automatically when they expire."""
    if current_user.is_demo:
        raise HTTPException(status_code=403, detail="Demo accounts are deleted automatically when they expire.")
    _require_current_password(current_user, body.password, "account_delete_failed")
    try:
        delete_account(db, current_user)
    except AccountNotDeletable:
        raise HTTPException(status_code=403, detail="This account can't be deleted.") from None
