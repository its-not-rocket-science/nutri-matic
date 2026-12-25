"""API responses carry personal and health data: by default nothing may store
them. A route that sets its own Cache-Control keeps it."""

from fastapi.testclient import TestClient
from starlette.responses import JSONResponse

from app.main import app

client = TestClient(app, raise_server_exceptions=False)


def test_unauthenticated_and_missing_responses_are_no_store():
    for path in ("/api/account", "/api/recipes/1/comments", "/api/no-such-route"):
        res = client.get(path)
        assert res.status_code in (401, 403, 404), path
        assert res.headers["cache-control"] == "no-store", path


def test_successful_response_is_no_store():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"


def test_a_route_that_sets_its_own_cache_control_keeps_it():
    @app.get("/__test_cacheable")
    def cacheable():
        return JSONResponse({"ok": True}, headers={"Cache-Control": "public, max-age=60"})

    try:
        res = client.get("/__test_cacheable")
        assert res.headers["cache-control"] == "public, max-age=60"
    finally:
        app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/__test_cacheable"]
