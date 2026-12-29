# Ten plik łączy konfigurację Flask, routing HTTP, walidację, logikę biznesową
# i przekazywanie danych do szablonów. Każdy route odpowiada na adres URL.
# math sprawdza poprawność liczb, os pobiera ustawienia środowiska, a secrets
# tworzy losowe tokeny kryptograficzne. calendar.monthrange ustala liczbę dni
# w miesiącu, a datetime udostępnia daty, godziny i ich przesuwanie.
# Flask dostarcza aplikację, błędy HTTP, komunikaty, przekierowania, szablony,
# obiekt żądania, sesję i generator bezpiecznych adresów endpointów.
import math
import os
import secrets
from calendar import monthrange
from datetime import date, datetime, timedelta
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

# Własny moduł database udostępnia połączenie SQLite i inicjalizację schematu.
from database import get_db, init_db


# Obiekt Flask wiąże poniższe funkcje-route z przychodzącymi żądaniami HTTP.
app = Flask(__name__)
# Klucz podpisuje cookie sesyjne. W produkcji można podać go przez środowisko;
# gdy go brakuje, aplikacja tworzy i trwale przechowuje losowy klucz w SQLite.
app.config["SECRET_KEY"] = os.environ.get("LIFETRACK_SECRET_KEY")
# Przeglądarka nie udostępnia cookie JavaScriptowi (HttpOnly), a SameSite=Lax
# ogranicza wysyłanie go w żądaniach zewnętrznych. Secure wymusza HTTPS;
# można wyłączyć tylko jawnie przez zmienną środowiskową, np. przy lokalnym HTTP.
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("LIFETRACK_COOKIE_SECURE", "1") != "0"
# Przygotowanie bazy przed obsługą żądań tworzy brakujące tabele i migracje.
init_db()
if not app.config["SECRET_KEY"]:
    db = get_db()
    try:
        # INSERT OR IGNORE zachowuje już zapisany sekret, a ? wiąże dane jako
        # wartości SQL (nie fragment zapytania), co chroni przed SQL injection.
        db.execute(
            "INSERT OR IGNORE INTO app_secrets (name, value) VALUES (?, ?)",
            ("session_signing", secrets.token_hex(32)),
        )
        # Zmiana musi zostać zatwierdzona, aby pozostała po zamknięciu połączenia.
        db.commit()
        # Odczytujemy sekret już z bazy; kilka uruchomień nie tworzy różnych
        # kluczy, które unieważniałyby wcześniej wydane cookie.
        app.config["SECRET_KEY"] = db.execute(
            "SELECT value FROM app_secrets WHERE name = ?", ("session_signing",)
        ).fetchone()["value"]
    finally:
        # finally zamyka połączenie zarówno przy sukcesie, jak i przy wyjątku.
        db.close()


# Wbudowane kategorie startowe: każda krotka zawiera nazwę, kolor i ikonę.
# Są kopiowane osobno do profilu użytkownika przez seed_categories().
DEFAULT_CATEGORIES = [
    ("Zdrowie", "#A89F91", "bi-heart-pulse"),
    ("Aktywność fizyczna", "#7A9B76", "bi-bicycle"),
    ("Nawodnienie", "#70A7B8", "bi-droplet"),
    ("Nauka", "#8A7AA8", "bi-book"),
    ("Praca", "#7F8EA0", "bi-briefcase"),
    ("Finanse", "#B59B66", "bi-wallet2"),
    ("Rozwój osobisty", "#9A806F", "bi-stars"),
    ("Czytanie", "#8B7C9E", "bi-book-open"),
    ("Dom", "#A6A66B", "bi-house"),
    ("Zwierzęta", "#A67F72", "bi-heart"),
    ("Sprawy codzienne", "#8F9A72", "bi-check2-circle"),
    ("Relacje", "#B68A8A", "bi-people"),
]


