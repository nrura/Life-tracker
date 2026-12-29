import sqlite3

import pytest

import database
import app as app_module


@pytest.fixture()
def client(tmp_path):
    database.DATABASE = tmp_path / "test.db"
    app_module.app.config.update(TESTING=True, SECRET_KEY="test-secret")
    app_module.init_db()
    with app_module.app.test_client() as test_client:
        yield test_client


def start(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/setup")
    with client.session_transaction() as session:
        return session["csrf_token"], session["user_id"]


def test_first_visit_setup_and_skip(client):
    csrf_token, user_id = start(client)
    response = client.get("/setup")
    assert response.status_code == 200
    assert "Pomiń konfigurację" in response.get_data(as_text=True)

    response = client.post("/setup/skip", data={"csrf_token": csrf_token})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/today")
    assert client.get("/").headers["Location"].endswith("/today")

    db = database.get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    assert user["onboarded"] == 1
    assert user["email"] is None
    assert user["password_hash"] is None
    assert client.get("/today").status_code == 200


def test_setup_creates_goal_and_habit_without_credentials(client):
    csrf_token, user_id = start(client)
    response = client.post("/setup", data={
        "csrf_token": csrf_token,
        "category_name": "Malarstwo",
        "goal_name": "Przeczytać 12 książek",
        "habit_name": "Czytać codziennie",
    })
    assert response.status_code == 302
    db = database.get_db()
    category = db.execute(
        "SELECT id FROM categories WHERE user_id = ? AND name = ?",
        (user_id, "Malarstwo"),
    ).fetchone()
    goal = db.execute("SELECT * FROM goals WHERE user_id = ?", (user_id,)).fetchone()
    habit = db.execute("SELECT * FROM habits WHERE user_id = ?", (user_id,)).fetchone()
    assert goal["category_id"] == category["id"]
    assert habit["category_id"] == category["id"]
    assert client.get("/").headers["Location"].endswith("/today")


def test_task_crud_and_browser_profile_isolation(client):
    csrf_token, first_user_id = start(client)
    response = client.post("/quick/task", data={
        "name": "Przeanalizować dane",
        "csrf_token": csrf_token,
    })
    assert response.status_code == 302
    db = database.get_db()
    first_task = db.execute(
        "SELECT * FROM tasks WHERE user_id = ?", (first_user_id,)
    ).fetchone()
    assert first_task["name"] == "Przeanalizować dane"
    assert first_task["status"] == "zaplanowane"

    second_client = app_module.app.test_client()
    second_csrf, second_user_id = start(second_client)
    assert first_user_id != second_user_id
    second_client.post("/quick/task", data={
        "name": "Prywatne zadanie",
        "csrf_token": second_csrf,
    })
    assert db.execute(
        "SELECT COUNT(*) FROM tasks WHERE user_id = ?", (second_user_id,)
    ).fetchone()[0] == 1
    first_page = client.get("/today").get_data(as_text=True)
    assert "Prywatne zadanie" not in first_page

    response = client.post(
        f"/tasks/{db.execute('SELECT id FROM tasks WHERE user_id = ?', (second_user_id,)).fetchone()['id']}/status",
        data={"status": "wykonane", "csrf_token": csrf_token},
    )
    assert response.status_code == 404

    response = client.post(f"/tasks/{first_task['id']}/status", data={
        "status": "wykonane",
        "csrf_token": csrf_token,
    })
    assert response.status_code == 302
    assert db.execute(
        "SELECT status FROM tasks WHERE id = ?", (first_task["id"],)
    ).fetchone()["status"] == "wykonane"


def test_cross_profile_category_reference_is_rejected(client):
    csrf_token, first_user_id = start(client)
    second_client = app_module.app.test_client()
    _, second_user_id = start(second_client)
    foreign_category_id = database.get_db().execute(
        "SELECT id FROM categories WHERE user_id = ? LIMIT 1", (second_user_id,)
    ).fetchone()["id"]

    response = client.post("/goals", data={
        "csrf_token": csrf_token,
        "name": "Nieprawidłowy cel",
        "target_value": "10",
        "category_id": str(foreign_category_id),
    })
    assert response.status_code == 404
    assert database.get_db().execute(
        "SELECT COUNT(*) FROM goals WHERE user_id = ?", (first_user_id,)
    ).fetchone()[0] == 0


def test_browser_cookie_is_hardened_and_auth_routes_are_removed(client):
    response = client.get("/")
    cookie = response.headers["Set-Cookie"]
    assert "Secure" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert client.get("/login").status_code == 404
    assert client.get("/register").status_code == 404


def test_goal_progress_calculation(client):
    csrf_token, user_id = start(client)
    client.post("/goals", data={
        "name": "Nauczyć się Pythona",
        "target_value": "100",
        "initial_value": "0",
        "unit": "godz.",
        "start_date": "2026-01-01",
        "csrf_token": csrf_token,
    })
    db = database.get_db()
    goal = db.execute("SELECT * FROM goals WHERE user_id = ?", (user_id,)).fetchone()
    client.post(f"/goals/{goal['id']}/progress", data={
        "value": "25",
        "note": "Moduł 1",
        "csrf_token": csrf_token,
    })
    updated = db.execute("SELECT * FROM goals WHERE id = ?", (goal["id"],)).fetchone()
    assert updated["current_value"] == 25
    assert updated["current_value"] / updated["target_value"] * 100 == 25


def test_legacy_users_and_data_survive_nullable_credentials_migration(tmp_path):
    database.DATABASE = tmp_path / "legacy.db"
    with sqlite3.connect(database.DATABASE) as db:
        db.execute("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                onboarded INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("""
            CREATE TABLE notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE(user_id, date)
            )
        """)
        db.execute(
            "INSERT INTO users (name, email, password_hash, onboarded) VALUES (?, ?, ?, ?)",
            ("Anna", "anna@example.com", "stary-hash", 1),
        )
        db.execute(
            "INSERT INTO notes (user_id, date, content) VALUES (1, '2026-01-01', 'Zachowana notatka')"
        )
    database.init_db()
    db = database.get_db()
    user = db.execute("SELECT * FROM users WHERE id = 1").fetchone()
    assert user["name"] == "Anna"
    assert user["email"] == "anna@example.com"
    assert user["password_hash"] == "stary-hash"
    assert user["onboarded"] == 1
    note = db.execute("SELECT * FROM notes WHERE user_id = 1").fetchone()
    assert note["content"] == "Zachowana notatka"
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    db.execute("INSERT INTO users (name) VALUES (?)", ("Profil anonimowy",))
    db.commit()
    assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
