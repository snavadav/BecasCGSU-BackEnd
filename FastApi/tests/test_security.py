"""Pruebas de regresión de seguridad (auditoría previa al pentest)."""
import uuid

from tests.conftest import CAMPUS_A, CAMPUS_B, make_scholarship, make_user


def _valid_scholarship(**overrides):
    body = {
        "title": "Beca nueva",
        "description": "Descripción",
        "university_center_id": CAMPUS_A,
        "application_start_date": "2026-01-01T00:00:00Z",
        "application_end_date": "2026-02-01T00:00:00Z",
        "status": "active",
    }
    body.update(overrides)
    return body


# --- Autenticación -----------------------------------------------------------

def test_login_error_is_generic_and_does_not_leak_exception(api, db):
    make_user(db, email="real@example.com")
    unknown = api.post("/login", json={"email": "nadie@example.com", "password": "x"})
    wrong = api.post("/login", json={"email": "real@example.com", "password": "mala"})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json() == {"detail": "Correo o contraseña incorrectos"}


def test_login_does_not_return_refresh_token(api, db):
    make_user(db, email="ok@example.com", password="Secreta123")
    r = api.post("/login", json={"email": "ok@example.com", "password": "Secreta123"})
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"]
    assert "refresh_token" not in body and "user" not in body


def test_login_rate_limit_per_account(api, db):
    make_user(db, email="victima@example.com")
    codes = [
        api.post("/login", json={"email": "victima@example.com", "password": f"p{i}"}).status_code
        for i in range(7)
    ]
    assert codes[:5] == [401] * 5
    assert codes[5] == 429


def test_login_rate_limit_per_ip_across_accounts(api, db):
    codes = [
        api.post("/login", json={"email": f"u{i}@example.com", "password": "x"}).status_code
        for i in range(25)
    ]
    assert 429 in codes


def test_successful_login_resets_account_counter(api, db):
    make_user(db, email="u@example.com", password="Secreta123")
    for _ in range(4):
        api.post("/login", json={"email": "u@example.com", "password": "mala"})
    assert api.post("/login", json={"email": "u@example.com", "password": "Secreta123"}).status_code == 200
    assert api.post("/login", json={"email": "u@example.com", "password": "mala"}).status_code == 401


def test_register_does_not_enumerate_existing_accounts(api, db):
    make_user(db, email="existe@example.com")
    new = api.post("/register", json={"email": "nuevo@example.com", "password": "Secreta123"})
    dup = api.post("/register", json={"email": "existe@example.com", "password": "Secreta123"})
    assert new.status_code == 200
    # Supabase falla para cuentas existentes, pero el mensaje no revela el motivo.
    assert "existe" not in dup.text.lower() and "registered" not in dup.text.lower()


def test_register_rejects_weak_password_and_bad_email(api, db):
    assert api.post("/register", json={"email": "a@example.com", "password": "123"}).status_code == 422
    assert api.post("/register", json={"email": "no-es-correo", "password": "Secreta123"}).status_code == 422


def test_logout_revokes_token(api, db):
    user = make_user(db)
    assert api.get("/me", headers=user["headers"]).status_code == 200
    assert api.post("/logout", headers=user["headers"]).status_code == 200
    assert api.get("/me", headers=user["headers"]).status_code == 401


def test_auth_uses_isolated_client_not_global(db, monkeypatch):
    """El login no debe alterar la sesión del cliente global compartido."""
    import main
    calls = []
    monkeypatch.setattr(main, "new_auth_client", lambda: calls.append(1) or main.supabase)
    from fastapi.testclient import TestClient
    make_user(db, email="iso@example.com", password="Secreta123")
    TestClient(main.app).post("/login", json={"email": "iso@example.com", "password": "Secreta123"})
    assert calls == [1]


def test_inactive_user_rejected(api, db):
    user = make_user(db, role="admin", is_active=False)
    assert api.get("/me", headers=user["headers"]).status_code == 403


def test_missing_or_invalid_token(api, db):
    assert api.get("/me").status_code in (401, 403)
    assert api.get("/me", headers={"Authorization": "Bearer basura"}).status_code == 401


# --- Autorización ------------------------------------------------------------

def test_student_cannot_use_admin_endpoints(api, db):
    student = make_user(db)
    assert api.get("/admin/users", headers=student["headers"]).status_code == 403
    assert api.post("/scholarships", json=_valid_scholarship(), headers=student["headers"]).status_code == 403
    assert api.get("/management/scholarships", headers=student["headers"]).status_code == 403