# Dekorator @app.before_request rejestruje funkcję jako wspólny hak Flask:
# uruchamia się ona przed wybranym endpointem, bez osobnego adresu URL.
@app.before_request
def initialize_browser_profile() -> None:
    """Odnajduje lub tworzy anonimowy profil i sprawdza token CSRF.

    Flask uruchamia funkcję przed każdym endpointem. Podpisana sesja wskazuje
    właściciela danych; nowa przeglądarka dostaje osobny profil i domyślne
    kategorie. Dla POST wymagany jest token formularza zgodny z sesją, inaczej
    odpowiedź to HTTP 400. Wartość zwrotna nie jest używana przez Flask.

    Argumenty: brak; dane wejściowe pochodzą z request i session Flask.
    Zwraca: None; przy nieprawidłowym CSRF abort(400) kończy obsługę żądania.
    """
    db = get_db()
    user = None
    # Profil wynika z podpisanej sesji, nigdy z identyfikatora przesłanego formularzem.
    if "user_id" in session:
        user = db.execute(
            "SELECT id, name FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
    if user is None:
        # Użytkownik mógł mieć usunięty rekord albo nie mieć jeszcze sesji.
        # Czyścimy wartości nieaktualne i utworzymy nowy, odizolowany profil.
        session.clear()
        user_id = db.execute(
            "INSERT INTO users (name) VALUES (?)", ("Anonimowy użytkownik",)
        ).lastrowid
        # Kaskada przygotowawcza tworzy dane początkowe dla tego profilu.
        seed_categories(db, user_id)
        db.execute("INSERT INTO settings (user_id) VALUES (?)", (user_id,))
        db.commit()
        session["user_id"] = user_id
        session["user_name"] = "Anonimowy użytkownik"
    else:
        session["user_name"] = user["name"]
    # Token pozostaje taki sam przez sesję; ukryte pola formularzy wysyłają go
    # z POST, co pozwala odrzucić żądania podszywające się pod użytkownika.
    session.setdefault("csrf_token", secrets.token_hex(32))
    if request.method == "POST" and request.form.get("csrf_token") != session["csrf_token"]:
        abort(400)


# @app.context_processor rejestruje funkcję dostarczającą zmienne każdemu szablonowi.
@app.context_processor
def template_helpers():
    """Udostępnia wspólne wartości każdemu szablonowi Jinja2.

    Context processor Flask uruchamia się przed renderowaniem szablonu. Zwraca
    słownik nazw dostępnych w Jinja2; token służy formularzom CSRF, a today
    zapewnia widokom spójną datę bieżącą.

    Argumenty: brak.
    Zwraca: słownik csrf_token i today, który Flask dołącza do kontekstu widoku.
    """
    return {"csrf_token": session.get("csrf_token"), "today": date.today()}


def seed_categories(db, user_id: int) -> None:
    """Dodaje domyślne kategorie wskazanemu profilowi.

    db jest połączeniem SQLite, a user_id kluczem obcym profilu. Pętla wykonuje
    parametryzowany INSERT dla każdej trójki z DEFAULT_CATEGORIES; commit należy
    do wywołującego, aby przygotowanie całego profilu zatwierdzić razem.

    Argumenty: db — połączenie SQLite; user_id — identyfikator profilu.
    Zwraca: None; dodaje rekordy, ale nie wykonuje commit().
    """
    for name, color, icon in DEFAULT_CATEGORIES:
        db.execute(
            "INSERT INTO categories (user_id, name, color, icon) VALUES (?, ?, ?, ?)",
            (user_id, name, color, icon),
        )


def owned(db, table: str, item_id: int):
    """Zwraca rekord należący do aktywnego profilu albo kończy odpowiedzią 404.

    db to połączenie SQLite, table nazwa jednej z dozwolonych tabel, a item_id
    identyfikator rekordu z adresu URL. Lista allowlist zabezpiecza dynamiczną
    nazwę tabeli (jej nie można przekazać jako parametr ?); wartości ID i
    user_id są parametryzowane. Wynikiem jest sqlite3.Row do odczytu po nazwie.

    Argumenty: db, nazwa tabeli i ID poszukiwanego elementu.
    Zwraca: wiersz sqlite3.Row albo kończy żądanie przez abort(404).
    """
    allowed = {"tasks", "goals", "habits", "categories"}
    if table not in allowed:
        raise ValueError("Nieprawidłowa tabela")
    row = db.execute(
        f"SELECT * FROM {table} WHERE id = ? AND user_id = ?",
        (item_id, session["user_id"]),
    ).fetchone()
    if row is None:
        abort(404)
    return row


def owned_category_id(db, value: str | None) -> int | None:
    """Waliduje identyfikator kategorii i sprawdza jej właściciela.

    value pochodzi z formularza. Puste pole oznacza kategorię opcjonalną
    (None); poprawna liczba zwraca ID, a błędna liczba lub cudza kategoria
    kończy żądanie odpowiedzią HTTP 400 lub 404.

    Argumenty: db — połączenie SQLite; value — tekstowy ID z formularza.
    Zwraca: int zaufanej kategorii albo None, jeśli pole jest puste.
    """
    if not value:
        return None
    try:
        category_id = int(value)
    except ValueError:
        abort(400)
    owned(db, "categories", category_id)
    return category_id


def parse_date(value: str | None, fallback: date) -> date:
    """Zamienia tekst yyyy-mm-dd na obiekt date.

    Argument value pochodzi z formularza HTML. fallback jest datą używaną,
    gdy pole jest puste lub zawiera błędną wartość. Dzięki temu żądanie POST
    nie zatrzymuje aplikacji wyjątkiem ValueError.

    Argumenty: value — tekstowa data; fallback — data zastępcza.
    Zwraca: obiekt datetime.date.
    """
    try:
        return date.fromisoformat(value) if value else fallback
    except ValueError:
        return fallback


def add_calendar_months(start: date, months: int) -> date:
    """Dodaje kalendarzowe miesiące z poprawnym ostatnim dniem miesiąca.

    Nie używa stałej liczby dni: najpierw obliczamy docelowy rok i miesiąc,
    następnie monthrange podaje liczbę dni docelowego miesiąca. day jest
    ograniczany do tego maksimum (np. 31 stycznia + miesiąc = 28 lutego).

    Argumenty: start — data początkowa; months — liczba miesięcy.
    Zwraca: nowy obiekt date; danych wejściowych nie modyfikuje.
    """
    month_index = start.year * 12 + start.month - 1 + months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    day = min(start.day, monthrange(year, month)[1])
    return date(year, month, day)


def calculate_goal_end(start: date, period: str) -> date:
    """Oblicza datę końcową celu dla okresu z listy formularza.

    Tydzień to dokładnie 7 dni, kwartał to 3 miesiące, rok to 12 miesięcy.
    Miesiąc i większe okresy korzystają z add_calendar_months, aby nie pomijać
    końca krótkiego miesiąca.

    Argumenty: start — początek celu; period — week, month, quarter albo year.
    Zwraca: datę końcową; dla innego period zgłasza ValueError.
    """
    if period == "week":
        return start + timedelta(days=7)
    if period == "month":
        return add_calendar_months(start, 1)
    if period == "quarter":
        return add_calendar_months(start, 3)
    if period == "year":
        return add_calendar_months(start, 12)
    raise ValueError("Nieprawidłowy okres celu")


def tasks_for_range(db, user_id: int, start: date, end: date) -> list[dict]:
    """Zwraca zwykłe zadania i wystąpienia serii z osobnym statusem.

    Argument db jest połączeniem SQLite; user_id ogranicza dane do profilu
    sesji, start i end tworzą zakres dat. Funkcja najpierw pobiera rekordy
    kandydackie, następnie pętlą while generuje daty cykliczne. Zwraca listę
    słowników, w których status jest nadpisywany osobnym rekordem wystąpienia.

    Argumenty: db — połączenie; user_id — właściciel; start i end — granice zakresu.
    Zwraca: listę słowników z rekordami zadań posortowanymi po dacie i priorytecie.
    """
    # SELECT odczytuje zadania z zakresu, a LEFT JOIN dołącza nazwę i kolor
    # kategorii, nie usuwając z wyników zadań bez kategorii. WHERE ogranicza
    # rekordy do właściciela i dat; ? to bezpiecznie wiązane wartości. ORDER BY
    # sortuje priorytetem i godziną. Powtarzalne zadanie może zacząć się wcześniej.
    rows = db.execute(
        """SELECT t.*, c.name category_name, c.color category_color
           FROM tasks t LEFT JOIN categories c ON c.id = t.category_id
           WHERE t.user_id = ? AND (
               t.date BETWEEN ? AND ? OR
               (t.recurrence IN ('daily', 'weekly') AND t.date <= ?)
           )
           ORDER BY t.priority DESC, t.time""",
        (user_id, start.isoformat(), end.isoformat(), end.isoformat()),
    ).fetchall()
    task_ids = [row["id"] for row in rows]
    occurrence_statuses = {}
    if task_ids:
        # Liczba ? powstaje dla ID już pobranych z bazy. Każde ID i obie granice
        # zakresu nadal są osobnymi parametrami, a nie wklejonym tekstem SQL.
        placeholders = ",".join("?" for _ in task_ids)
        occurrence_rows = db.execute(
            f"""SELECT task_id, date, status FROM task_occurrences
                WHERE task_id IN ({placeholders}) AND date BETWEEN ? AND ?""",
            (*task_ids, start.isoformat(), end.isoformat()),
        ).fetchall()
        occurrence_statuses = {
            (row["task_id"], row["date"]): row["status"] for row in occurrence_rows
        }

    # Nadpisanie statusu wystąpienia nie zmienia pozostałych dni serii.
    result = []
    for row in rows:
        first_day = date.fromisoformat(row["date"])
        if row["recurrence"] not in {"daily", "weekly"}:
            # Zadanie jednorazowe pojawia się tylko wtedy, gdy jego data należy
            # do wybranego zakresu.
            days = [first_day] if start <= first_day <= end else []
        else:
            # Dni tygodnia są liczbami ISO 1–7. Niepoprawne wartości pomijamy;
            # bez wyboru dni tygodniowe powtarza się w dniu rozpoczęcia.
            weekdays = {
                int(value) for value in (row["recurrence_days"] or "").split(",")
                if value.isdigit() and 1 <= int(value) <= 7
            }
            if row["recurrence"] == "weekly" and not weekdays:
                weekdays = {first_day.isoweekday()}
            current = max(first_day, start)
            days = []
            while current <= end:
                # Dla serii codziennej dodajemy każdy dzień, a dla tygodniowej
                # tylko dni zaznaczone w formularzu; pętla przesuwa datę o dobę.
                if row["recurrence"] == "daily" or current.isoweekday() in weekdays:
                    days.append(current)
                current += timedelta(days=1)
        for occurrence_day in days:
            # Kopia wiersza pozwala ustawić datę konkretnego wystąpienia bez
            # zmieniania wspólnego rekordu zadania ani statusów innych dni.
            item = dict(row)
            item["date"] = occurrence_day.isoformat()
            item["status"] = occurrence_statuses.get(
                (row["id"], item["date"]),
                row["status"] if occurrence_day == first_day else "zaplanowane",
            )
            result.append(item)
    return sorted(result, key=lambda item: (item["date"], -item["priority"], item["time"] or ""))


def save_task(db, form, task_date: date, task_id: int | None = None) -> bool:
    """Waliduje i zapisuje zadanie jako INSERT albo UPDATE.

    form jest obiektem request.form z metodą get i getlist. task_date pochodzi
    z wybranego dnia planera, a task_id wskazuje edytowany rekord. Funkcja
    zwraca True po poprawnym commicie i False po błędzie walidacji.

    Argumenty: db, form, task_date oraz opcjonalne task_id (None oznacza nowy rekord).
    Zwraca: bool informujący, czy walidacja i zapis zakończyły się powodzeniem.
    """
    # request.form zachowuje wartości jako tekst; trim usuwa przypadkowe spacje,
    # a poniższa walidacja odrzuca puste nazwy zanim powstanie zapytanie SQL.
    name = form.get("name", "").strip()
    if not name:
        flash("Wpisz nazwę zadania.", "danger")
        return False
    # Formularz może zawierać dowolny tekst, dlatego konwersję liczbową otacza
    # try/except. Dozwolone są wyłącznie trzy znane poziomy priorytetu.
    try:
        priority = int(form.get("priority", 2))
    except ValueError:
        priority = 2
    if priority not in {1, 2, 3}:
        flash("Wybierz niski, średni lub wysoki priorytet.", "danger")
        return False
    # Wartości select i checkboxów są sprawdzane po stronie serwera; nie ufamy
    # ograniczeniom HTML/JavaScript, bo klient może wysłać ręcznie zmienione dane.
    recurrence = form.get("recurrence", "none")
    if recurrence not in {"none", "daily", "weekly"}:
        recurrence = "none"
    weekdays = sorted({
        int(day) for day in form.getlist("recurrence_days")
        if day.isdigit() and 1 <= int(day) <= 7
    })
    recurrence_days = ",".join(map(str, weekdays)) if recurrence == "weekly" else None
    due_value = form.get("due_date", "").strip()
    try:
        due_date = date.fromisoformat(due_value).isoformat() if due_value else None
    except ValueError:
        flash("Podaj poprawną datę terminu.", "danger")
        return False
    time_value = form.get("time", "").strip()
    if time_value:
        try:
            datetime.strptime(time_value, "%H:%M")
        except ValueError:
            flash("Podaj poprawną godzinę zadania.", "danger")
            return False
    # Ta krotka odpowiada kolejno znakom ? w obu zapytaniach poniżej, dzięki
    # czemu te same zwalidowane pola obsługują INSERT oraz UPDATE.
    values = (
        owned_category_id(db, form.get("category_id")),
        name,
        form.get("description", "").strip(),
        task_date.isoformat(),
        time_value or None,
        due_date,
        priority,
        recurrence,
        recurrence_days,
    )
    if task_id is None:
        # INSERT tworzy nowe zadanie przypisane do profilu z sesji.
        db.execute(
            """INSERT INTO tasks
               (user_id, category_id, name, description, date, time, due_date,
                priority, recurrence, recurrence_days)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (session["user_id"], *values),
        )
    else:
        # UPDATE zmienia tylko rekord należący do bieżącego profilu.
        db.execute(
            """UPDATE tasks SET category_id = ?, name = ?, description = ?, date = ?,
               time = ?, due_date = ?, priority = ?, recurrence = ?, recurrence_days = ?
               WHERE id = ? AND user_id = ?""",
            (*values, task_id, session["user_id"]),
        )
    # commit() trwale zatwierdza zmianę; bez niego SQLite może ją wycofać.
    db.commit()
    return True


# @app.route wiąże URL z funkcją. Bez parametru methods Flask dopuszcza GET;
# dla formularzy zapisujących dane trasy jawnie deklarują methods=["POST"].
@app.route("/")
def index():
    """Przekierowuje stronę główną do widoku bieżącego dnia.

    Domyślna metoda GET nie zapisuje danych; url_for buduje adres na podstawie
    nazwy endpointu, a redirect zwraca przeglądarce odpowiedź HTTP 302.

    Argumenty: brak. Zwraca: odpowiedź przekierowującą do endpointu today.
    """
    return redirect(url_for("today"))


@app.route("/today")
def today():
    """Przygotowuje podsumowanie zadań, nawyków, celów i notatki na dziś.

    Route odpowiada metodą GET. Odczytuje dane wyłącznie dla profilu z sesji,
    liczy wskaźnik wykonania i przekazuje zmienne jako słownik kontekstu
    render_template(), z którego korzysta templates/today.html.

    Argumenty: brak; profil i datę pobiera z session oraz systemowego zegara.
    Zwraca: odpowiedź HTTP z wyrenderowanym today.html.
    """
    db = get_db()
    user_id = session["user_id"]
    today_date = date.today()
    tasks = tasks_for_range(db, user_id, today_date, today_date)
    # LEFT JOIN dołącza opcjonalną kategorię i dzisiejszy log nawyku. Warunek
    # daty w JOIN zostawia nawyk w wynikach nawet wtedy, gdy dziś go nie odhaczono.
    habits = db.execute(
        """SELECT h.*, c.name category_name,
                  hl.value log_value
           FROM habits h LEFT JOIN categories c ON c.id = h.category_id
           LEFT JOIN habit_logs hl ON hl.habit_id = h.id AND hl.date = ?
           WHERE h.user_id = ? AND h.active = 1 ORDER BY h.name""",
        (today_date.isoformat(), user_id),
    ).fetchall()
    # Pokazujemy tylko trzy niezarchiwizowane cele, uporządkowane po terminie.
    goals = db.execute(
        """SELECT * FROM goals WHERE user_id = ? AND archived = 0
           ORDER BY end_date LIMIT 3""",
        (user_id,),
    ).fetchall()
    note = db.execute(
        "SELECT * FROM notes WHERE user_id = ? AND date = ?",
        (user_id, today_date.isoformat()),
    ).fetchone()
    # BETWEEN obejmuje oba końce przedziału; zakończone zadania nie są terminami
    # do przypomnienia. LIMIT ogranicza kartę do pięciu najbliższych pozycji.
    upcoming = db.execute(
        """SELECT name, due_date FROM tasks
           WHERE user_id = ? AND due_date BETWEEN ? AND ?
           AND status != 'wykonane' ORDER BY due_date LIMIT 5""",
        (user_id, today_date.isoformat(), (today_date + timedelta(days=7)).isoformat()),
    ).fetchall()
    # W Pythonie True liczy się jako 1, więc sumowanie warunków zlicza wykonane.
    # Przy pustej liście unikamy dzielenia przez zero i pokazujemy 0 procent.
    done_count = sum(task["status"] == "wykonane" for task in tasks)
    remaining_count = len(tasks) - done_count
    completion = round(done_count / len(tasks) * 100) if tasks else 0
    categories = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name", (user_id,)
    ).fetchall()
    return render_template(
        "today.html", tasks=tasks, habits=habits, goals=goals, note=note,
        upcoming=upcoming, done_count=done_count, remaining_count=remaining_count,
        completion=completion, categories=categories, selected_date=today_date,
    )


@app.route("/calendar")
def calendar():
    """Wyświetla zadania w wybranym miesiącu kalendarzowym (GET).

    Parametr month pochodzi z query string, np. /calendar?month=2026-03.
    Błędny format zastępuje pierwszy dzień bieżącego miesiąca; następnie
    wyznaczane są granice miesiąca i zadania przekazywane do calendar.html.

    Argumenty: brak formalnych; month jest opcjonalnym parametrem GET.
    Zwraca: odpowiedź HTTP z widokiem kalendarza.
    """
    month_value = request.args.get("month", date.today().strftime("%Y-%m"))
    try:
        first = datetime.strptime(month_value, "%Y-%m").date().replace(day=1)
    except ValueError:
        first = date.today().replace(day=1)
    # Dzień 28 istnieje w każdym miesiącu; dodanie czterech dni zawsze przejdzie
    # do kolejnego miesiąca. replace(day=1) daje jego początek bez tablicy długości.
    next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    last = next_month - timedelta(days=1)
    tasks = tasks_for_range(db=get_db(), user_id=session["user_id"], start=first, end=last)
    return render_template(
        "calendar.html", month=first, tasks=tasks,
        prev_month=(first - timedelta(days=1)).replace(day=1),
        next_month=next_month, days_in_month=last.day,
    )


@app.route("/planner", methods=["GET", "POST"])
def planner():
    """Wyświetla plan wybranego dnia i przyjmuje formularz nowego zadania.

    GET pobiera i pokazuje dane; POST odczytuje pola z request.form, waliduje je
    w save_task() i zapisuje. Po udanym POST następuje przekierowanie (wzorzec
    Post/Redirect/Get), aby odświeżenie strony nie wysłało formularza ponownie.

    Argumenty: brak formalnych; date pochodzi z query string albo formularza.
    Zwraca: wyrenderowaną stronę planera albo odpowiedź przekierowującą po POST.
    """
    db = get_db()
    # values obejmuje zarówno query string GET, jak i pola formularza POST.
    selected_date = parse_date(request.values.get("date"), date.today())
    if request.method == "POST":
        if save_task(db, request.form, selected_date):
            flash("Zadanie dodane.", "success")
            return redirect(url_for("planner", date=selected_date.isoformat()))
    # Każde SELECT ograniczamy user_id z podpisanej sesji, by przeglądarka nie
    # mogła zobaczyć zawartości cudzego profilu.
    tasks = tasks_for_range(db, session["user_id"], selected_date, selected_date)
    categories = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name",
        (session["user_id"],),
    ).fetchall()
    note = db.execute(
        "SELECT * FROM notes WHERE user_id = ? AND date = ?",
        (session["user_id"], selected_date.isoformat()),
    ).fetchone()
    return render_template(
        "planner.html", tasks=tasks, categories=categories,
        selected_date=selected_date, note=note,
    )


@app.route("/tasks/<int:task_id>/edit", methods=["GET", "POST"])
def task_edit(task_id: int):
    """Pokazuje formularz zadania (GET) albo waliduje i aktualizuje je (POST).

    task_id konwertuje Flask na liczbę całkowitą z adresu URL. owned() sprawdza
    właściciela przed odczytem lub zmianą; po poprawnym POST przeglądarka wraca
    do planera na datę zapisanego zadania.

    Argumenty: task_id — identyfikator zadania z trasy.
    Zwraca: formularz edycji albo przekierowanie po udanej aktualizacji.
    """
    db = get_db()
    task = owned(db, "tasks", task_id)
    if request.method == "POST":
        task_date = parse_date(request.form.get("date"), date.fromisoformat(task["date"]))
        if save_task(db, request.form, task_date, task_id):
            flash("Zadanie zaktualizowane.", "success")
            return redirect(url_for("planner", date=task_date.isoformat()))
    categories = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name",
        (session["user_id"],),
    ).fetchall()
    return render_template("task_edit.html", task=task, categories=categories)


@app.route("/tasks/<int:task_id>/status", methods=["POST"])
def task_status(task_id: int):
    """Zmienia status zadania lub pojedynczego wystąpienia serii (POST).

    Status jest ograniczony do dwóch wartości. Dla serii walidujemy, czy data
    faktycznie przypada na dzień cyklu, po czym zapisujemy ją oddzielnie;
    zadanie jednorazowe aktualizuje status w tabeli tasks.

    Argumenty: task_id — ID z URL; status i opcjonalna occurrence_date z POST.
    Zwraca: przekierowanie do poprzedniej strony lub widoku today.
    """
    db = get_db()
    task = owned(db, "tasks", task_id)
    status = request.form.get("status")
    if status not in {"wykonane", "zaplanowane"}:
        abort(400)
    occurrence_date = request.form.get("occurrence_date")
    # Status serii przechowujemy per data, aby odhaczenie środy nie oznaczyło
    # jako wykonanych jej pozostałych tygodniowych/codziennych wystąpień.
    if occurrence_date and task["recurrence"] in {"daily", "weekly"}:
        day = parse_date(occurrence_date, date.min)
        first_day = date.fromisoformat(task["date"])
        weekdays = {
            int(value) for value in (task["recurrence_days"] or "").split(",")
            if value.isdigit() and 1 <= int(value) <= 7
        }
        if task["recurrence"] == "weekly" and not weekdays:
            weekdays = {first_day.isoweekday()}
        valid_occurrence = (
            day >= first_day and (
                task["recurrence"] == "daily"
                or day.isoweekday() in weekdays
            )
        )
        if not valid_occurrence:
            abort(400)
        # Klucz UNIQUE(task_id, date) rozpoznaje istniejący wpis; ON CONFLICT
        # wstawia nowy albo zmienia status tylko tego samego dnia.
        db.execute(
            """INSERT INTO task_occurrences (task_id, date, status) VALUES (?, ?, ?)
               ON CONFLICT(task_id, date) DO UPDATE SET status = excluded.status""",
            (task_id, day.isoformat(), status),
        )
    else:
        db.execute(
            "UPDATE tasks SET status = ? WHERE id = ? AND user_id = ?",
            (status, task_id, session["user_id"]),
        )
    # Dopiero commit() utrwala INSERT/UPDATE statusu w bazie.
    db.commit()
    return redirect(request.referrer or url_for("today"))


@app.route("/tasks/<int:task_id>/delete", methods=["POST"])
def task_delete(task_id: int):
    """Usuwa wskazane zadanie metodą POST po sprawdzeniu jego właściciela.

    GET nie jest dozwolony dla operacji zmieniającej dane. DELETE zawęża
    rekord do ID zadania i ID profilu; commit() zatwierdza usunięcie.

    Argumenty: task_id — ID zadania z URL.
    Zwraca: przekierowanie po usunięciu; obcy/nieistniejący rekord daje 404.
    """
    db = get_db()
    owned(db, "tasks", task_id)
    db.execute(
        "DELETE FROM tasks WHERE id = ? AND user_id = ?",
        (task_id, session["user_id"]),
    )
    db.commit()
    flash("Zadanie usunięte.", "success")
    return redirect(request.referrer or url_for("today"))


@app.route("/quick/task", methods=["POST"])
def quick_task():
    """Dodaje zadanie z formularza szybkiego na stronie Dzisiaj.

    Pole time nie jest uzupełniane bieżącą godziną — pusta wartość trafia do
    SQLite jako NULL i zadanie zostaje oznaczone tekstem bez godziny.

    Argumenty: pola POST z request.form; trasa nie ma argumentów URL.
    Zwraca: przekierowanie do strony Dzisiaj, niezależnie od wyniku walidacji.
    """
    db = get_db()
    task_date = parse_date(request.form.get("date"), date.today())
    if save_task(db, request.form, task_date):
        flash("Zadanie dodane.", "success")
    return redirect(url_for("today"))


@app.route("/notes/save", methods=["POST"])
def notes_save():
    """Zapisuje notatkę dla wybranego dnia, tworząc ją albo zastępując (POST).

    Para (user_id, date) ma ograniczenie UNIQUE. INSERT ... ON CONFLICT zamienia
    istniejącą notatkę zamiast tworzyć duplikat; treść jest pobierana z formularza
    i oczyszczana z białych znaków przed parametryzowanym zapisem.

    Argumenty: data i treść z formularza POST.
    Zwraca: przekierowanie do strony źródłowej albo today.
    """
    note_date = parse_date(request.form.get("date"), date.today()).isoformat()
    db = get_db()
    db.execute(
        """INSERT INTO notes (user_id, date, content) VALUES (?, ?, ?)
           ON CONFLICT(user_id, date) DO UPDATE SET content = excluded.content""",
        (session["user_id"], note_date, request.form.get("content", "").strip()),
    )
    db.commit()
    flash("Notatka zapisana.", "success")
    return redirect(request.referrer or url_for("today"))


@app.route("/goals", methods=["GET", "POST"])
def goals():
    """Wyświetla cele i nawyki oraz tworzy jeden z tych rekordów metodą POST.

    Routing GET pobiera dane i przekazuje je do szablonu Jinja2. POST czyta
    formularz, waliduje pola i zapisuje rekord parametryzowanym zapytaniem SQL.
    Formularz główny nie oferuje już wyboru rodzaju — stary parametr kind jest
    zachowany dla zgodności danych i ewentualnych testów.

    Argumenty: pola formularza przy POST; category/kind i inne wartości GET są
    opcjonalnymi sugestiami początkowymi.
    Zwraca: przekierowanie po POST albo odpowiedź z wyrenderowanym goals.html.
    """
    db = get_db()
    if request.method == "POST":
        kind = request.form.get("kind", "goal")
        name = request.form.get("name", "").strip()
        category_id = owned_category_id(db, request.form.get("category_id"))
        if not name:
            flash("Wpisz nazwę.", "danger")
        elif kind not in {"goal", "habit"}:
            abort(400)
        elif kind == "habit":
            target_text = request.form.get("target_value", "").strip()
            target_value = parse_optional_number(target_text)
            if target_text and (target_value is None or target_value <= 0):
                flash("Wartość docelowa musi być dodatnią liczbą.", "danger")
                return redirect(url_for("goals"))
            db.execute(
                """INSERT INTO habits (user_id, category_id, name, habit_type, target_value, unit)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (session["user_id"], category_id, name,
                 request.form.get("habit_type", "ogólny"),
                 target_value,
                 request.form.get("unit", "").strip() or None),
            )
            db.commit()
            flash("Nawyk dodany.", "success")
        else:
            target = parse_optional_number(request.form.get("target_value"))
            if target is None or target <= 0:
                flash("Wartość docelowa musi być większa od zera.", "danger")
            else:
                start = parse_date(request.form.get("start_date"), date.today())
                period = request.form.get("period", "").strip()
                if period:
                    try:
                        end_value = calculate_goal_end(start, period).isoformat()
                    except ValueError:
                        flash("Wybierz poprawny okres celu.", "danger")
                        return redirect(url_for("goals"))
                else:
                    # Starsza wersja formularza używała period_days. Pozostawiamy
                    # tę kompatybilność, aby zachować działające dane i testy.
                    period_text = request.form.get("period_days", "").strip()
                    period_days = parse_optional_integer(period_text)
                    if period_text and period_days is not None and period_days > 0:
                        end_value = (start + timedelta(days=period_days)).isoformat()
                    else:
                        end_value = parse_date(
                            request.form.get("end_date"), start
                        ).isoformat()
                db.execute(
                    """INSERT INTO goals
                       (user_id, category_id, name, start_date, end_date, unit,
                        target_value, current_value)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
                    (session["user_id"], category_id, name, start.isoformat(),
                     end_value, request.form.get("unit", "").strip() or "szt.", target),
                )
                db.commit()
                flash("Cel dodany.", "success")
        return redirect(url_for("goals"))

    # LEFT JOIN pobiera nazwę kategorii, ale zachowuje cele bez kategorii.
    # WHERE filtruje według profilu, a ORDER BY pokazuje niearchiwalne cele
    # przed archiwalnymi i układa je po terminie.
    goal_items = db.execute(
        """SELECT g.*, c.name category_name FROM goals g
           LEFT JOIN categories c ON c.id = g.category_id
           WHERE g.user_id = ? ORDER BY g.archived, g.end_date""",
        (session["user_id"],),
    ).fetchall()
    # Historia jest pobierana osobno dla każdego celu i przechowywana w słowniku.
    # Klucz słownika to id celu, dlatego szablon Jinja2 może łatwo wyświetlić
    # tylko wpisy należące do właściwego celu.
    goal_entries = {}
    for goal in goal_items:
        # WHERE wiąże wpis z jednym celem, a sortowanie pokazuje najnowszą datę
        # i przy remisie najnowszy identyfikator na początku historii.
        goal_entries[goal["id"]] = db.execute(
            """SELECT * FROM goal_entries
               WHERE goal_id = ? ORDER BY entry_date DESC, id DESC""",
            (goal["id"],),
        ).fetchall()
    # Dwa LEFT JOINy dołączają kategorię oraz log tylko z dzisiejszą datą;
    # dzięki LEFT JOIN brak logu nie usuwa aktywnego nawyku z listy.
    habits = db.execute(
        """SELECT h.*, c.name category_name, hl.value log_value
           FROM habits h LEFT JOIN categories c ON c.id = h.category_id
           LEFT JOIN habit_logs hl ON hl.habit_id = h.id AND hl.date = ?
           WHERE h.user_id = ? AND h.active = 1 ORDER BY h.name""",
        (date.today().isoformat(), session["user_id"]),
    ).fetchall()
    # Zwykły JOIN pomija logi bez nawyku (klucz obcy nie powinien ich dopuścić),
    # a LIMIT pobiera tylko dziesięć najnowszych wpisów dla profilu.
    habit_history = db.execute(
        """SELECT h.name, hl.date, hl.value FROM habit_logs hl
           JOIN habits h ON h.id = hl.habit_id
           WHERE h.user_id = ? ORDER BY hl.date DESC LIMIT 10""",
        (session["user_id"],),
    ).fetchall()
    # Kategorie są sortowane po nazwie i ograniczone do bieżącego właściciela.
    categories = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name",
        (session["user_id"],),
    ).fetchall()
    # COLLATE NOCASE porównuje nazwę kategorii bez rozróżniania wielkości liter;
    # wynik opcjonalnie ustawia kategorię na podstawie linku z propozycji celu.
    suggested_category = db.execute(
        "SELECT id FROM categories WHERE user_id = ? AND name = ? COLLATE NOCASE",
        (session["user_id"], request.args.get("category", "")),
    ).fetchone()
    defaults = {
        "kind": request.args.get("kind", "goal"),
        "name": request.args.get("name", ""),
        "target_value": request.args.get("target", ""),
        "unit": request.args.get("unit", ""),
        "category_id": suggested_category["id"] if suggested_category else None,
        "start_date": date.today().isoformat(),
        "period": "month",
        "end_date": calculate_goal_end(date.today(), "month").isoformat(),
    }
    return render_template(
        "goals.html", goals=goal_items, habits=habits,
        habit_history=habit_history, categories=categories, defaults=defaults,
        goal_entries=goal_entries,
    )


def parse_optional_number(value: str | None) -> float | None:
    """Konwertuje opcjonalny tekst liczbowy na skończoną liczbę zmiennoprzecinkową.

    Puste, nienumeryczne oraz nieskończone wartości zwracają None, dzięki czemu
    formularze mogą wyświetlić własny błąd walidacji zamiast przerwać żądanie.

    Argumenty: value — tekst pola liczbowego.
    Zwraca: skończony float albo None.
    """
    if not value:
        return None
    try:
        # float akceptuje m.in. zapis dziesiętny; math.isfinite odrzuca NaN i inf.
        number = float(value)
        return number if math.isfinite(number) else None
    except ValueError:
        return None


def parse_optional_integer(value: str | None) -> int | None:
    """Konwertuje opcjonalny tekst na nieujemną liczbę całkowitą lub None.

    Wartość pusta albo nienumeryczna jest traktowana jak brak danych. max()
    ogranicza prawidłowe liczby do minimum zero.

    Argumenty: value — tekst pola całkowitego.
    Zwraca: int nie mniejszy niż zero albo None.
    """
    if not value:
        return None
    try:
        # int nie akceptuje ułamków; max zapobiega ujemnemu okresowi.
        return max(0, int(value))
    except ValueError:
        return None


@app.route("/goals/<int:goal_id>/progress", methods=["POST"])
def goal_progress(goal_id: int):
    """Dodaje jeden wpis realizacji celu i przelicza sumę postępu.

    Wartość musi być liczbą dodatnią. Data domyślna to dzisiaj, ale formularz
    może przesłać inną datę. Kategorie Czytanie i Finanse mogą uzupełniać
    dodatkowe pola zapisane w tej samej tabeli goal_entries.

    Argumenty: goal_id z URL oraz pola wpisu z formularza POST.
    Zwraca: przekierowanie do listy celów; nieprawidłowe ID daje 404.
    """
    db = get_db()
    goal = owned(db, "goals", goal_id)
    value = parse_optional_number(request.form.get("value"))
    if value is None or value <= 0:
        flash("Postęp musi być większy od zera.", "danger")
        return redirect(url_for("goals"))
    entry_date = parse_date(request.form.get("entry_date"), date.today()).isoformat()
    # JOIN odszukuje kategorię przypisaną celowi, żeby włączyć dodatkowe pola
    # tylko dla celów czytelniczych lub finansowych.
    category = db.execute(
        "SELECT c.name FROM categories c JOIN goals g ON g.category_id = c.id "
        "WHERE g.id = ?",
        (goal_id,),
    ).fetchone()
    category_name = category["name"] if category else ""
    title = genre = author = savings_type = ""
    # Dodatkowe pola zależą od kategorii celu. Ten warunek sugeruje wartość 1
    # dla książek bez liczby, ale wcześniejsza walidacja odrzuca puste value;
    # w bieżącym przepływie formularz czytelniczy przesyła domyślne "1".
    if category_name == "Czytanie":
        unit = (goal["unit"] or "").lower()
        title = request.form.get("title", "").strip()
        genre = request.form.get("genre", "").strip()
        author = request.form.get("author", "").strip()
        if "książ" in unit and not request.form.get("value"):
            value = 1
    elif category_name == "Finanse":
        allowed_savings = {"gotówka", "konto oszczędnościowe", "IKE", "IKZE", "akcje", "inne"}
        savings_type = request.form.get("savings_type", "").strip()
        if savings_type not in allowed_savings:
            flash("Wybierz poprawny rodzaj oszczędności.", "danger")
            return redirect(url_for("goals"))
    # INSERT tworzy nowy, niezmienny wpis historii; wartości formularza są
    # parametrami, więc nie mogą zmienić składni SQL.
    db.execute(
        """INSERT INTO goal_entries
           (goal_id, value, note, entry_date, title, genre, author, savings_type)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (goal_id, value,
         request.form.get("note", request.form.get("description", "")).strip(),
         entry_date, title, genre, author, savings_type),
    )
    # Funkcja agregująca SUM sumuje wszystkie wpisy z historii. Dzięki temu
    # edycja i usunięcie wpisu później nie spowoduje naliczania błędnej sumy.
    total = db.execute(
        "SELECT COALESCE(SUM(value), 0) FROM goal_entries WHERE goal_id = ?",
        (goal_id,),
    ).fetchone()[0]
    db.execute("UPDATE goals SET current_value = ? WHERE id = ?", (total, goal_id))
    db.commit()
    flash("Postęp zapisany.", "success")
    return redirect(url_for("goals"))


@app.route("/goal_entries/<int:entry_id>/edit", methods=["POST"])
def goal_entry_edit(entry_id: int):
    """Edytuje własny wpis realizacji i przelicza sumę postępu celu.

    JOIN z goals umożliwia sprawdzić właściciela wpisu przez user_id celu.
    Formularz POST jest walidowany, rekord UPDATE wiąże wartości przez ?, a
    SUM ponownie wylicza wynik, żeby nie polegać na różnicy starej i nowej wartości.

    Argumenty: entry_id z URL oraz nowe wartości z request.form.
    Zwraca: przekierowanie do listy celów lub HTTP 404 dla obcego wpisu.
    """
    db = get_db()
    entry = db.execute(
        """SELECT ge.* FROM goal_entries ge JOIN goals g ON g.id = ge.goal_id
           WHERE ge.id = ? AND g.user_id = ?""",
        (entry_id, session["user_id"]),
    ).fetchone()
    if entry is None:
        abort(404)
    value = parse_optional_number(request.form.get("value"))
    if value is None or value <= 0:
        flash("Postęp musi być większy od zera.", "danger")
        return redirect(url_for("goals"))
    entry_date = parse_date(request.form.get("entry_date"), date.today()).isoformat()
    db.execute(
        """UPDATE goal_entries SET value = ?, note = ?, entry_date = ?,
           title = ?, genre = ?, author = ?, savings_type = ? WHERE id = ?""",
        (value, request.form.get("note", "").strip(), entry_date,
         request.form.get("title", "").strip(),
         request.form.get("genre", "").strip(),
         request.form.get("author", "").strip(),
         request.form.get("savings_type", "").strip(), entry_id),
    )
    # COALESCE zamienia pustą sumę na zero; w dalszych zmianach historii postęp
    # pozostaje zgodny z rzeczywistymi wpisami.
    total = db.execute(
        "SELECT COALESCE(SUM(value), 0) FROM goal_entries WHERE goal_id = ?",
        (entry["goal_id"],),
    ).fetchone()[0]
    db.execute(
        "UPDATE goals SET current_value = ? WHERE id = ?",
        (total, entry["goal_id"]),
    )
    db.commit()
    flash("Wpis realizacji zaktualizowany.", "success")
    return redirect(url_for("goals"))


@app.route("/goal_entries/<int:entry_id>/delete", methods=["POST"])
def goal_entry_delete(entry_id: int):
    """Usuwa własny wpis realizacji i ponownie oblicza postęp nadrzędnego celu.

    Najpierw JOIN potwierdza właściciela, potem DELETE usuwa konkretny wpis.
    Ponowne SUM obejmuje pozostałą historię; kilka zapytań zatwierdzamy wspólnie
    w jednej transakcji za pomocą commit().

    Argumenty: entry_id z URL.
    Zwraca: przekierowanie do celów; nieistniejący lub cudzy wpis daje 404.
    """
    db = get_db()
    entry = db.execute(
        """SELECT ge.* FROM goal_entries ge JOIN goals g ON g.id = ge.goal_id
           WHERE ge.id = ? AND g.user_id = ?""",
        (entry_id, session["user_id"]),
    ).fetchone()
    if entry is None:
        abort(404)
    db.execute("DELETE FROM goal_entries WHERE id = ?", (entry_id,))
    total = db.execute(
        "SELECT COALESCE(SUM(value), 0) FROM goal_entries WHERE goal_id = ?",
        (entry["goal_id"],),
    ).fetchone()[0]
    db.execute(
        "UPDATE goals SET current_value = ? WHERE id = ?",
        (total, entry["goal_id"]),
    )
    db.commit()
    flash("Wpis realizacji usunięty.", "success")
    return redirect(url_for("goals"))


@app.route("/goals/<int:goal_id>/archive", methods=["POST"])
def goal_archive(goal_id: int):
    """Archiwizuje cel profilu metodą POST zamiast usuwać jego historię.

    Flaga archived i status oznaczają cel jako nieaktywny, zachowując wpisy
    realizacji do przeglądania. owned() blokuje archiwizację cudzego celu.

    Argumenty: goal_id z URL.
    Zwraca: przekierowanie do listy celów lub 404, jeśli cel nie należy do profilu.
    """
    db = get_db()
    owned(db, "goals", goal_id)
    db.execute(
        "UPDATE goals SET archived = 1, status = 'archiwizowany' WHERE id = ?",
        (goal_id,),
    )
    db.commit()
    return redirect(url_for("goals"))


@app.route("/habits")
def habits():
    """Zachowuje dawny adres nawyków i przekierowuje do wspólnego widoku GET.

    Argumenty: brak. Zwraca: odpowiedź HTTP 302 do endpointu goals.
    """
    return redirect(url_for("goals"))


@app.route("/habits/<int:habit_id>/log", methods=["POST"])
def habit_log(habit_id: int):
    """Odhacza lub cofa dzisiejszy log nawyku użytkownika metodą POST.

    Formularz value=0 usuwa wpis dla daty; pozostałe wartości tworzą log albo
    aktualizują istniejący dzięki ograniczeniu UNIQUE(habit_id, date).

    Argumenty: habit_id z URL, opcjonalne date i value z formularza.
    Zwraca: przekierowanie do poprzedniej strony albo HTTP 404 dla obcego nawyku.
    """
    db = get_db()
    habit = db.execute(
        "SELECT id FROM habits WHERE id = ? AND user_id = ?",
        (habit_id, session["user_id"]),
    ).fetchone()
    if habit is None:
        abort(404)
    log_date = parse_date(request.form.get("date"), date.today()).isoformat()
    if request.form.get("value") == "0":
        # Brak wpisu oznacza, że nawyk nie jest odhaczony w wybranym dniu.
        db.execute(
            "DELETE FROM habit_logs WHERE habit_id = ? AND date = ?",
            (habit_id, log_date),
        )
    else:
        # Konflikt oznacza, że dzień był już zapisany; wtedy ustawiamy wartość 1.
        db.execute(
            """INSERT INTO habit_logs (habit_id, date, value, note) VALUES (?, ?, 1, '')
               ON CONFLICT(habit_id, date) DO UPDATE SET value = 1""",
            (habit_id, log_date),
        )
    db.commit()
    return redirect(request.referrer or url_for("goals"))


@app.route("/categories", methods=["GET", "POST"])
def categories():
    """Pokazuje kategorie (GET) lub dodaje nową kategorię profilu (POST).

    POST odczytuje nazwę z formularza, odrzuca puste i duplikaty bez względu
    na wielkość liter, a następnie wykonuje INSERT. GET renderuje listę w HTML.

    Argumenty: name z formularza POST; GET nie wymaga parametrów.
    Zwraca: redirect po POST albo odpowiedź z categories.html dla GET.
    """
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Wpisz nazwę kategorii.", "danger")
        # COLLATE NOCASE sprawia, że np. „Ogród” i „ogród” uznawane są za duplikat.
        elif db.execute(
            "SELECT 1 FROM categories WHERE user_id = ? AND name = ? COLLATE NOCASE",
            (session["user_id"], name),
        ).fetchone():
            flash("Taka kategoria już istnieje.", "warning")
        else:
            db.execute(
                "INSERT INTO categories (user_id, name, color, icon) VALUES (?, ?, ?, ?)",
                (session["user_id"], name, "#7A9B76", "bi-circle"),
            )
            db.commit()
            flash("Kategoria dodana.", "success")
        return redirect(url_for("goals"))
    categories = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name",
        (session["user_id"],),
    ).fetchall()
    return render_template("categories.html", categories=categories)


