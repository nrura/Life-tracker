# Testy Flask/Test Client sprawdzają routing, SQLite, walidację i formularze.
# json odczytuje dane wykresu; re wyszukuje osadzony JSON; sqlite3 tworzy
# starą bazę do testu migracji. date/timedelta przygotowują przewidywalne daty,
# pytest dostarcza fixture, a app_module/database to testowane moduły projektu.
import json
import re
import sqlite3
from datetime import date, timedelta

import pytest

import app as app_module
import database


@pytest.fixture()
def client(tmp_path):
    """Tworzy klienta Flask z izolowaną bazą tymczasową dla jednego testu.

    tmp_path jest fixture pytest wskazującym unikalny katalog testu. Konfiguracja
    TESTING włącza tryb testowy Flask, init_db tworzy tabele, a yield udostępnia
    klienta HTTP; po zakończeniu pytest zamyka jego kontekst.

    Argumenty: tmp_path — tymczasowy katalog pytest.
    Zwraca: klienta testowego udostępnionego przez fixture.
    """
    # Podmiana ścieżki nie dotyka pliku bazy używanego przy zwykłym uruchomieniu.
    database.DATABASE = tmp_path / "test.db"
    app_module.app.config.update(TESTING=True, SECRET_KEY="test-secret")
    app_module.init_db()
    with app_module.app.test_client() as test_client:
        yield test_client


def start(client):
    """Otwiera stronę początkową i zwraca token CSRF oraz ID anonimowego profilu.

    Test Client zachowuje cookie między żądaniami. session_transaction daje
    kontrolowany dostęp do podpisanej sesji, by testy mogły wysłać token POST.

    Argumenty: client — klient Flask z fixture.
    Zwraca: parę (token CSRF, ID profilu).
    """
    # GET / powinien utworzyć profil przed przekierowaniem do strony Dzisiaj.
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/today")
    with client.session_transaction() as session:
        return session["csrf_token"], session["user_id"]


def test_anonymous_profiles_open_today_and_are_isolated(client):
    """Sprawdza tworzenie anonimowej sesji, cookie oraz izolację przeglądarek.

    Dwa Flask Test Clienty symulują niezależne przeglądarki. Pierwszy zapisuje
    zadanie, a drugi nie może go odczytać ani użyć tras dawnego logowania.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; niepowodzenie dowolnej asercji oznacza błąd testu.
    """
    csrf_token, first_user_id = start(client)
    assert client.get("/today").status_code == 200
    cookie = client.get("/").headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Secure" in cookie
    assert client.get("/setup").status_code == 404
    assert client.get("/login").status_code == 404
    assert client.get("/register").status_code == 404
    today_page = client.get("/today").get_data(as_text=True)
    assert today_page.count("<nav") == 1
    assert all(name in today_page for name in ("Dzisiaj", "Kalendarz", "Cele i nawyki", "Statystyki"))

    # Mutujący endpoint wymaga CSRF tokenu i tworzy dane w profilu pierwszego klienta.
    first_task = client.post("/quick/task", data={
        "csrf_token": csrf_token, "name": "Prywatne zadanie", "priority": "2"
    })
    assert first_task.status_code == 302
    other_client = app_module.app.test_client()
    _, second_user_id = start(other_client)
    assert first_user_id != second_user_id
    assert "Prywatne zadanie" not in other_client.get("/today").get_data(as_text=True)