def test_reviewer_is_read_only(api, db):
    reviewer = make_user(db, role="reviewer", campus=CAMPUS_A)
    beca = make_scholarship(db)
    assert api.get("/management/scholarships", headers=reviewer["headers"]).status_code == 200
    assert api.put(f"/scholarships/{beca['id']}", json={"title": "x"}, headers=reviewer["headers"]).status_code == 403
    assert api.delete(f"/scholarships/{beca['id']}", headers=reviewer["headers"]).status_code == 403


def test_campus_admin_cannot_touch_other_campus(api, db):
    sub = make_user(db, role="campus_admin", campus=CAMPUS_A)
    other = make_scholarship(db, campus=CAMPUS_B)
    assert api.post("/scholarships", json=_valid_scholarship(university_center_id=CAMPUS_B), headers=sub["headers"]).status_code == 403
    assert api.put(f"/scholarships/{other['id']}", json={"title": "x"}, headers=sub["headers"]).status_code == 403
    assert api.delete(f"/scholarships/{other['id']}", headers=sub["headers"]).status_code == 403
    own = make_scholarship(db, campus=CAMPUS_A)
    # Tampoco puede "mover" una beca propia a otro campus.
    r = api.put(f"/scholarships/{own['id']}", json={"university_center_id": CAMPUS_B}, headers=sub["headers"])
    assert r.status_code == 403


def test_campus_admin_management_list_scoped(api, db):
    sub = make_user(db, role="campus_admin", campus=CAMPUS_A)
    make_scholarship(db, campus=CAMPUS_A, title="mia")
    make_scholarship(db, campus=CAMPUS_B, title="ajena")
    titles = {s["title"] for s in api.get("/management/scholarships", headers=sub["headers"]).json()}
    assert titles == {"mia"}


def test_campus_admin_cannot_manage_users(api, db):
    sub = make_user(db, role="campus_admin", campus=CAMPUS_A)
    body = {"email": "x@example.com", "password": "Secreta123", "role": "admin", "full_name": "X Y"}
    assert api.post("/admin/users", json=body, headers=sub["headers"]).status_code == 403
    assert api.put(f"/admin/users/{sub['id']}", json={"role": "admin"}, headers=sub["headers"]).status_code == 403


def test_admin_cannot_deactivate_global_admin_or_delete_self(api, db):
    admin = make_user(db, role="admin")
    other_admin = make_user(db, role="admin")
    assert api.put(f"/admin/users/{other_admin['id']}", json={"is_active": False}, headers=admin["headers"]).status_code == 403
    assert api.delete(f"/admin/users/{admin['id']}", headers=admin["headers"]).status_code == 400


def test_admin_user_id_must_be_uuid(api, db):
    admin = make_user(db, role="admin")
    assert api.delete("/admin/users/../../etc", headers=admin["headers"]).status_code in (404, 422)
    assert api.put("/admin/users/no-uuid", json={"role": "reviewer"}, headers=admin["headers"]).status_code == 422
    body = {"email": "x@example.com", "password": "Secreta123", "role": "reviewer", "campus": "no-uuid", "full_name": "X Y"}
    assert api.post("/admin/users", json=body, headers=admin["headers"]).status_code == 422


# --- Exposición de datos -----------------------------------------------------

def test_public_list_hides_drafts_and_archived(api, db):
    make_scholarship(db, status="active", title="abierta")
    make_scholarship(db, status="closed", title="cerrada")
    make_scholarship(db, status="draft", title="borrador")
    make_scholarship(db, status="archived", title="archivada")
    titles = {s["title"] for s in api.get("/scholarships").json()["items"]}
    assert titles == {"abierta", "cerrada"}
    assert api.get("/scholarships?status=draft").status_code == 422


def test_chatbot_detail_hides_drafts(api, db):
    draft = make_scholarship(db, status="draft", title="secreta")
    r = api.post("/chatbot/select", json={"node_id": f"beca_detail:{draft['id']}"})
    assert r.status_code == 404
    assert "secreta" not in r.text
    assert api.post("/chatbot/select", json={"node_id": "beca_detail:' or 1=1--"}).status_code == 404


def test_ranking_hides_drafts(api, db):
    make_scholarship(db, status="draft", title="secreta")
    make_scholarship(db, status="active", title="publica")
    body = api.get("/analytics/scholarships/ranking").json()
    titles = {s["title"] for s in body["most_viewed"] + body["least_viewed"]}
    assert titles == {"publica"}


