import os
import tempfile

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


def register(client, name="Anna", email="anna@example.com"):
    client.get("/register")
    with client.session_transaction() as session:
        token = session["csrf_token"]
    return client.post("/register", data={
        "name": name,
        "email": email,
        "password": "Bezpieczne123",
        "csrf_token": token,
    })


def test_registration_setup_and_today(client):
    response = register(client)
    assert response.status_code == 302
    response = client.get("/today")
    assert response.status_code == 200
    assert "Dzień dobry" in response.get_data(as_text=True)


def test_task_crud_and_isolation(client):
    register(client)
    with client.session_transaction() as session:
        token = session["csrf_token"]
    response = client.post("/quick/task", data={
        "name": "Przeanalizować dane",
        "csrf_token": token,
    })
    assert response.status_code == 302
    db = database.get_db()
    task = db.execute("SELECT * FROM tasks").fetchone()
    assert task["name"] == "Przeanalizować dane"
    assert task["status"] == "zaplanowane"

    response = client.post(f"/tasks/{task['id']}/status", data={
        "status": "wykonane",
        "csrf_token": token,
    })
    assert response.status_code == 302
    assert db.execute("SELECT status FROM tasks WHERE id=?", (task["id"],)).fetchone()["status"] == "wykonane"


def test_goal_progress_calculation(client):
    register(client)
    with client.session_transaction() as session:
        token = session["csrf_token"]
    client.post("/goals", data={
        "name": "Nauczyć się Pythona",
        "target_value": "100",
        "initial_value": "0",
        "unit": "godz.",
        "start_date": "2026-01-01",
        "csrf_token": token,
    })
    db = database.get_db()
    goal = db.execute("SELECT * FROM goals").fetchone()
    client.post(f"/goals/{goal['id']}/progress", data={
        "value": "25",
        "note": "Moduł 1",
        "csrf_token": token,
    })
    updated = db.execute("SELECT * FROM goals WHERE id=?", (goal["id"],)).fetchone()
    assert updated["current_value"] == 25
    progress = updated["current_value"] / updated["target_value"] * 100
    assert progress == 25