def test_today_task_create_edit_complete_delete_and_deadline(client):
    """Testuje pełny cykl zadania: utworzenie, odczyt, edycję, status i usunięcie.

    Pobranie kategorii przez SELECT sprawdza relację użytkownik-kategoria;
    kolejne żądania POST przechodzą przez routing i walidację aplikacji.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; sprawdza statusy HTTP i zapisane wartości w bazie.
    """
    csrf_token, user_id = start(client)
    db = database.get_db()
    # Parametry ? przekazują user_id i nazwę oddzielnie od zapytania SQL.
    category_id = db.execute(
        "SELECT id FROM categories WHERE user_id = ? AND name = ?",
        (user_id, "Nauka"),
    ).fetchone()["id"]
    due_date = (date.today() + timedelta(days=2)).isoformat()
    response = client.post("/quick/task", data={
        "csrf_token": csrf_token,
        "name": "Powtórzyć materiał",
        "category_id": str(category_id),
        "priority": "1",
        "time": "09:30",
        "due_date": due_date,
    })
    assert response.status_code == 302
    task = db.execute(
        "SELECT * FROM tasks WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert task["priority"] == 1
    assert task["category_id"] == category_id
    page = client.get("/today").get_data(as_text=True)
    assert "Powtórzyć materiał" in page
    assert due_date in page
    assert "pozostałe zadania" in page

    response = client.post(f"/tasks/{task['id']}/edit", data={
        "csrf_token": csrf_token,
        "name": "Powtórzyć rozdział",
        "category_id": str(category_id),
        "priority": "3",
        "date": date.today().isoformat(),
        "recurrence": "none",
    })
    assert response.status_code == 302
    updated = db.execute("SELECT * FROM tasks WHERE id = ?", (task["id"],)).fetchone()
    assert updated["name"] == "Powtórzyć rozdział"
    assert updated["priority"] == 3

    client.post(f"/tasks/{task['id']}/status", data={
        "csrf_token": csrf_token, "status": "wykonane",
    })
    assert db.execute(
        "SELECT status FROM tasks WHERE id = ?", (task["id"],)
    ).fetchone()["status"] == "wykonane"
    assert "wykonane zadania" in client.get("/today").get_data(as_text=True)
    client.post(f"/tasks/{task['id']}/delete", data={"csrf_token": csrf_token})
    assert db.execute("SELECT * FROM tasks WHERE id = ?", (task["id"],)).fetchone() is None


def test_weekly_and_daily_occurrences_keep_independent_status(client):
    """Sprawdza generowanie dni cyklu i niezależny status każdego wystąpienia.

    POST tworzy dwa zadania cykliczne, a tasks_for_range rozwija je w daty.
    Zmiana jednego dnia powinna zapisać osobny rekord task_occurrences.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; asercje porównują daty i statusy wystąpień.
    """
    csrf_token, user_id = start(client)
    db = database.get_db()
    monday = date(2026, 2, 2)
    client.post("/planner", data={
        "csrf_token": csrf_token,
        "date": monday.isoformat(),
        "name": "Trening",
        "priority": "2",
        "recurrence": "weekly",
        "recurrence_days": ["1", "3"],
    })
    client.post("/planner", data={
        "csrf_token": csrf_token,
        "date": monday.isoformat(),
        "name": "Codzienne czytanie",
        "priority": "1",
        "recurrence": "daily",
    })
    events = app_module.tasks_for_range(
        db, user_id, monday, monday + timedelta(days=6)
    )
    workout_days = [event["date"] for event in events if event["name"] == "Trening"]
    reading_days = [event["date"] for event in events if event["name"] == "Codzienne czytanie"]
    assert workout_days == ["2026-02-02", "2026-02-04"]
    assert len(reading_days) == 7

    workout_id = db.execute(
        "SELECT id FROM tasks WHERE user_id = ? AND name = 'Trening'", (user_id,)
    ).fetchone()["id"]
    client.post(f"/tasks/{workout_id}/status", data={
        "csrf_token": csrf_token,
        "status": "wykonane",
        "occurrence_date": "2026-02-04",
    })
    assert db.execute(
        "SELECT status FROM task_occurrences WHERE task_id = ? AND date = ?",
        (workout_id, "2026-02-04"),
    ).fetchone()["status"] == "wykonane"
    events = app_module.tasks_for_range(
        db, user_id, monday, monday + timedelta(days=6)
    )
    assert next(event for event in events if event["name"] == "Trening" and event["date"] == "2026-02-02")["status"] == "zaplanowane"
    assert next(event for event in events if event["name"] == "Trening" and event["date"] == "2026-02-04")["status"] == "wykonane"

    calendar = client.get("/calendar?month=2026-02").get_data(as_text=True)
    assert "Trening" in calendar
    assert "Codzienne czytanie" in calendar
    assert client.get("/planner?date=2026-02-04").status_code == 200


def test_custom_categories_are_added_without_duplicates(client):
    """Potwierdza dodanie kategorii i odrzucanie duplikatów bez względu na case.

    Zapytanie COUNT(*) weryfikuje liczbę rekordów w SQLite, a widok HTML
    potwierdza, że kategoria jest przekazywana do formularza celów.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; asercje wykrywają duplikaty lub brak kategorii w widoku.
    """
    csrf_token, user_id = start(client)
    response = client.post("/categories", data={
        "csrf_token": csrf_token, "name": "Ogród"
    })
    assert response.status_code == 302
    client.post("/categories", data={"csrf_token": csrf_token, "name": "ogród"})
    db = database.get_db()
    assert db.execute(
        "SELECT COUNT(*) FROM categories WHERE user_id = ? AND name = 'Ogród'",
        (user_id,),
    ).fetchone()[0] == 1
    assert "Ogród" in client.get("/goals").get_data(as_text=True)
    assert "Cele i nawyki" in client.get("/goals").get_data(as_text=True)


def test_universal_goal_habit_forms_progress_and_history(client):
    """Sprawdza tworzenie celu i nawyku, zapis postępu oraz cofnięcie logu.

    Odczyty SQL potwierdzają, że formularze zapisały wartości w odpowiednich
    tabelach i że current_value odpowiada historii realizacji.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; asercje sprawdzają rekordy celu, nawyku i logu.
    """
    csrf_token, user_id = start(client)
    goal_response = client.post("/goals", data={
        "csrf_token": csrf_token,
        "kind": "goal",
        "name": "Przeczytać książki",
        "target_value": "12",
        "unit": "książek",
        "period_days": "90",
    })
    habit_response = client.post("/goals", data={
        "csrf_token": csrf_token,
        "kind": "habit",
        "name": "Czytać codziennie",
    })
    assert goal_response.status_code == 302
    assert habit_response.status_code == 302
    db = database.get_db()
    goal = db.execute(
        "SELECT * FROM goals WHERE user_id = ?", (user_id,)
    ).fetchone()
    habit = db.execute(
        "SELECT * FROM habits WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert goal["target_value"] == 12
    assert goal["unit"] == "książek"
    assert goal["end_date"] == (date.today() + timedelta(days=90)).isoformat()

    client.post(f"/goals/{goal['id']}/progress", data={
        "csrf_token": csrf_token, "value": "3", "note": "Trzy rozdziały"
    })
    assert db.execute(
        "SELECT current_value FROM goals WHERE id = ?", (goal["id"],)
    ).fetchone()["current_value"] == 3

    client.post(f"/habits/{habit['id']}/log", data={
        "csrf_token": csrf_token, "value": "1"
    })
    page = client.get("/goals").get_data(as_text=True)
    assert "Czytać codziennie" in page
    assert date.today().isoformat() in page
    client.post(f"/habits/{habit['id']}/log", data={
        "csrf_token": csrf_token, "value": "0"
    })
    assert db.execute(
        "SELECT COUNT(*) FROM habit_logs WHERE habit_id = ?", (habit["id"],)
    ).fetchone()[0] == 0


def test_statistics_filter_and_three_database_charts(client):
    """Weryfikuje filtrowanie okresu, agregaty i dane trzech wykresów.

    Test tworzy zadanie, cel i nawyk, a następnie sprawdza, że GET statystyk
    zwraca canvas oraz prawidłowy JSON wygenerowany w szablonie.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; asercje sprawdzają odpowiedź oraz strukturę danych wykresów.
    """
    csrf_token, user_id = start(client)
    db = database.get_db()
    category_id = db.execute(
        "SELECT id FROM categories WHERE user_id = ? AND name = 'Czytanie'",
        (user_id,),
    ).fetchone()["id"]
    client.post("/quick/task", data={
        "csrf_token": csrf_token,
        "name": "Przeczytać rozdział",
        "category_id": str(category_id),
        "priority": "2",
    })
    task_id = db.execute(
        "SELECT id FROM tasks WHERE user_id = ?", (user_id,)
    ).fetchone()["id"]
    client.post(f"/tasks/{task_id}/status", data={
        "csrf_token": csrf_token, "status": "wykonane"
    })
    client.post("/goals", data={
        "csrf_token": csrf_token, "name": "Czytać książki",
        "target_value": "10", "unit": "książek",
    })
    client.post("/goals", data={
        "csrf_token": csrf_token, "kind": "habit", "name": "Czytać codziennie"
    })
    habit_id = db.execute(
        "SELECT id FROM habits WHERE user_id = ?", (user_id,)
    ).fetchone()["id"]
    client.post(f"/habits/{habit_id}/log", data={
        "csrf_token": csrf_token, "value": "1"
    })

    response = client.get("/statistics?period=year")
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'id="categoryChart"' in page
    assert 'id="goalChart"' in page
    assert 'id="habitChart"' in page
    assert "Przeczytać rozdział" not in page
    assert "Czytanie" in page
    # Regex wycina zawartość elementu JSON; json.loads odtwarza obiekt do asercji.
    habit_data = re.search(
        r'<script id="chartHabitData" type="application/json">(.*?)</script>', page
    )
    assert habit_data is not None
    assert json.loads(habit_data.group(1))["labels"] == ["Czytać codziennie"]
    assert page.count("<canvas") == 3
    for period in ("week", "month", "year"):
        assert client.get(f"/statistics?period={period}").status_code == 200


def test_task_and_goal_data_are_isolated_between_profiles(client):
    """Upewnia się, że drugi profil nie może usuwać cudzych zadań ani celów.

    Dla rekordów właściciela drugi klient wysyła poprawny token CSRF, ale
    sprawdzenie własności powinno nadal zwrócić 404 i zachować dane.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; asercje potwierdzają brak dostępu do danych innego profilu.
    """
    csrf_token, first_user_id = start(client)
    client.post("/quick/task", data={
        "csrf_token": csrf_token, "name": "Moje zadanie", "priority": "2"
    })
    client.post("/goals", data={
        "csrf_token": csrf_token, "name": "Mój cel", "target_value": "5"
    })
    second_client = app_module.app.test_client()
    _, second_user_id = start(second_client)
    db = database.get_db()
    task_id = db.execute(
        "SELECT id FROM tasks WHERE user_id = ?", (first_user_id,)
    ).fetchone()["id"]
    goal_id = db.execute(
        "SELECT id FROM goals WHERE user_id = ?", (first_user_id,)
    ).fetchone()["id"]
    with second_client.session_transaction() as session:
        token = session["csrf_token"]
    response = second_client.post(f"/tasks/{task_id}/delete", data={
        "csrf_token": token,
    })
    assert response.status_code == 404
    response = second_client.post(f"/goals/{goal_id}/archive", data={
        "csrf_token": token,
    })
    assert response.status_code == 404
    assert db.execute(
        "SELECT COUNT(*) FROM tasks WHERE user_id = ?", (first_user_id,)
    ).fetchone()[0] == 1
    assert db.execute(
        "SELECT archived FROM goals WHERE id = ?", (goal_id,)
    ).fetchone()["archived"] == 0
    assert first_user_id != second_user_id


def test_daily_note_is_saved_for_selected_day(client):
    """Sprawdza POST notatki dla wybranej daty i odczyt z tabeli notes.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; asercja porównuje treść przechowaną w SQLite.
    """
    csrf_token, user_id = start(client)
    selected_day = "2026-02-04"
    response = client.post("/notes/save", data={
        "csrf_token": csrf_token,
        "date": selected_day,
        "content": "Przygotować notatki na zajęcia",
    })
    assert response.status_code == 302
    note = database.get_db().execute(
        "SELECT content FROM notes WHERE user_id = ? AND date = ?",
        (user_id, selected_day),
    ).fetchone()
    assert note["content"] == "Przygotować notatki na zajęcia"


def test_goal_period_end_dates_and_progress_entry_crud(client):
    """Testuje koniec miesiąca kalendarzowego oraz CRUD wpisu postępu celu.

    Dodanie, edycja i usunięcie wpisu sprawdzają także ponowne przeliczenie sumy
    current_value, zamiast polegania na nieaktualnym liczniku.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; asercje kontrolują datę końcową i agregat postępu.
    """
    csrf_token, user_id = start(client)
    db = database.get_db()
    response = client.post("/goals", data={
        "csrf_token": csrf_token,
        "name": "Przeżyć styczeń",
        "target_value": "10",
        "unit": "dni",
        "start_date": "2026-01-31",
        "period": "month",
    })
    assert response.status_code == 302
    goal = db.execute(
        "SELECT * FROM goals WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert goal["start_date"] == "2026-01-31"
    assert goal["end_date"] == "2026-02-28"

    client.post(f"/goals/{goal['id']}/progress", data={
        "csrf_token": csrf_token,
        "entry_date": "2026-02-01",
        "value": "4",
        "description": "Pierwszy wpis",
    })
    entry = db.execute(
        "SELECT * FROM goal_entries WHERE goal_id = ?", (goal["id"],)
    ).fetchone()
    assert entry["note"] == "Pierwszy wpis"
    client.post(f"/goal_entries/{entry['id']}/edit", data={
        "csrf_token": csrf_token,
        "entry_date": "2026-02-02",
        "value": "6",
        "note": "Poprawiony wpis",
    })
    assert db.execute(
        "SELECT current_value FROM goals WHERE id = ?", (goal["id"],)
    ).fetchone()["current_value"] == 6
    client.post(f"/goal_entries/{entry['id']}/delete", data={
        "csrf_token": csrf_token,
    })
    assert db.execute(
        "SELECT COUNT(*) FROM goal_entries WHERE goal_id = ?", (goal["id"],)
    ).fetchone()[0] == 0
    assert db.execute(
        "SELECT current_value FROM goals WHERE id = ?", (goal["id"],)
    ).fetchone()["current_value"] == 0


def test_task_without_time_and_selected_planner_date(client):
    """Sprawdza, że pusta godzina zostaje NULL i planer zachowuje wybrany dzień.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; asercje sprawdzają rekord oraz wyrenderowany planer.
    """
    csrf_token, user_id = start(client)
    response = client.post("/planner", data={
        "csrf_token": csrf_token,
        "date": "2026-03-10",
        "name": "Zadanie bez godziny",
        "priority": "2",
        "time": "",
        "recurrence": "none",
    })
    assert response.status_code == 302
    task = database.get_db().execute(
        "SELECT * FROM tasks WHERE user_id = ?", (user_id,)
    ).fetchone()
    assert task["date"] == "2026-03-10"
    assert task["time"] is None
    page = client.get("/planner?date=2026-03-10").get_data(as_text=True)
    assert "Bez określonej godziny" in page


def test_category_specific_goal_entries(client):
    """Sprawdza dodatkowe pola wpisów czytelniczych i finansowych.

    Argumenty: client — klient Flask przygotowany przez fixture.
    Zwraca: None; asercje sprawdzają wartości w tabeli goal_entries.
    """
    csrf_token, user_id = start(client)
    db = database.get_db()
    reading_category = db.execute(
        "SELECT id FROM categories WHERE user_id = ? AND name = 'Czytanie'",
        (user_id,),
    ).fetchone()["id"]
    client.post("/goals", data={
        "csrf_token": csrf_token,
        "name": "Rok książek",
        "category_id": str(reading_category),
        "target_value": "12",
        "unit": "książek",
        "period": "year",
    })
    goal = db.execute(
        "SELECT * FROM goals WHERE user_id = ?", (user_id,)
    ).fetchone()
    client.post(f"/goals/{goal['id']}/progress", data={
        "csrf_token": csrf_token,
        "value": "1",
        "title": "Mały księże",
        "genre": "Klasyka",
        "author": "Antoine de Saint-Exupéry",
    })
    entry = db.execute(
        "SELECT * FROM goal_entries WHERE goal_id = ?", (goal["id"],)
    ).fetchone()
    assert entry["title"] == "Mały księże"
    assert entry["genre"] == "Klasyka"
    assert entry["author"] == "Antoine de Saint-Exupéry"

    finance_category = db.execute(
        "SELECT id FROM categories WHERE user_id = ? AND name = 'Finanse'",
        (user_id,),
    ).fetchone()["id"]
    client.post("/goals", data={
        "csrf_token": csrf_token,
        "name": "Fundusz bezpieczeństwa",
        "category_id": str(finance_category),
        "target_value": "1000",
        "unit": "zł",
        "period": "month",
    })
    finance_goal = db.execute(
        "SELECT * FROM goals WHERE name = 'Fundusz bezpieczeństwa'",
        ()
    ).fetchone()
    client.post(f"/goals/{finance_goal['id']}/progress", data={
        "csrf_token": csrf_token,
        "value": "250",
        "savings_type": "IKE",
        "description": "Wpłata miesięczna",
    })
    finance_entry = db.execute(
        "SELECT * FROM goal_entries WHERE goal_id = ?", (finance_goal["id"],)
    ).fetchone()
    assert finance_entry["value"] == 250
    assert finance_entry["savings_type"] == "IKE"


def test_legacy_users_and_data_survive_sqlite_migration(tmp_path):
    """Potwierdza, że migracja dawnego schematu logowania zachowuje rekordy.

    Test tworzy bazę w formacie historycznym, uruchamia init_db(), a następnie
    odczytuje profile i notatki. PRAGMA foreign_key_check kontroluje relacje po
    przebudowie tabeli users.

    Argumenty: tmp_path — tymczasowy katalog pytest.
    Zwraca: None; asercje potwierdzają zachowanie danych i spójność kluczy obcych.
    """
    database.DATABASE = tmp_path / "legacy.db"
    # Osobne połączenie tworzy uproszczony schemat sprzed przejścia na anonimy.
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
    note = db.execute("SELECT * FROM notes WHERE user_id = 1").fetchone()
    assert note["content"] == "Zachowana notatka"
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
