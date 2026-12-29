# Ten plik zawiera konfigurację Flask, routing oraz logikę biznesową aplikacji.
# math pomaga sprawdzić poprawność liczb; os/secrets obsługują konfigurację i
# bezpieczne cookie; datetime obsługuje daty; Flask przekazuje żądania i szablony.
import math
import os
import secrets
from calendar import monthrange
from datetime import date, datetime, timedelta
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

from database import get_db, init_db


app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("LIFETRACK_SECRET_KEY")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("LIFETRACK_COOKIE_SECURE", "1") != "0"
init_db()
if not app.config["SECRET_KEY"]:
    db = get_db()
    try:
        db.execute(
            "INSERT OR IGNORE INTO app_secrets (name, value) VALUES (?, ?)",
            ("session_signing", secrets.token_hex(32)),
        )
        db.commit()
        app.config["SECRET_KEY"] = db.execute(
            "SELECT value FROM app_secrets WHERE name = ?", ("session_signing",)
        ).fetchone()["value"]
    finally:
        db.close()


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


@app.before_request
def initialize_browser_profile() -> None:
    db = get_db()
    user = None
    # Profil wynika z podpisanej sesji, nigdy z identyfikatora przesłanego formularzem.
    if "user_id" in session:
        user = db.execute(
            "SELECT id, name FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
    if user is None:
        session.clear()
        user_id = db.execute(
            "INSERT INTO users (name) VALUES (?)", ("Anonimowy użytkownik",)
        ).lastrowid
        seed_categories(db, user_id)
        db.execute("INSERT INTO settings (user_id) VALUES (?)", (user_id,))
        db.commit()
        session["user_id"] = user_id
        session["user_name"] = "Anonimowy użytkownik"
    else:
        session["user_name"] = user["name"]
    session.setdefault("csrf_token", secrets.token_hex(32))
    if request.method == "POST" and request.form.get("csrf_token") != session["csrf_token"]:
        abort(400)


@app.context_processor
def template_helpers():
    return {"csrf_token": session.get("csrf_token"), "today": date.today()}


def seed_categories(db, user_id: int) -> None:
    for name, color, icon in DEFAULT_CATEGORIES:
        db.execute(
            "INSERT INTO categories (user_id, name, color, icon) VALUES (?, ?, ?, ?)",
            (user_id, name, color, icon),
        )


def owned(db, table: str, item_id: int):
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
    """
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
            days = [first_day] if start <= first_day <= end else []
        else:
            weekdays = {
                int(value) for value in (row["recurrence_days"] or "").split(",")
                if value.isdigit() and 1 <= int(value) <= 7
            }
            if row["recurrence"] == "weekly" and not weekdays:
                weekdays = {first_day.isoweekday()}
            current = max(first_day, start)
            days = []
            while current <= end:
                if row["recurrence"] == "daily" or current.isoweekday() in weekdays:
                    days.append(current)
                current += timedelta(days=1)
        for occurrence_day in days:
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
    """
    name = form.get("name", "").strip()
    if not name:
        flash("Wpisz nazwę zadania.", "danger")
        return False
    try:
        priority = int(form.get("priority", 2))
    except ValueError:
        priority = 2
    if priority not in {1, 2, 3}:
        flash("Wybierz niski, średni lub wysoki priorytet.", "danger")
        return False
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
        db.execute(
            """INSERT INTO tasks
               (user_id, category_id, name, description, date, time, due_date,
                priority, recurrence, recurrence_days)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (session["user_id"], *values),
        )
    else:
        db.execute(
            """UPDATE tasks SET category_id = ?, name = ?, description = ?, date = ?,
               time = ?, due_date = ?, priority = ?, recurrence = ?, recurrence_days = ?
               WHERE id = ? AND user_id = ?""",
            (*values, task_id, session["user_id"]),
        )
    db.commit()
    return True


@app.route("/")
def index():
    return redirect(url_for("today"))


@app.route("/today")
def today():
    db = get_db()
    user_id = session["user_id"]
    today_date = date.today()
    tasks = tasks_for_range(db, user_id, today_date, today_date)
    habits = db.execute(
        """SELECT h.*, c.name category_name,
                  hl.value log_value
           FROM habits h LEFT JOIN categories c ON c.id = h.category_id
           LEFT JOIN habit_logs hl ON hl.habit_id = h.id AND hl.date = ?
           WHERE h.user_id = ? AND h.active = 1 ORDER BY h.name""",
        (today_date.isoformat(), user_id),
    ).fetchall()
    goals = db.execute(
        """SELECT * FROM goals WHERE user_id = ? AND archived = 0
           ORDER BY end_date LIMIT 3""",
        (user_id,),
    ).fetchall()
    note = db.execute(
        "SELECT * FROM notes WHERE user_id = ? AND date = ?",
        (user_id, today_date.isoformat()),
    ).fetchone()
    upcoming = db.execute(
        """SELECT name, due_date FROM tasks
           WHERE user_id = ? AND due_date BETWEEN ? AND ?
           AND status != 'wykonane' ORDER BY due_date LIMIT 5""",
        (user_id, today_date.isoformat(), (today_date + timedelta(days=7)).isoformat()),
    ).fetchall()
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
    month_value = request.args.get("month", date.today().strftime("%Y-%m"))
    try:
        first = datetime.strptime(month_value, "%Y-%m").date().replace(day=1)
    except ValueError:
        first = date.today().replace(day=1)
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
    db = get_db()
    selected_date = parse_date(request.values.get("date"), date.today())
    if request.method == "POST":
        if save_task(db, request.form, selected_date):
            flash("Zadanie dodane.", "success")
            return redirect(url_for("planner", date=selected_date.isoformat()))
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
    db = get_db()
    task = owned(db, "tasks", task_id)
    status = request.form.get("status")
    if status not in {"wykonane", "zaplanowane"}:
        abort(400)
    occurrence_date = request.form.get("occurrence_date")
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
    db.commit()
    return redirect(request.referrer or url_for("today"))


@app.route("/tasks/<int:task_id>/delete", methods=["POST"])
def task_delete(task_id: int):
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
    """
    db = get_db()
    task_date = parse_date(request.form.get("date"), date.today())
    if save_task(db, request.form, task_date):
        flash("Zadanie dodane.", "success")
    return redirect(url_for("today"))


@app.route("/notes/save", methods=["POST"])
def notes_save():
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
        goal_entries[goal["id"]] = db.execute(
            """SELECT * FROM goal_entries
               WHERE goal_id = ? ORDER BY entry_date DESC, id DESC""",
            (goal["id"],),
        ).fetchall()
    habits = db.execute(
        """SELECT h.*, c.name category_name, hl.value log_value
           FROM habits h LEFT JOIN categories c ON c.id = h.category_id
           LEFT JOIN habit_logs hl ON hl.habit_id = h.id AND hl.date = ?
           WHERE h.user_id = ? AND h.active = 1 ORDER BY h.name""",
        (date.today().isoformat(), session["user_id"]),
    ).fetchall()
    habit_history = db.execute(
        """SELECT h.name, hl.date, hl.value FROM habit_logs hl
           JOIN habits h ON h.id = hl.habit_id
           WHERE h.user_id = ? ORDER BY hl.date DESC LIMIT 10""",
        (session["user_id"],),
    ).fetchall()
    categories = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name",
        (session["user_id"],),
    ).fetchall()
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
    if not value:
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except ValueError:
        return None


def parse_optional_integer(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return max(0, int(value))
    except ValueError:
        return None


@app.route("/goals/<int:goal_id>/progress", methods=["POST"])
def goal_progress(goal_id: int):
    """Dodaje jeden wpis realizacji celu i przelicza sumę postępu.

    Wartość musi być liczbą dodatnią. Data domyślna to dzisiaj, ale formularz
    może przesłać inną datę. Kategorie Czytanie i Finanse mogą uzupełniać
    dodatkowe pola zapisane w tej samej tabeli goal_entries.
    """
    db = get_db()
    goal = owned(db, "goals", goal_id)
    value = parse_optional_number(request.form.get("value"))
    if value is None or value <= 0:
        flash("Postęp musi być większy od zera.", "danger")
        return redirect(url_for("goals"))
    entry_date = parse_date(request.form.get("entry_date"), date.today()).isoformat()
    category = db.execute(
        "SELECT c.name FROM categories c JOIN goals g ON g.category_id = c.id "
        "WHERE g.id = ?",
        (goal_id,),
    ).fetchone()
    category_name = category["name"] if category else ""
    title = genre = author = savings_type = ""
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
    """Edytuje wpis realizacji i ponownie oblicza bieżący postęp celu."""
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
    """Usuwa błędnie dodany wpis i aktualizuje sumę realizacji celu."""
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
    return redirect(url_for("goals"))


@app.route("/habits/<int:habit_id>/log", methods=["POST"])
def habit_log(habit_id: int):
    db = get_db()
    habit = db.execute(
        "SELECT id FROM habits WHERE id = ? AND user_id = ?",
        (habit_id, session["user_id"]),
    ).fetchone()
    if habit is None:
        abort(404)
    log_date = parse_date(request.form.get("date"), date.today()).isoformat()
    if request.form.get("value") == "0":
        db.execute(
            "DELETE FROM habit_logs WHERE habit_id = ? AND date = ?",
            (habit_id, log_date),
        )
    else:
        db.execute(
            """INSERT INTO habit_logs (habit_id, date, value, note) VALUES (?, ?, 1, '')
               ON CONFLICT(habit_id, date) DO UPDATE SET value = 1""",
            (habit_id, log_date),
        )
    db.commit()
    return redirect(request.referrer or url_for("goals"))


@app.route("/categories", methods=["GET", "POST"])
def categories():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Wpisz nazwę kategorii.", "danger")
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
    db = get_db()
    user_id = session["user_id"]
    period = request.args.get("period", "month")
    today_date = date.today()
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
    goal_stats = db.execute(
        """SELECT name, current_value, target_value, unit FROM goals
           WHERE user_id = ? AND archived = 0 ORDER BY name""",
        (user_id,),
    ).fetchall()
    habit_stats = db.execute(
        """SELECT h.name, COUNT(hl.id) logs FROM habits h
           LEFT JOIN habit_logs hl ON hl.habit_id = h.id
           AND hl.date BETWEEN ? AND ?
           WHERE h.user_id = ? GROUP BY h.id, h.name ORDER BY h.name""",
        (start_value, end_value, user_id),
    ).fetchall()
    percent = round(done / total * 100) if total else 0
    return render_template(
        "statistics.html", period=period, start=start, end=today_date,
        total=total, done=done, remaining=total - done, percent=percent,
        category_stats=category_stats, goal_stats=goal_stats,
        habit_stats=habit_stats,
    )


@app.route("/settings")
def settings():
    return redirect(url_for("today"))


@app.errorhandler(400)
def bad_request(error):
    return render_template("errors/404.html"), 400


@app.errorhandler(404)
def not_found(error):
    return render_template("errors/404.html"), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
