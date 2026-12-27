import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from .. import schemas
from ..account_lifecycle import AccountNotDeletable, build_account_export, delete_account
from ..account_protection import (
    check_delete_password_budget,
    enforce_export_rate_limit,
    record_delete_password_failure,
)
from ..auth import get_current_user, verify_password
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
    check_delete_password_budget(current_user.id)
    if not verify_password(body.password, current_user.password_hash):
        record_delete_password_failure(current_user.id)
        _logger.warning("account_delete_failed", extra={"reason": "invalid_password"})
        raise HTTPException(status_code=403, detail="Incorrect password")
    try:
        delete_account(db, current_user)
    except AccountNotDeletable:
        raise HTTPException(status_code=403, detail="This account can't be deleted.") from None