@app.route("/statistics")
def statistics():
    """Oblicza metryki okresu i przekazuje serie danych do widoku statystyk.

    Endpoint GET przyjmuje period z query string. Nieznana wartość przechodzi
    do domyślnego miesiąca; zadania, cele i logi nawyków są filtrowane według
    zakresu oraz właściciela, a szablon serializuje część danych do wykresów.

    Argumenty: opcjonalny period z query string.
    Zwraca: odpowiedź HTTP zawierającą statystyki i dane dla wykresów.
    """
    db = get_db()
    user_id = session["user_id"]
    period = request.args.get("period", "month")
    today_date = date.today()
    # Granice okresu są datami ISO yyyy-mm-dd, które SQLite porównuje
    # leksykograficznie poprawnie w klauzulach BETWEEN.
    if period == "week":
        start = today_date - timedelta(days=6)
    elif period == "year":
        start = today_date.replace(month=1, day=1)
    else:
        period = "month"
        start = today_date.replace(day=1)
    start_value, end_value = start.isoformat(), today_date.isoformat()
    period_tasks = tasks_for_range(db, user_id, start, today_date)
    total = len(period_tasks)
    done = sum(task["status"] == "wykonane" for task in period_tasks)
    category_totals = {}
    # Słownik agreguje w pamięci liczbę wszystkich i ukończonych zadań kategorii.
    # setdefault tworzy zliczacze tylko przy pierwszym wystąpieniu nazwy kategorii.
    for task in period_tasks:
        if task["category_name"]:
            stats = category_totals.setdefault(
                task["category_name"], {"name": task["category_name"], "total": 0, "done": 0}
            )
            stats["total"] += 1
            stats["done"] += task["status"] == "wykonane"
    category_stats = sorted(
        category_totals.values(), key=lambda item: item["total"], reverse=True
    )
    # Odczytujemy nazwę, bieżącą i docelową wartość niearchiwalnych celów;
    # w tym zapytaniu nie ma agregowania, bo każdy rekord celu jest osobnym wierszem.
    goal_stats = db.execute(
        """SELECT name, current_value, target_value, unit FROM goals
           WHERE user_id = ? AND archived = 0 ORDER BY name""",
        (user_id,),
    ).fetchall()
    # COUNT(hl.id) zlicza logi z wybranego okresu. LEFT JOIN zachowuje nawyki
    # z wynikiem 0; GROUP BY tworzy jeden wynik na nawyk, ORDER BY sortuje nazwą.
    habit_stats = db.execute(
        """SELECT h.name, COUNT(hl.id) logs FROM habits h
           LEFT JOIN habit_logs hl ON hl.habit_id = h.id
           AND hl.date BETWEEN ? AND ?
           WHERE h.user_id = ? GROUP BY h.id, h.name ORDER BY h.name""",
        (start_value, end_value, user_id),
    ).fetchall()
    # Wskaźnik jest procentem ukończonych zadań; pusty okres daje 0 zamiast
    # dzielenia przez zero. round() zaokrągla wynik do pełnej liczby.
    percent = round(done / total * 100) if total else 0
    return render_template(
        "statistics.html", period=period, start=start, end=today_date,
        total=total, done=done, remaining=total - done, percent=percent,
        category_stats=category_stats, goal_stats=goal_stats,
        habit_stats=habit_stats,
    )


@app.route("/settings")
def settings():
    """Przekierowuje nieużywaną obecnie stronę ustawień do widoku głównego.

    Argumenty: brak. Zwraca: odpowiedź przekierowującą do endpointu today.
    """
    return redirect(url_for("today"))


@app.errorhandler(400)
def bad_request(error):
    """Wyświetla wspólny szablon błędu przy niepoprawnym żądaniu HTTP 400.

    Argumenty: error — wyjątek HTTP dostarczony przez Flask.
    Zwraca: para (treść HTML, kod statusu 400).
    """
    return render_template("errors/404.html"), 400


@app.errorhandler(404)
def not_found(error):
    """Wyświetla wspólny szablon, zachowując kod odpowiedzi HTTP 404.

    Argumenty: error — wyjątek HTTP dostarczony przez Flask.
    Zwraca: para (treść HTML, kod statusu 404).
    """
    return render_template("errors/404.html"), 404


if __name__ == "__main__":
    # Uruchamia wbudowany serwer Flask tylko wtedy, gdy plik startuje bezpośrednio;
    # import app w testach nie uruchamia serwera.
    app.run(host="0.0.0.0", port=5000)
