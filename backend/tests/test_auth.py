from bson import ObjectId
from flask import g, jsonify
from pymongo.errors import DuplicateKeyError, PyMongoError
from werkzeug.security import generate_password_hash
import pytest

from app.auth import issue_token, require_auth
from app.db import get_collection
from app.repositories.users import users


def seed_user(app, username="alice", password="correct-horse", admin=False):
    with app.app_context():
        return users.create({
            "username": username,
            "password_hash": generate_password_hash(password, method="pbkdf2:sha256"),
            "admin": admin,
        })


def test_login_succeeds_with_correct_credentials(app, client):
    seed_user(app, username="alice", password="correct-horse")

    response = client.post("/api/v1/login", json={"username": "alice", "password": "correct-horse"})

    assert response.status_code == 200
    assert isinstance(response.get_json()["token"], str)


def test_login_rejects_wrong_password(app, client):
    seed_user(app, username="alice", password="correct-horse")

    response = client.post("/api/v1/login", json={"username": "alice", "password": "wrong"})

    assert response.status_code == 401
    assert response.get_json() == {"error": "Invalid username or password"}


def test_login_rejects_unknown_username(client):
    response = client.post("/api/v1/login", json={"username": "nobody", "password": "whatever"})

    assert response.status_code == 401
    assert response.get_json() == {"error": "Invalid username or password"}


def test_login_invalid_json_returns_400(client):
    response = client.post("/api/v1/login", data="not json", content_type="application/json")

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid JSON"}


@pytest.mark.parametrize("body", [
    {"password": "whatever"},
    {"username": "alice"},
    {"username": "alice", "password": 123},
])
def test_login_validation_returns_400(client, body):
    response = client.post("/api/v1/login", json=body)

    assert response.status_code == 400
    assert "error" in response.get_json()


def test_login_database_error_returns_500(client, monkeypatch):
    def fail(*args, **kwargs):
        raise PyMongoError("database is down")

    monkeypatch.setattr(users, "find_by_username", fail)

    response = client.post("/api/v1/login", json={"username": "alice", "password": "whatever"})

    assert response.status_code == 500
    assert response.get_json() == {"error": "Unexpected server error"}


def _protected_view():
    return jsonify({"user_id": g.user["id"]})