def test_recent_activity_hides_drafts(api, db):
    draft = make_scholarship(db, status="draft", title="secreta")
    public = make_scholarship(db, status="active", title="publica")
    db.tables["scholarship_activity_log"] = [
        {"id": "1", "action": "created", "scholarship_id": draft["id"], "scholarship_title": "secreta",
         "university_center_id": CAMPUS_A, "created_at": "2026-01-02", "actor_id": "x"},
        {"id": "2", "action": "created", "scholarship_id": public["id"], "scholarship_title": "publica",
         "university_center_id": CAMPUS_A, "created_at": "2026-01-01", "actor_id": "x"},
    ]
    r = api.get("/analytics/recent-activity")
    assert "secreta" not in r.text and "publica" in r.text
    assert "actor_id" not in r.text


def test_click_uses_server_title_and_rejects_unknown(api, db):
    beca = make_scholarship(db, title="Titulo real")
    r = api.post(f"/analytics/scholarships/{beca['id']}/click", json={"title": "<script>x</script>"})
    assert r.status_code == 200
    assert db.tables["scholarship_clicks"][-1]["scholarship_title"] == "Titulo real"
    assert api.post(f"/analytics/scholarships/{uuid.uuid4()}/click", json={"title": "x"}).status_code == 404
    draft = make_scholarship(db, status="draft")
    assert api.post(f"/analytics/scholarships/{draft['id']}/click", json={"title": "x"}).status_code == 404


# --- Validación de entradas --------------------------------------------------

def test_scholarship_url_rejects_javascript_scheme(api, db):
    admin = make_user(db, role="admin")
    for bad in ("javascript:alert(1)", "data:text/html,<script>", "JaVaScRiPt:alert(1)", "vbscript:x"):
        r = api.post("/scholarships", json=_valid_scholarship(url=bad), headers=admin["headers"])
        assert r.status_code == 422, bad
    ok = api.post("/scholarships", json=_valid_scholarship(url="https://udg.mx/becas"), headers=admin["headers"])
    assert ok.status_code == 200
    bare = api.post("/scholarships", json=_valid_scholarship(url="www.udg.mx"), headers=admin["headers"])
    assert bare.status_code == 200


def test_scholarship_rejects_bad_uuid_and_oversized_fields(api, db):
    admin = make_user(db, role="admin")
    assert api.post("/scholarships", json=_valid_scholarship(university_center_id="1 or 1=1"), headers=admin["headers"]).status_code == 422
    assert api.post("/scholarships", json=_valid_scholarship(title="x" * 1000), headers=admin["headers"]).status_code == 422
    assert api.post("/scholarships", json=_valid_scholarship(monto=-5), headers=admin["headers"]).status_code == 422
    assert api.put("/scholarships/no-uuid", json={"title": "x"}, headers=admin["headers"]).status_code == 422


def test_scholarship_mass_assignment_ignored(api, db):
    admin = make_user(db, role="admin")
    r = api.post("/scholarships", json=_valid_scholarship(id="00000000-0000-0000-0000-000000000000", created_at="1999-01-01"),
                 headers=admin["headers"])
    assert r.status_code == 200
    inserted = [c for c in db.calls if c[0] == "scholarships" and c[1] == "insert"][-1][2]
    assert "id" not in inserted and "created_at" not in inserted


def test_search_strips_postgrest_operators(api, db):
    api.get("/scholarships", params={"search": 'x),status.eq.draft,title.ilike.*("'})
    expr = db.or_expressions[-1]
    assert expr.count(",") == 1  # solo la coma propia del OR de título/descripción
    assert "(" not in expr and ")" not in expr and '"' not in expr and "*" not in expr


def test_public_filters_require_uuid(api, db):
    assert api.get("/scholarships?university_center_id=abc").status_code == 422
    assert api.get("/analytics/scholarships/ranking?university_center_id=abc").status_code == 422


def test_chatbot_message_length_limited(api, db):
    assert api.post("/chatbot/message", json={"message": "a" * 5000}).status_code == 422


# --- Configuración / cabeceras -----------------------------------------------

def test_security_headers_present(api, db):
    r = api.get("/")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in r.headers["Content-Security-Policy"]
    assert "max-age" in r.headers["Strict-Transport-Security"]


