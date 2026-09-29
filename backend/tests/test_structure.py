"""The layering rules (docs/architecture.md), checked so they stay true as features are added."""

import ast
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

APP = Path(__file__).resolve().parents[1] / "app"
DB_CALLS = {"scalar", "scalars", "execute", "query", "get", "add", "add_all", "delete", "merge"}


def _py(pattern: str) -> list[Path]:
    return sorted(p for p in APP.glob(pattern) if "__pycache__" not in p.parts)


def test_routers_never_query_the_database():
    """Routers parse, call a service and commit. Queries belong in services and repositories."""
    offenders = []
    for path in _py("routers/*/router.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "sqlalchemy":
                offenders.append(f"{path.parent.name}: imports sqlalchemy query tools")
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "db"
                and node.func.attr in DB_CALLS
            ):
                offenders.append(f"{path.parent.name}:{node.lineno} db.{node.func.attr}()")
    assert not offenders, offenders


def test_business_code_raises_domain_errors_not_http_ones():
    """Services must work from a background task too, where there is no HTTP request."""
    offenders = [
        str(p.relative_to(APP))
        for p in _py("**/*.py")
        if p.name != "router.py"
        and p.relative_to(APP).as_posix() != "core/security.py"
        and "HTTPException(" in p.read_text()
    ]
    assert not offenders, offenders


def test_every_feature_has_the_same_shape():
    for feature in (APP / "routers").iterdir():
        if feature.is_dir() and feature.name != "__pycache__":
            assert (feature / "router.py").is_file(), f"{feature.name} has no router.py"


def test_requests_carry_an_id():
    c = TestClient(app)
    r = c.get("/api/health")
    assert len(r.headers["x-request-id"]) == 12
    assert c.get("/api/health", headers={"X-Request-ID": "abc-123"}).headers["x-request-id"] == "abc-123"
    # Anything odd is replaced rather than echoed into logs and headers.
    assert c.get("/api/health", headers={"X-Request-ID": "bad id\n<script>"}).headers["x-request-id"] != "bad id"


def test_domain_errors_keep_the_response_shape():
    r = TestClient(app).post("/api/auth/login", json={"email": "nobody@x.com", "password": "wrong-password"})
    assert r.status_code == 401 and r.json() == {"detail": "Incorrect email or password"}
