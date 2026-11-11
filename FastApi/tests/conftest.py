import os
import sys
import uuid

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# Sin credenciales reales: los clientes se sustituyen por dobles en memoria.
# Se fijan vacías (no se borran) para que load_dotenv() no lea el .env local.
for var in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_KEY"):
    os.environ[var] = ""
os.environ["CORS_ORIGINS"] = "https://frontend.example"

from fastapi.testclient import TestClient  # noqa: E402

from tests.fake_supabase import FakeClient, FakeDB  # noqa: E402

CAMPUS_A = str(uuid.uuid4())
CAMPUS_B = str(uuid.uuid4())

MODULES = (
    "core.database", "core.security", "main", "routers.scholarships",
    "routers.admin", "routers.analytics", "chatbot.service",
)


@pytest.fixture
def db(monkeypatch):
    import importlib
    import core.database  # noqa: F401  (asegura que el módulo esté cargado)
    import main

    fake_db = FakeDB()
    client = FakeClient(fake_db)
    for name in MODULES:
        module = importlib.import_module(name)
        for attr in ("supabase", "supabase_admin"):
            if hasattr(module, attr):
                monkeypatch.setattr(module, attr, client)
    monkeypatch.setattr(main, "new_auth_client", lambda: client)
    for limiter in (main.login_ip_limiter, main.login_account_limiter, main.register_limiter):
        limiter.clear()

    fake_db.tables["university_centers"] = [
        {"id": CAMPUS_A, "name": "Centro A", "acronym": "CA"},
        {"id": CAMPUS_B, "name": "Centro B", "acronym": "CB"},
    ]
    fake_db.tables["profiles"] = []
    fake_db.tables["scholarships"] = []
    return fake_db


@pytest.fixture
def api(db):
    import main
    return TestClient(main.app)


def make_user(db, role="student", campus=None, is_active=True, email=None, password="Secreta123"):
    uid = str(uuid.uuid4())
    email = email or f"{uid[:8]}@example.com"
    db.users[email] = {"id": uid, "password": password}
    db.tables["profiles"].append({
        "id": uid, "email": email, "full_name": "Usuario", "role": role,
        "campus": campus, "is_active": is_active,
    })
    token = f"tok-{uid}"
    db.tokens[token] = uid
    return {"id": uid, "email": email, "headers": {"Authorization": f"Bearer {token}"}, "token": token}


def make_scholarship(db, status="active", campus=CAMPUS_A, title="Beca", **extra):
    sid = str(uuid.uuid4())
    row = {
        "id": sid, "title": title, "description": "desc", "status": status,
        "university_center_id": campus, "created_at": "2026-01-01T00:00:00", **extra,
    }
    db.tables["scholarships"].append(row)
    return row
