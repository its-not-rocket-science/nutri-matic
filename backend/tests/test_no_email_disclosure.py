"""Security regression: no API response may carry another user's email address.

Recipe, collection and comment responses used to include `owner_email` /
`user_email`. Stock recipes are readable and commentable by every signed-in
account (including anonymous demo accounts), so a commenter's address
reached every user, and a shared recipe's owner address reached each
recipient. These tests check raw response bodies, not just parsed fields,
for every kind of caller: no token, an unrelated account, a demo account,
a share recipient and the resource owner.

The schema guard at the bottom fails if any response model outside the
explicitly authorised set (own account, recipe-share management, the
clinician/client workflow) grows a field with "email" in its name.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.demo_protection import reset_demo_rate_limits
from app.main import app
from app.models import Collection, CollectionRecipe, Food, Recipe, RecipeIngredient, User
from app.reference_patterns import AMINO_ACIDS

OWNER = "owner@example.com"
RECIPIENT = "recipient@example.com"
STRANGER = "stranger@example.com"
SYSTEM = "stock-recipes@nutrimatic.system"
EVERY_ADDRESS = (OWNER, RECIPIENT, STRANGER, SYSTEM)


@pytest.fixture
def client():
    reset_demo_rate_limits()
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

    db = TestSession()
    # the three foods demo_data.py seeds a demo account's diary from
    db.add_all(
        [
            Food(
                id=1, name="Chicken, broilers or fryers, breast, meat only, cooked, roasted",
                protein_g_per_100g=31, amino_acids=dict.fromkeys(AMINO_ACIDS, 20), data_type="sr_legacy_food",
            ),
            Food(
                id=2, name="Rice, white, long-grain, regular, cooked", protein_g_per_100g=2.7,
                amino_acids=dict.fromkeys(AMINO_ACIDS, 5), data_type="sr_legacy_food",
            ),
            Food(
                id=3, name="Lentils, mature seeds, cooked, boiled, without salt", protein_g_per_100g=9,
                amino_acids=dict.fromkeys(AMINO_ACIDS, 10), data_type="sr_legacy_food",
            ),
        ]
    )
    # a stock recipe and stock collection, owned by the system account as
    # stock_recipes/pipeline.py creates them
    system = User(email=SYSTEM, password_hash="!", is_system=True)
    db.add(system)
    db.flush()
    stock = Recipe(user_id=system.id, name="stock dish", servings=2, is_public=True)
    db.add(stock)
    db.flush()
    db.add(RecipeIngredient(recipe_id=stock.id, food_id=1, quantity_g=100))
    stock_collection = Collection(user_id=system.id, name="stock collection", is_public=True)
    db.add(stock_collection)
    db.flush()
    db.add(CollectionRecipe(collection_id=stock_collection.id, recipe_id=stock.id))
    db.commit()
    ids = {"stock_recipe": stock.id, "stock_collection": stock_collection.id}
    db.close()

    test_client = TestClient(app, raise_server_exceptions=False)
    test_client.ids = ids
    yield test_client
    app.dependency_overrides.clear()


def register(client, email):
    res = client.post("/api/auth/register", json={"email": email, "password": "password123"})
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def demo(client):
    res = client.post("/api/auth/demo")
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def assert_no_address(res, *, allowed=()):
    """The raw body carries no email address except those in `allowed`, and
    no owner/author email field at all."""
    body = res.text
    for address in EVERY_ADDRESS:
        if address not in allowed:
            assert address not in body, f"{address} leaked in {res.request.method} {res.request.url}"
    assert "owner_email" not in body
    assert "user_email" not in body


@pytest.fixture
def world(client):
    """Owner shares a private recipe with a recipient; owner, recipient and an
    unrelated user all comment on the stock recipe; owner and recipient
    comment on the shared recipe; owner files the shared recipe in a
    collection and the recipient files it in theirs."""
    owner = register(client, OWNER)
    recipient = register(client, RECIPIENT)
    stranger = register(client, STRANGER)
    stock_id = client.ids["stock_recipe"]

    res = client.post(
        "/api/recipes",
        json={"name": "private dish", "servings": 2, "ingredients": [{"food_id": 1, "quantity_g": 100}]},
        headers=owner,
    )
    assert res.status_code == 201
    shared_id = res.json()["id"]
    assert client.post(f"/api/recipes/{shared_id}/shares", json={"email": RECIPIENT}, headers=owner).status_code == 201

    for headers in (owner, recipient, stranger):
        assert client.post(f"/api/recipes/{stock_id}/comments", json={"body": "hi"}, headers=headers).status_code == 201
    for headers in (owner, recipient):
        assert client.post(f"/api/recipes/{shared_id}/comments", json={"body": "hi"}, headers=headers).status_code == 201

    collections = {}
    for name, headers in (("owner", owner), ("recipient", recipient)):
        res = client.post("/api/collections", json={"name": f"{name}'s"}, headers=headers)
        assert res.status_code == 201
        collections[name] = res.json()["id"]
        res = client.post(f"/api/collections/{collections[name]}/recipes", json={"recipe_id": shared_id}, headers=headers)
        assert res.status_code == 201
        assert_no_address(res)

    return {
        "owner": owner, "recipient": recipient, "stranger": stranger,
        "stock_id": stock_id, "shared_id": shared_id, "collections": collections,
    }


def read_endpoints(client, w, headers, collection_id=None):
    """Every GET that returns recipe, collection or comment objects."""
    paths = [
        "/api/recipes",
        "/api/recipes/shared-with-me",
        "/api/recipes/public",
        f"/api/recipes/{w['stock_id']}",
        f"/api/recipes/{w['stock_id']}/comments",
        f"/api/recipes/{w['shared_id']}",
        f"/api/recipes/{w['shared_id']}/comments",
        "/api/collections",
        f"/api/collections/{client.ids['stock_collection']}",
    ]
    if collection_id is not None:
        paths.append(f"/api/collections/{collection_id}")
    return [(p, client.get(p, headers=headers)) for p in paths]


def test_unauthenticated_callers_get_nothing(client, world):
    for path, res in read_endpoints(client, world, {}, world["collections"]["owner"]):
        assert res.status_code in (401, 403), path
        assert_no_address(res)


def test_unrelated_user_sees_no_address(client, world):
    for path, res in read_endpoints(client, world, world["stranger"]):
        # the private recipe stays hidden; everything else must be address-free
        if path.startswith(f"/api/recipes/{world['shared_id']}"):
            assert res.status_code == 404, path
        else:
            assert res.status_code == 200, path
        assert_no_address(res)


def test_demo_account_sees_no_address(client, world):
    headers = demo(client)
    for path, res in read_endpoints(client, world, headers):
        assert res.status_code in (200, 404), path
        assert_no_address(res)
    # commenting as a demo user returns no address either
    res = client.post(f"/api/recipes/{world['stock_id']}/comments", json={"body": "demo"}, headers=headers)
    assert res.status_code == 201
    assert_no_address(res)


def test_share_recipient_sees_no_owner_or_commenter_address(client, world):
    for path, res in read_endpoints(client, world, world["recipient"], world["collections"]["recipient"]):
        assert res.status_code == 200, path
        assert_no_address(res)


def test_owner_sees_no_other_users_address(client, world):
    for path, res in read_endpoints(client, world, world["owner"], world["collections"]["owner"]):
        assert res.status_code == 200, path
        assert_no_address(res)
    # copying the stock recipe, editing and listing comments still leak nothing
    res = client.post(f"/api/recipes/{world['stock_id']}/copy", headers=world["owner"])
    assert res.status_code == 201
    assert_no_address(res)
    res = client.patch(f"/api/recipes/{world['shared_id']}", json={"name": "renamed"}, headers=world["owner"])
    assert res.status_code == 200
    assert_no_address(res)


def test_comments_say_only_whose_are_yours(client, world):
    listed = client.get(f"/api/recipes/{world['stock_id']}/comments", headers=world["recipient"]).json()
    assert [c["is_own"] for c in listed] == [False, True, False]
    assert all(set(c) == {"id", "body", "created_at", "is_own"} for c in listed)


def test_authorised_email_workflows_still_work(client, world):
    # your own address, on your own account
    for path in ("/api/account", "/api/auth/me"):
        res = client.get(path, headers=world["owner"])
        assert res.status_code == 200
        assert res.json()["email"] == OWNER
    # the owner managing shares sees the addresses they shared with
    res = client.get(f"/api/recipes/{world['shared_id']}/shares", headers=world["owner"])
    assert res.status_code == 200
    assert [s["email"] for s in res.json()] == [RECIPIENT]
    # ...and nobody else can list them
    res = client.get(f"/api/recipes/{world['shared_id']}/shares", headers=world["recipient"])
    assert res.status_code == 404
    assert_no_address(res)


# Response models allowed to carry an email field, each for a workflow where
# the caller is entitled to the address: their own account, a recipe owner's
# list of who they shared with, and the two parties to a clinician link.
AUTHORISED_EMAIL_MODELS = {
    "UserOut",
    "RecipeShareOut",
    "ClinicianLinkOut",
    "ClinicianInvitePreviewOut",
    "ClinicianClientSummaryOut",
}
# Fields that hold the site's own published contact address, never a user's.
SITE_ADDRESS_FIELDS = {"corrections_email"}


def test_no_other_response_model_has_an_email_field():
    components = app.openapi()["components"]["schemas"]
    response_models = set()
    for path in app.openapi()["paths"].values():
        for op in path.values():
            for response in op.get("responses", {}).values():
                for media in response.get("content", {}).values():
                    stack = [media.get("schema", {})]
                    while stack:
                        node = stack.pop()
                        if isinstance(node, dict):
                            ref = node.get("$ref")
                            if ref:
                                name = ref.rsplit("/", 1)[-1]
                                if name not in response_models:
                                    response_models.add(name)
                                    stack.append(components[name])
                            stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
                        elif isinstance(node, list):
                            stack.extend(node)
    offenders = {
        name for name in response_models - AUTHORISED_EMAIL_MODELS
        if any(
            "email" in field.lower() and field not in SITE_ADDRESS_FIELDS
            for field in components[name].get("properties", {})
        )
    }
    assert offenders == set()
