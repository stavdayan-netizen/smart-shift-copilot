"""Security hardening from the OWASP Top 10:2025 audit (docs/security-audit/): SC-01 to SC-08.

Synthetic data only; the model is the scripted fake, so nothing leaves the machine.
"""
import dataclasses
import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import auth, config, security
from app.config import settings
from app.db import AuditLog, Conversation, Run, User
from app.main import app
from app.passwords import hash_secret, verify_secret
from app.tools import registry
from app.users import create_employee

COOKIE = auth.COOKIE_NAME
H = {"X-Requested-With": "shift-copilot"}


def _login_employee(client, db):
    name = f"Emp {secrets.token_hex(3)}"
    _, code = create_employee(db, name)
    client.cookies.clear()
    r = client.post("/api/login", json={"name": name, "code": code})
    assert r.status_code == 200, r.text
    return name


# --- SC-01: browser security headers -------------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["/", "/static/app.js", "/static/styles.css", "/health", "/api/me"])
def test_every_response_carries_the_security_headers(client, logged_in, path):
    r = client.get(path)
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "camera=()" in r.headers["permissions-policy"]
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "strict-transport-security" not in r.headers  # local runs are plain HTTP


def test_the_content_security_policy_is_strict():
    policy = {d.split(" ", 1)[0]: d.split(" ", 1)[1] for d in security.CSP.split("; ")}
    assert policy["default-src"] == "'self'" and policy["script-src"] == "'self'" and policy["style-src"] == "'self'"
    assert policy["object-src"] == "'none'" and policy["base-uri"] == "'none'"
    assert "unsafe-inline" not in security.CSP and "unsafe-eval" not in security.CSP and "*" not in security.CSP


def test_hsts_is_sent_in_production_only(client, monkeypatch):
    monkeypatch.setattr(security, "settings", dataclasses.replace(settings, environment="production"))
    assert "max-age=31536000" in client.get("/").headers["strict-transport-security"]


def test_blocked_requests_carry_the_headers_too():
    r = TestClient(app).post("/api/login", json={"name": "x", "code": "y"})  # no CSRF header: refused
    assert r.status_code == 403 and "default-src 'self'" in r.headers["content-security-policy"]


# --- SC-02: production configuration fails closed ------------------------------------------------------------------

def _environment(monkeypatch, **values):
    for name in ("APP_ENV", "DATABASE_URL", "MANAGER_PASSWORD", "APP_SECRET", "MODEL_PROVIDER", "CLOCK_OVERRIDE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MODEL_PROVIDER", "fake")
    for k, v in values.items():
        monkeypatch.setenv(k, v)


def test_an_unset_environment_with_a_server_database_refuses_to_start(monkeypatch):
    _environment(monkeypatch, DATABASE_URL="postgresql://svc:synthetic-pw@db.example.test/app")
    with pytest.raises(RuntimeError, match="APP_ENV is not set"):
        config.load_settings()


def test_an_unset_environment_with_the_local_sqlite_file_is_local(monkeypatch):
    _environment(monkeypatch)
    assert config.load_settings().environment == "local"


@pytest.mark.parametrize("name", ["prod", "Production", "dev", "test"])
def test_an_unknown_environment_name_is_refused(monkeypatch, name):
    _environment(monkeypatch, APP_ENV=name)
    with pytest.raises(RuntimeError, match="APP_ENV must be"):
        config.load_settings()


def test_a_stated_environment_with_a_server_database_starts(monkeypatch):
    _environment(monkeypatch, APP_ENV="production", DATABASE_URL="postgres://svc:synthetic-pw@db.example.test/app",
                 MANAGER_PASSWORD="synthetic-manager-password", APP_SECRET="s" * 40)
    s = config.load_settings()
    assert s.is_production and s.database_url.startswith("postgresql+psycopg://")


# --- SC-03: the public health check -------------------------------------------------------------------------------