def test_require_auth_accepts_valid_token(app, client):
    app.add_url_rule("/__protected", "protected", require_auth(_protected_view), methods=["GET"])
    user = seed_user(app)

    with app.app_context():
        token = issue_token(app, user["id"])

    response = client.get("/__protected", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.get_json() == {"user_id": user["id"]}


def test_require_auth_rejects_missing_header(app, client):
    app.add_url_rule("/__protected", "protected", require_auth(_protected_view), methods=["GET"])

    response = client.get("/__protected")

    assert response.status_code == 401


def test_require_auth_rejects_malformed_token(app, client):
    app.add_url_rule("/__protected", "protected", require_auth(_protected_view), methods=["GET"])

    response = client.get("/__protected", headers={"Authorization": "Bearer not-a-real-token"})

    assert response.status_code == 401


def test_require_auth_rejects_token_for_deleted_user(app, client):
    app.add_url_rule("/__protected", "protected", require_auth(_protected_view), methods=["GET"])
    user = seed_user(app)

    with app.app_context():
        token = issue_token(app, user["id"])
        get_collection("users").delete_one({"_id": ObjectId(user["id"])})

    response = client.get("/__protected", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


def _auth_header(app, user):
    with app.app_context():
        return {"Authorization": f"Bearer {issue_token(app, user['id'])}"}


def _stored_hash(app, user):
    with app.app_context():
        return get_collection("users").find_one({"_id": ObjectId(user["id"])})["password_hash"]


def test_change_password_succeeds_and_new_password_logs_in(app, client):
    user = seed_user(app, username="alice", password="correct-horse")

    response = client.post(
        "/api/v1/change-password",
        json={"old_password": "correct-horse", "new_password": "battery-staple"},
        headers=_auth_header(app, user),
    )

    assert response.status_code == 200
    assert response.get_json() == {"message": "Password changed"}
    assert _stored_hash(app, user).startswith("pbkdf2:sha256")

    new_login = client.post("/api/v1/login", json={"username": "alice", "password": "battery-staple"})
    old_login = client.post("/api/v1/login", json={"username": "alice", "password": "correct-horse"})
    assert new_login.status_code == 200
    assert old_login.status_code == 401


def test_change_password_wrong_old_password_changes_nothing(app, client):
    user = seed_user(app, username="alice", password="correct-horse")
    hash_before = _stored_hash(app, user)

    response = client.post(
        "/api/v1/change-password",
        json={"old_password": "wrong", "new_password": "battery-staple"},
        headers=_auth_header(app, user),
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "old_password is incorrect"}
    assert _stored_hash(app, user) == hash_before
    login = client.post("/api/v1/login", json={"username": "alice", "password": "correct-horse"})
    assert login.status_code == 200


def test_change_password_requires_auth(client):
    response = client.post(
        "/api/v1/change-password",
        json={"old_password": "correct-horse", "new_password": "battery-staple"},
    )

    assert response.status_code == 401


def test_change_password_invalid_json_returns_400(app, client):
    user = seed_user(app)

    response = client.post(
        "/api/v1/change-password", data="not json", content_type="application/json",
        headers=_auth_header(app, user),
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid JSON"}


@pytest.mark.parametrize("body", [
    {"new_password": "battery-staple"},
    {"old_password": "correct-horse"},
    {"old_password": "correct-horse", "new_password": ""},
    {"old_password": "correct-horse", "new_password": 123},
])
def test_change_password_validation_returns_400(app, client, body):
    user = seed_user(app)
    hash_before = _stored_hash(app, user)

    response = client.post("/api/v1/change-password", json=body, headers=_auth_header(app, user))

    assert response.status_code == 400
    assert response.get_json() == {"error": "old_password and new_password are required"}
    assert _stored_hash(app, user) == hash_before


def test_change_password_database_error_returns_500(app, client, monkeypatch):
    user = seed_user(app)

    def fail(*args, **kwargs):
        raise PyMongoError("database is down")

    monkeypatch.setattr(users, "set_password_hash", fail)

    response = client.post(
        "/api/v1/change-password",
        json={"old_password": "correct-horse", "new_password": "battery-staple"},
        headers=_auth_header(app, user),
    )

    assert response.status_code == 500
    assert response.get_json() == {"error": "Unexpected server error"}


def test_admin_reset_password_succeeds_and_new_password_logs_in(app, client):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)
    target = seed_user(app, username="bob", password="old-pass")

    response = client.post(
        "/api/v1/admin/reset-password",
        json={"username": "bob", "new_password": "new-pass"},
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 200
    assert response.get_json() == {"message": "Password reset"}
    assert _stored_hash(app, target).startswith("pbkdf2:sha256")

    new_login = client.post("/api/v1/login", json={"username": "bob", "password": "new-pass"})
    old_login = client.post("/api/v1/login", json={"username": "bob", "password": "old-pass"})
    assert new_login.status_code == 200
    assert old_login.status_code == 401


def test_admin_reset_password_non_admin_returns_403(app, client):
    caller = seed_user(app, username="alice", password="correct-horse")
    target = seed_user(app, username="bob", password="old-pass")
    hash_before = _stored_hash(app, target)

    response = client.post(
        "/api/v1/admin/reset-password",
        json={"username": "bob", "new_password": "new-pass"},
        headers=_auth_header(app, caller),
    )

    assert response.status_code == 403
    assert response.get_json() == {"error": "Admin access required"}
    assert _stored_hash(app, target) == hash_before


def test_admin_reset_password_requires_auth(client):
    response = client.post(
        "/api/v1/admin/reset-password",
        json={"username": "bob", "new_password": "new-pass"},
    )

    assert response.status_code == 401


def test_admin_reset_password_unknown_user_returns_404(app, client):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)

    response = client.post(
        "/api/v1/admin/reset-password",
        json={"username": "nobody", "new_password": "new-pass"},
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 404
    assert response.get_json() == {"error": "User not found"}


def test_admin_reset_password_invalid_json_returns_400(app, client):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)

    response = client.post(
        "/api/v1/admin/reset-password", data="not json", content_type="application/json",
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid JSON"}


@pytest.mark.parametrize("body", [
    {"new_password": "new-pass"},
    {"username": "bob"},
    {"username": "", "new_password": "new-pass"},
    {"username": "bob", "new_password": ""},
    {"username": "bob", "new_password": 123},
])
def test_admin_reset_password_validation_returns_400(app, client, body):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)
    target = seed_user(app, username="bob", password="old-pass")
    hash_before = _stored_hash(app, target)

    response = client.post("/api/v1/admin/reset-password", json=body, headers=_auth_header(app, admin))

    assert response.status_code == 400
    assert response.get_json() == {"error": "username and new_password are required"}
    assert _stored_hash(app, target) == hash_before


def test_admin_reset_password_database_error_returns_500(app, client, monkeypatch):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)
    seed_user(app, username="bob", password="old-pass")

    def fail(*args, **kwargs):
        raise PyMongoError("database is down")

    monkeypatch.setattr(users, "set_password_hash", fail)

    response = client.post(
        "/api/v1/admin/reset-password",
        json={"username": "bob", "new_password": "new-pass"},
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 500
    assert response.get_json() == {"error": "Unexpected server error"}


def test_me_returns_current_user(app, client):
    user = seed_user(app, username="alice")

    response = client.get("/api/v1/me", headers=_auth_header(app, user))

    assert response.status_code == 200
    assert response.get_json() == {"user": {"id": user["id"], "username": "alice", "admin": False}}


def test_me_returns_admin_status(app, client):
    admin = seed_user(app, username="admin", admin=True)

    response = client.get("/api/v1/me", headers=_auth_header(app, admin))

    assert response.get_json()["user"]["admin"] is True


def test_me_never_returns_password_hash(app, client):
    user = seed_user(app)

    body = client.get("/api/v1/me", headers=_auth_header(app, user)).get_json()

    assert "password_hash" not in body["user"]


@pytest.mark.parametrize("headers", [
    {},
    {"Authorization": "Bearer not-a-real-token"},
    {"Authorization": "Token abc"},
])
def test_me_invalid_token_returns_401(client, headers):
    response = client.get("/api/v1/me", headers=headers)

    assert response.status_code == 401
    assert response.get_json() == {"error": "Missing or invalid Authorization header"}


def test_me_token_for_deleted_user_returns_401(app, client):
    user = seed_user(app)
    headers = _auth_header(app, user)
    with app.app_context():
        get_collection("users").delete_one({"_id": ObjectId(user["id"])})

    response = client.get("/api/v1/me", headers=headers)

    assert response.status_code == 401
    assert response.get_json() == {"error": "Missing or invalid Authorization header"}


def _stored_user(app, username):
    with app.app_context():
        return get_collection("users").find_one({"username": username})


def test_admin_create_user_succeeds_and_new_user_logs_in(app, client):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)

    response = client.post(
        "/api/v1/admin/users",
        json={"username": "jdoe", "password": "Tr0wel-Sprout-42", "admin": False},
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 201
    body = response.get_json()["user"]
    assert body["username"] == "jdoe"
    assert body["admin"] is False
    stored = _stored_user(app, "jdoe")
    assert stored["password_hash"].startswith("pbkdf2:sha256")
    assert stored["settings"] == {
        "temperature_unit": "°C",
        "alerts_enabled": True,
        "email_alerts_enabled": False,
        "notification_email": None,
    }
    login = client.post("/api/v1/login", json={"username": "jdoe", "password": "Tr0wel-Sprout-42"})
    assert login.status_code == 200


def test_admin_create_user_can_grant_admin(app, client):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)

    response = client.post(
        "/api/v1/admin/users",
        json={"username": "boss", "password": "pw", "admin": True},
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 201
    assert _stored_user(app, "boss")["admin"] is True


def test_admin_create_user_rejects_duplicate_username(app, client):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)
    seed_user(app, username="jdoe", password="old-pass")

    response = client.post(
        "/api/v1/admin/users",
        json={"username": "jdoe", "password": "new-pass"},
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 409
    assert response.get_json() == {"error": "Username already exists"}
    with app.app_context():
        assert get_collection("users").count_documents({"username": "jdoe"}) == 1


def test_admin_create_user_non_admin_returns_403(app, client):
    caller = seed_user(app, username="alice", password="correct-horse")

    response = client.post(
        "/api/v1/admin/users",
        json={"username": "jdoe", "password": "pw"},
        headers=_auth_header(app, caller),
    )

    assert response.status_code == 403
    assert response.get_json() == {"error": "Admin access required"}
    assert _stored_user(app, "jdoe") is None


def test_admin_create_user_requires_auth(app, client):
    response = client.post("/api/v1/admin/users", json={"username": "jdoe", "password": "pw"})

    assert response.status_code == 401
    assert _stored_user(app, "jdoe") is None


@pytest.mark.parametrize("body, error", [
    ({"password": "pw"}, "username and password are required"),
    ({"username": "jdoe"}, "username and password are required"),
    ({"username": "   ", "password": "pw"}, "username and password are required"),
    ({"username": "jdoe", "password": ""}, "username and password are required"),
    ({"username": "jdoe", "password": "pw", "admin": "yes"}, "admin must be a boolean"),
])
def test_admin_create_user_validation_returns_400(app, client, body, error):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)

    response = client.post("/api/v1/admin/users", json=body, headers=_auth_header(app, admin))

    assert response.status_code == 400
    assert response.get_json() == {"error": error}
    assert _stored_user(app, "jdoe") is None


def test_admin_create_user_database_error_returns_500(app, client, monkeypatch):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)

    def fail(*args, **kwargs):
        raise PyMongoError("database is down")

    monkeypatch.setattr(users, "create_user", fail)

    response = client.post(
        "/api/v1/admin/users",
        json={"username": "jdoe", "password": "pw"},
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 500
    assert response.get_json() == {"error": "Unexpected server error"}


def test_admin_create_user_lowercases_username(app, client):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)

    response = client.post(
        "/api/v1/admin/users",
        json={"username": "  JDoe ", "password": "pw"},
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 201
    assert response.get_json()["user"]["username"] == "jdoe"
    assert _stored_user(app, "jdoe") is not None
    login = client.post("/api/v1/login", json={"username": "jdoe", "password": "pw"})
    assert login.status_code == 200


def test_admin_create_user_rejects_duplicate_with_different_case(app, client):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)
    seed_user(app, username="jdoe", password="old-pass")

    response = client.post(
        "/api/v1/admin/users",
        json={"username": "JDOE", "password": "pw"},
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 409
    assert response.get_json() == {"error": "Username already exists"}


def test_admin_create_user_database_duplicate_key_returns_409(app, client, monkeypatch):
    admin = seed_user(app, username="admin", password="admin-pass", admin=True)

    def fail(*args, **kwargs):
        raise DuplicateKeyError("E11000 duplicate key error")

    monkeypatch.setattr(users, "create_user", fail)

    response = client.post(
        "/api/v1/admin/users",
        json={"username": "jdoe", "password": "pw"},
        headers=_auth_header(app, admin),
    )

    assert response.status_code == 409
    assert response.get_json() == {"error": "Username already exists"}