def test_cors_only_allows_configured_origin(api, db):
    ok = api.options("/scholarships", headers={"Origin": "https://frontend.example", "Access-Control-Request-Method": "GET"})
    evil = api.options("/scholarships", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "https://frontend.example"
    assert "access-control-allow-origin" not in evil.headers
    assert ok.headers.get("access-control-allow-credentials") is None


def test_duplicate_repository_routes_not_mounted(db):
    import sys
    import main  # noqa: F401
    assert "repositories.scholarships_repository" not in sys.modules


def test_errors_do_not_leak_internals(api, db, monkeypatch):
    import routers.scholarships as s

    class Boom:
        def table(self, *_):
            raise RuntimeError("password=supersecret host=db.internal")
    monkeypatch.setattr(s, "supabase", Boom())
    r = api.get("/scholarships")
    assert r.status_code == 500 and "supersecret" not in r.text and "db.internal" not in r.text


# --- IP real del cliente (límite de intentos detrás de proxy) ---------------

def _req(peer, headers=None):
    from types import SimpleNamespace
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers={k.lower(): v for k, v in (headers or {}).items()})


def test_client_ip_ignores_spoofed_headers_without_trusted_proxy(monkeypatch):
    from core import config, rate_limit
    monkeypatch.setattr(config, "RUNNING_ON_VERCEL", False)
    monkeypatch.setattr(config, "CLIENT_IP_HEADER", "")
    spoof = {"X-Vercel-Forwarded-For": "1.1.1.1", "X-Real-IP": "2.2.2.2", "X-Forwarded-For": "3.3.3.3"}
    assert rate_limit.client_ip(_req("203.0.113.9", spoof)) == "203.0.113.9"


def test_client_ip_behind_nginx_uses_header_only_from_trusted_proxy(monkeypatch):
    from core import config, rate_limit
    monkeypatch.setattr(config, "RUNNING_ON_VERCEL", False)
    monkeypatch.setattr(config, "CLIENT_IP_HEADER", "x-real-ip")
    monkeypatch.setattr(config, "TRUSTED_PROXIES", {"127.0.0.1", "::1"})
    assert rate_limit.client_ip(_req("127.0.0.1", {"X-Real-IP": "198.51.100.7"})) == "198.51.100.7"
    # Conexión directa (sin pasar por Nginx): no se confía en la cabecera.
    assert rate_limit.client_ip(_req("203.0.113.9", {"X-Real-IP": "198.51.100.7"})) == "203.0.113.9"


def test_client_ip_on_vercel(monkeypatch):
    from core import config, rate_limit
    monkeypatch.setattr(config, "RUNNING_ON_VERCEL", True)
    assert rate_limit.client_ip(_req("10.0.0.1", {"X-Vercel-Forwarded-For": "198.51.100.8"})) == "198.51.100.8"


def test_login_limit_is_per_client_behind_proxy(api, db, monkeypatch):
    from core import config
    monkeypatch.setattr(config, "RUNNING_ON_VERCEL", False)
    monkeypatch.setattr(config, "CLIENT_IP_HEADER", "x-real-ip")
    monkeypatch.setattr(config, "TRUSTED_PROXIES", {"testclient"})
    for i in range(25):
        api.post("/login", json={"email": f"a{i}@example.com", "password": "x"}, headers={"X-Real-IP": "198.51.100.1"})
    # Otro usuario detrás del mismo proxy no queda bloqueado.
    r = api.post("/login", json={"email": "otro@example.com", "password": "x"}, headers={"X-Real-IP": "198.51.100.2"})
    assert r.status_code == 401


def test_login_with_non_email_gets_generic_401(api, db):
    # La pantalla de login pide "Código"; un valor que no es correo no debe dar 422.
    r = api.post("/login", json={"email": "217471988", "password": "x"})
    assert r.status_code == 401
    assert r.json() == {"detail": "Correo o contraseña incorrectos"}


def test_visit_count_uses_service_client(api, db, monkeypatch):
    import routers.analytics as a

    class NoAnon:
        def table(self, *_):
            raise RuntimeError("permission denied for table page_views")
    monkeypatch.setattr(a, "supabase", NoAnon())
    db.tables["page_views"] = [{"id": "1"}, {"id": "2"}]
    r = api.get("/analytics/visits")
    assert r.status_code == 200 and r.json()["total_visits"] == 2


def test_activity_log_records_actor_and_changed_fields(api, db):
    admin = make_user(db, role="admin")
    beca = make_scholarship(db)
    r = api.put(f"/scholarships/{beca['id']}", json={"title": "Nuevo", "monto": 100}, headers=admin["headers"])
    assert r.status_code == 200
    logs = [c for c in db.calls if c[0] == "scholarship_activity_log" and c[1] == "insert"]
    assert len(logs) == 1
    assert logs[0][2]["actor_id"] == admin["id"]
    assert logs[0][2]["changed_fields"] == ["monto", "title"]
