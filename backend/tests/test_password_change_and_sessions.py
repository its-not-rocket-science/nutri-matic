"""Changing the password and signing out other devices both end every
other session (users.session_version, carried in tokens as `sv`)."""

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.account_protection as protection
from app.auth import JWT_ALGORITHM, JWT_SECRET, decode_access_token_claims
from app.database import Base, get_db
from app.main import app

PASSWORD = "password123"
NEW_PASSWORD = "a-new-password-456"


@pytest.fixture
def client():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def register(client, email="me@example.com"):
    res = client.post("/api/auth/register", json={"email": email, "password": PASSWORD})
    assert res.status_code == 201
    return res.json()["access_token"]


def login(client, password, email="me@example.com"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def change(client, token, current=PASSWORD, new=NEW_PASSWORD):
    return client.post(
        "/api/account/password",
        json={"current_password": current, "new_password": new},
        headers=bearer(token),
    )


def test_change_password_ends_other_sessions_and_keeps_this_one(client):
    phone = register(client)
    laptop = login(client, PASSWORD).json()["access_token"]

    res = change(client, laptop)
    assert res.status_code == 200
    fresh = res.json()["access_token"]

    assert client.get("/api/account", headers=bearer(fresh)).status_code == 200
    assert client.get("/api/account", headers=bearer(laptop)).status_code == 401
    assert client.get("/api/account", headers=bearer(phone)).status_code == 401
    assert login(client, PASSWORD).status_code == 401
    assert login(client, NEW_PASSWORD).status_code == 200


def test_wrong_current_password_changes_nothing(client):
    token = register(client)
    res = change(client, token, current="not-it")
    assert res.status_code == 403
    assert client.get("/api/account", headers=bearer(token)).status_code == 200
    assert login(client, PASSWORD).status_code == 200


def test_new_password_must_be_long_enough_and_different(client):
    token = register(client)
    assert change(client, token, new="short").status_code == 422
    same = change(client, token, new=PASSWORD)
    assert same.status_code == 422
    assert client.get("/api/account", headers=bearer(token)).status_code == 200


def test_wrong_passwords_share_one_budget_with_account_deletion(client, monkeypatch):
    monkeypatch.setattr(protection, "DELETE_PASSWORD_FAILURE_LIMIT", 2)
    token = register(client)
    assert change(client, token, current="nope").status_code == 403
    assert client.post("/api/account/delete", json={"password": "nope"}, headers=bearer(token)).status_code == 403
    # over budget: refused even with the right password, and nothing changed
    assert change(client, token).status_code == 429
    assert login(client, PASSWORD).status_code == 200


def test_sign_out_other_sessions(client):
    phone = register(client)
    laptop = login(client, PASSWORD).json()["access_token"]

    res = client.post("/api/account/sign-out-other-sessions", headers=bearer(laptop))
    assert res.status_code == 200
    fresh = res.json()["access_token"]

    assert client.get("/api/account", headers=bearer(fresh)).status_code == 200
    assert client.get("/api/account", headers=bearer(phone)).status_code == 401
    assert client.get("/api/account", headers=bearer(laptop)).status_code == 401
    # the password is unchanged, so signing in again works
    assert login(client, PASSWORD).status_code == 200


def test_ended_session_is_anonymous_on_optional_auth_endpoints(client):
    """Endpoints usable signed out treat an ended session's token as
    anonymous rather than as the user."""
    from app.auth import get_optional_current_user

    old = register(client)
    client.post("/api/account/sign-out-other-sessions", headers=bearer(old))
    db = next(app.dependency_overrides[get_db]())
    from fastapi.security import HTTPAuthorizationCredentials

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=old)
    assert get_optional_current_user(creds, db) is None


def test_tokens_without_a_session_version_still_work_until_the_first_change(client):
    """Tokens issued before this change carry no `sv`; they count as 0, so
    deploying it signs nobody out."""
    register(client)
    user_id = client.get("/api/account", headers=bearer(login(client, PASSWORD).json()["access_token"])).json()["id"]
    legacy = jwt.encode(
        {"sub": str(user_id), "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        JWT_SECRET, algorithm=JWT_ALGORITHM,
    )
    assert decode_access_token_claims(legacy) == (user_id, 0)
    assert client.get("/api/account", headers=bearer(legacy)).status_code == 200

    client.post("/api/account/sign-out-other-sessions", headers=bearer(legacy))
    assert client.get("/api/account", headers=bearer(legacy)).status_code == 401


def _load_user(client, email="me@example.com"):
    from app.models import User

    db = next(app.dependency_overrides[get_db]())
    return db, db.query(User).filter(User.email == email).one()


def _bump_elsewhere(client, email="me@example.com"):
    """Another request's sign-out committing in between."""
    from app.models import User

    other = next(app.dependency_overrides[get_db]())
    user = other.query(User).filter(User.email == email).one()
    user.session_version += 1
    other.commit()
    version = user.session_version
    other.close()
    return version


def test_overlapping_sign_outs_cannot_both_succeed(client):
    """Two requests that loaded the same session version: the one that
    commits second must not write the same next version and keep a
    token; its session was already ended by the first."""
    from fastapi import HTTPException

    from app.models import User
    from app.routers.account import _end_other_sessions

    register(client)
    db, stale_user = _load_user(client)
    assert stale_user.session_version == 0
    winner_version = _bump_elsewhere(client)
    assert winner_version == 1

    with pytest.raises(HTTPException) as raised:
        _end_other_sessions(stale_user, db)
    assert raised.value.status_code == 401
    fresh = next(app.dependency_overrides[get_db]())
    assert fresh.query(User.session_version).filter(User.email == "me@example.com").scalar() == 1


def test_password_change_that_loses_the_race_changes_nothing(client):
    from fastapi import HTTPException

    from app.auth import hash_password
    from app.routers.account import _end_other_sessions

    register(client)
    db, stale_user = _load_user(client)
    _bump_elsewhere(client)
    with pytest.raises(HTTPException):
        _end_other_sessions(stale_user, db, new_password_hash=hash_password(NEW_PASSWORD))
    assert login(client, PASSWORD).status_code == 200
    assert login(client, NEW_PASSWORD).status_code == 401


def test_new_token_carries_the_version_this_request_set(client):
    """Not a re-read after commit, which could pick up a later request's
    version."""
    from app.routers.account import _end_other_sessions

    register(client)
    db, user = _load_user(client)
    token = _end_other_sessions(user, db).access_token
    _bump_elsewhere(client)  # a later request
    assert decode_access_token_claims(token)[1] == 1


def test_demo_accounts_cannot_change_password(client):
    res = client.post("/api/auth/demo")
    token = res.json()["access_token"]
    refused = change(client, token, current="anything")
    assert refused.status_code == 403
    assert "Demo" in refused.json()["detail"]


def test_both_endpoints_need_a_session(client):
    assert client.post("/api/account/password", json={"current_password": "x", "new_password": "y" * 8}).status_code in (401, 403)
    assert client.post("/api/account/sign-out-other-sessions").status_code in (401, 403)