def test_health_says_only_whether_it_is_healthy(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_a_degraded_health_check_keeps_the_cause_in_the_logs(client, monkeypatch, log_lines):
    monkeypatch.setattr("app.main.schema_status", lambda e: {"state": "pending", "current": None, "head": "x"})
    r = client.get("/health")
    assert r.status_code == 503 and r.json() == {"detail": {"status": "degraded"}}
    assert any("migrations pending" in p for e in log_lines.events("health_failed") for p in e["problems"])


# --- SC-05: password hashing -----------------------------------------------------------------------------------------

def test_new_hashes_use_the_stronger_work_factor_and_older_ones_still_verify():
    assert hash_secret("synthetic-secret").split("$")[3] == "5"
    old = hash_secret("synthetic-old", p=1)
    assert verify_secret("synthetic-old", old) and not verify_secret("synthetic-other", old)


# --- SC-06: sessions end for real -----------------------------------------------------------------------------------

def test_logout_kills_a_copied_session_cookie(client, logged_in):
    copied = client.cookies.get(COOKIE)
    assert client.get("/api/me").status_code == 200
    assert client.post("/api/logout", headers=H).status_code == 204
    client.cookies.clear()
    client.cookies.set(COOKIE, copied)
    assert client.get("/api/me").status_code == 401  # the copy is dead, not only this browser's cookie


def test_logout_signs_out_every_device_and_is_audited(client, db):
    name = _login_employee(client, db)
    other = client.cookies.get(COOKIE)  # the session on "device A"
    r = client.post("/api/login", json={"name": name, "code": "x"})  # a wrong code must not touch the session
    assert r.status_code == 401
    client.cookies.clear()
    client.cookies.set(COOKIE, other)
    assert client.post("/api/logout", headers=H).status_code == 204
    client.cookies.set(COOKIE, other)
    assert client.get("/api/me").status_code == 401
    user = db.scalar(select(User).where(User.name == name))
    row = db.scalar(select(AuditLog).where(AuditLog.action == "session.logout", AuditLog.entity_id == str(user.id)))
    assert row is not None and row.actor_id == user.id


def test_logout_without_a_valid_session_changes_nothing(client, logged_in, db):
    boss = db.scalar(select(User).where(User.name == "boss"))
    version = boss.token_version
    valid = client.cookies.get(COOKIE)
    for cookie in (None, "garbage", auth.make_token(boss.id, version + 5), auth.make_token(999999, 0)):
        client.cookies.clear()
        if cookie:
            client.cookies.set(COOKIE, cookie)
        assert client.post("/api/logout", headers=H).status_code == 204
    db.refresh(boss)
    assert boss.token_version == version
    client.cookies.clear()
    client.cookies.set(COOKIE, valid)
    assert client.get("/api/me").status_code == 200  # none of that signed the real session out


def test_a_stale_cookie_cannot_sign_out_a_newer_session(client, db):
    name = _login_employee(client, db)
    old = client.cookies.get(COOKIE)
    client.post("/api/logout", headers=H)
    user = db.scalar(select(User).where(User.name == name))
    db.refresh(user)
    other = TestClient(app, headers=H)
    other.cookies.set(COOKIE, old)
    assert other.post("/api/logout").status_code == 204  # the stale cookie logs out nothing
    db.refresh(user)
    fresh = TestClient(app, headers=H)
    fresh.cookies.set(COOKIE, auth.make_token(user.id, user.token_version))
    assert fresh.get("/api/me").status_code == 200


# --- focused authorization ----------------------------------------------------------------------------------------

MANAGER_ONLY = [("GET", "/api/conversations"), ("GET", "/api/stats"), ("GET", "/api/submissions"), ("POST", "/api/chat")]
EMPLOYEE_ONLY = [("GET", "/api/availability")]


@pytest.mark.parametrize("method,path", MANAGER_ONLY)
def test_an_employee_cannot_use_manager_routes(client, db, method, path):
    _login_employee(client, db)
    assert client.request(method, path, json={"message": "hi"} if method == "POST" else None).status_code == 403


@pytest.mark.parametrize("method,path", EMPLOYEE_ONLY)
def test_the_manager_cannot_use_employee_routes(client, logged_in, method, path):
    assert client.request(method, path).status_code == 403


@pytest.mark.parametrize("method,path", MANAGER_ONLY + EMPLOYEE_ONLY + [("GET", "/api/me"), ("GET", "/api/cycle")])
def test_no_session_means_401_on_every_protected_route(client, method, path):
    client.cookies.clear()
    assert client.request(method, path, json={"message": "hi"} if method == "POST" else None).status_code == 401


def test_another_managers_conversation_looks_nonexistent(client, logged_in, db):
    other = User(name=f"Boss {secrets.token_hex(3)}", access_role="manager", code_hash=hash_secret("synthetic-other-manager"))
    db.add(other)
    db.commit()
    conv = Conversation(user_id=other.id, title="private")
    db.add(conv)
    db.commit()
    assert client.get(f"/api/conversations/{conv.id}/messages").status_code == 404
    assert client.post("/api/chat", json={"conversation_id": conv.id, "message": "hi"}).status_code == 404


def test_the_cron_endpoint_needs_its_own_secret_not_a_session(client, logged_in):
    assert client.post("/internal/digest").status_code == 401
    assert client.post("/internal/digest", headers={"X-Cron-Secret": "wrong"}).status_code == 401


# --- SC-07: security events can be correlated without storing addresses --------------------------------------------

def test_failed_logins_and_blocked_requests_carry_a_client_reference_not_the_address(client, log_lines):
    client.cookies.clear()
    client.post("/api/login", json={"name": "nobody", "code": "wrong"})
    TestClient(app).post("/api/login", json={"name": "x", "code": "y"})  # blocked: no CSRF header
    failed = log_lines.events("auth_failed")[-1]
    blocked = log_lines.events("csrf_blocked")[-1]
    for event in (failed, blocked):
        assert len(event["client"]) == 12 and all(c in "0123456789abcdef" for c in event["client"])
    assert "testclient" not in log_lines.raw()  # the peer address of the test client never reaches the log


# --- SC-08: exception text stays out of tool results and stored runs -----------------------------------------------

def test_unexpected_tool_errors_do_not_return_their_message(db, monkeypatch):
    def boom(db, tool_input, user_id):
        raise ValueError("INSERT ... parameters=('synthetic-param-123',)")

    monkeypatch.setitem(registry.HANDLERS, "get_submission_status", boom)
    out = registry.execute("get_submission_status", {}, db)
    assert "synthetic-param-123" not in out and "ValueError" in out


def test_failed_runs_store_the_error_type_and_place_not_the_message(client, logged_in, fake, db, monkeypatch):
    def broken(**kwargs):
        raise RuntimeError("synthetic-secret-456")

    monkeypatch.setattr(fake, "stream", broken)
    r = client.post("/api/chat", json={"message": "hello"})
    assert r.status_code == 200 and "synthetic-secret-456" not in r.text
    run = db.scalars(select(Run).order_by(Run.id.desc())).first()
    db.refresh(run)
    assert run.status == "error" and run.error.startswith("RuntimeError:") and "synthetic-secret-456" not in run.error
