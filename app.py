import os
import csv
import io
import secrets
from datetime import date, datetime, timedelta
from functools import wraps
from flask import (Flask, redirect, render_template, request, session,
                   url_for, flash, abort, Response)
from werkzeug.security import generate_password_hash, check_password_hash

from database import get_db, init_db


app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("LIFETRACK_SECRET_KEY", "dev-only-change-me")
app.config["DATABASE"] = "lifetrack.db"
init_db()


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


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.before_request
def csrf_protection() -> None:
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    if request.method == "POST":
        if request.form.get("csrf_token") != session["csrf_token"]:
            abort(400)


@app.context_processor
def template_helpers():
    return {
        "csrf_token": session.get("csrf_token"),
        "today": date.today(),
    }


def seed_categories(db, user_id: int) -> None:
    """Dodaje domyślne kategorie dla nowego użytkownika."""
    for name, color, icon in DEFAULT_CATEGORIES:
        db.execute(
            "INSERT INTO categories (user_id, name, color, icon) VALUES (?, ?, ?, ?)",
            (user_id, name, color, icon),
        )


def owned(db, table: str, item_id: int):
    # Lista białych tabel chroni dynamiczne zapytania przed operacjami na niepowołanych tabelach.
    allowed = {"tasks", "goals", "habits", "categories", "notes", "reminders"}
    if table not in allowed:
        raise ValueError("Nieprawidłowa tabela")
    row = db.execute(
        f"SELECT * FROM {table} WHERE id = ? AND user_id = ?",
        (item_id, session["user_id"]),
    ).fetchone()
    if not row:
        abort(404)
    return row


@app.route("/")
def index():
    if "user_id" not in session:
        return redirect(url_for("login"))
    return redirect(url_for("today"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if len(name) < 2 or len(password) < 8 or "@" not in email:
            flash("Wprowadź poprawne dane. Hasło musi mieć co najmniej 8 znaków.", "danger")
            return render_template("auth/register.html")
        db = get_db()
        try:
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, generate_password_hash(password)),
            )
            user_id = cur.lastrowid
            seed_categories(db, user_id)
            db.execute("INSERT INTO settings (user_id) VALUES (?)", (user_id,))
            db.commit()
        except Exception:
            db.rollback()
            flash("Konto o tym adresie e-mail już istnieje.", "danger")
            return render_template("auth/register.html")
        session["user_id"] = user_id
        session["user_name"] = name
        return redirect(url_for("setup"))
    return render_template("auth/register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            return redirect(url_for("today"))
        flash("Nieprawidłowy e-mail lub hasło.", "danger")
    return render_template("auth/login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/setup", methods=["GET", "POST"])
@login_required
def setup():
    db = get_db()
    categories = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name",
        (session["user_id"],),
    ).fetchall()
    if request.method == "POST":
        goal_name = request.form.get("goal_name", "").strip()
        habit_name = request.form.get("habit_name", "").strip()
        category_id = request.form.get("category_id") or None
        if goal_name:
            db.execute(
                """INSERT INTO goals (user_id, category_id, name, start_date,
                   end_date, unit, target_value, current_value)
                   VALUES (?, ?, ?, ?, ?, 'szt.', 1, 0)""",
                (session["user_id"], category_id, goal_name, date.today().isoformat(),
                 (date.today() + timedelta(days=30)).isoformat()),
            )
        if habit_name:
            db.execute(
                "INSERT INTO habits (user_id, category_id, name) VALUES (?, ?, ?)",
                (session["user_id"], category_id, habit_name),
            )
        db.execute("UPDATE users SET onboarded = 1 WHERE id = ?", (session["user_id"],))
        db.commit()
        flash("Konfiguracja zakończona.", "success")
        return redirect(url_for("today"))
    return render_template("setup.html", categories=categories)


@app.route("/today")
@login_required
def today():
    db = get_db()
    user_id = session["user_id"]
    today_iso = date.today().isoformat()
    tasks = db.execute(
        """SELECT t.*, c.name category_name, c.color category_color
           FROM tasks t LEFT JOIN categories c ON c.id = t.category_id
           WHERE t.user_id = ? AND t.date = ? ORDER BY t.priority DESC, t.time
           """,
        (user_id, today_iso),
    ).fetchall()
    overdue = db.execute(
        """SELECT t.*, c.name category_name, c.color category_color
           FROM tasks t LEFT JOIN categories c ON c.id = t.category_id
           WHERE t.user_id = ? AND t.status != 'wykonane'
           AND t.date < ? ORDER BY t.priority DESC, t.date LIMIT 5""",
        (user_id, today_iso),
    ).fetchall()
    habits = db.execute(
        """SELECT h.*, hl.value as log_value
           FROM habits h LEFT JOIN habit_logs hl
           ON hl.habit_id = h.id AND hl.date = ?
           WHERE h.user_id = ? AND h.active = 1""",
        (today_iso, user_id),
    ).fetchall()
    goals = db.execute(
        "SELECT * FROM goals WHERE user_id = ? AND archived = 0 AND status != 'archiwizowany'"
        " ORDER BY end_date LIMIT 3",
        (user_id,),
    ).fetchall()
    note = db.execute(
        "SELECT * FROM notes WHERE user_id = ? AND date = ?", (user_id, today_iso)
    ).fetchone()
    done_count = sum(t["status"] == "wykonane" for t in tasks)
    completion = round(done_count / len(tasks) * 100) if tasks else 0
    return render_template(
        "today.html", tasks=tasks, overdue=overdue, habits=habits, goals=goals,
        note=note, done_count=done_count, completion=completion,
    )


@app.route("/calendar")
@login_required
def calendar():
    month = request.args.get("month", date.today().strftime("%Y-%m"))
    try:
        first = datetime.strptime(month + "-01", "%Y-%m-%d").date()
    except ValueError:
        first = date.today().replace(day=1)
    db = get_db()
    tasks = db.execute(
        """SELECT t.*, c.name category_name, c.color category_color
           FROM tasks t LEFT JOIN categories c ON c.id = t.category_id
           WHERE t.user_id = ? AND t.date >= ? AND t.date <= ?""",
        (session["user_id"], first.isoformat(),
         (first.replace(year=first.year + (first.month == 12),
                        month=1 if first.month == 12 else first.month + 1) - timedelta(days=1)).isoformat()),
    ).fetchall()
    prev_month = (first - timedelta(days=1)).replace(day=1)
    next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    days_in_month = (next_month - first).days
    return render_template(
        "calendar.html", month=first, tasks=tasks,
        prev_month=prev_month, next_month=next_month,
        days_in_month=days_in_month,
    )


@app.route("/planner", methods=["GET", "POST"])
@login_required
def planner():
    db = get_db()
    selected = request.args.get("date", date.today().isoformat())
    try:
        selected_date = datetime.strptime(selected, "%Y-%m-%d").date()
    except ValueError:
        selected_date = date.today()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Nazwa zadania jest wymagana.", "danger")
        else:
            recurrence = request.form.get("recurrence", "none")
            db.execute(
                """INSERT INTO tasks
                   (user_id, category_id, goal_id, name, description, date, time,
                    due_date, priority, status, reminder, recurrence, recurrence_days,
                    recurrence_interval)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'zaplanowane', ?, ?, ?, ?)""",
                (session["user_id"],
                 request.form.get("category_id") or None,
                 request.form.get("goal_id") or None,
                 name, request.form.get("description", "").strip(),
                 selected_date.isoformat(), request.form.get("time") or None,
                 request.form.get("due_date") or None,
                 int(request.form.get("priority", 2)),
                 request.form.get("reminder") or None,
                 recurrence,
                 request.form.get("recurrence_days") or None,
                 int(request.form.get("recurrence_interval", 1))),
            )
            db.commit()
            flash("Zadanie dodane.", "success")
            return redirect(url_for("planner", date=selected_date.isoformat()))

    priority = request.args.get("priority")
    category_id = request.args.get("category")
    query = """SELECT t.*, c.name category_name, c.color category_color
               FROM tasks t LEFT JOIN categories c ON c.id = t.category_id
               WHERE t.user_id = ? AND t.date = ?"""
    params = [session["user_id"], selected_date.isoformat()]
    if priority:
        query += " AND t.priority = ?"
        params.append(priority)
    if category_id:
        query += " AND t.category_id = ?"
        params.append(category_id)
    query += " ORDER BY t.priority DESC, t.time"
    tasks = db.execute(query, params).fetchall()
    categories = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name",
        (session["user_id"],),
    ).fetchall()
    goals = db.execute(
        "SELECT * FROM goals WHERE user_id = ? AND archived = 0",
        (session["user_id"],),
    ).fetchall()
    note = db.execute(
        "SELECT * FROM notes WHERE user_id = ? AND date = ?",
        (session["user_id"], selected_date.isoformat()),
    ).fetchone()
    return render_template("planner.html", tasks=tasks, categories=categories,
                           goals=goals, selected_date=selected_date, note=note)


@app.route("/tasks/<int:task_id>/status", methods=["POST"])
@login_required
def task_status(task_id):
    db = get_db()
    owned(db, "tasks", task_id)
    status = request.form.get("status", "wykonane")
    db.execute("UPDATE tasks SET status = ? WHERE id = ?", (status, task_id))
    db.commit()
    return redirect(request.referrer or url_for("today"))


@app.route("/tasks/<int:task_id>/delete", methods=["POST"])
@login_required
def task_delete(task_id):
    db = get_db()
    owned(db, "tasks", task_id)
    db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    db.commit()
    flash("Zadanie usunięte.", "success")
    return redirect(request.referrer or url_for("planner"))


@app.route("/notes/save", methods=["POST"])
@login_required
def notes_save():
    db = get_db()
    note_date = request.form.get("date", date.today().isoformat())
    content = request.form.get("content", "").strip()
    db.execute(
        """INSERT INTO notes (user_id, date, content) VALUES (?, ?, ?)
           ON CONFLICT(user_id, date) DO UPDATE SET content = excluded.content""",
        (session["user_id"], note_date, content),
    )
    db.commit()
    flash("Notatka zapisana.", "success")
    return redirect(request.referrer or url_for("today"))


@app.route("/quick/task", methods=["POST"])
@login_required
def quick_task():
    name = request.form.get("name", "").strip()
    if not name:
        flash("Wpisz nazwę zadania.", "danger")
        return redirect(url_for("today"))
    db = get_db()
    db.execute(
        "INSERT INTO tasks (user_id, name, date, priority) VALUES (?, ?, ?, 3)",
        (session["user_id"], name, date.today().isoformat()),
    )
    db.commit()
    flash("Dodano zadanie na dziś.", "success")
    return redirect(url_for("today"))


@app.route("/goals", methods=["GET", "POST"])
@login_required
def goals():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        target = request.form.get("target_value")
        if not name or not target:
            flash("Nazwa i wartość docelowa są wymagane.", "danger")
        else:
            db.execute(
                """INSERT INTO goals
                   (user_id, category_id, name, description, goal_type, start_date,
                    end_date, unit, initial_value, target_value, current_value)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (session["user_id"], request.form.get("category_id") or None,
                 name, request.form.get("description", "").strip(),
                 request.form.get("goal_type", "ilościowy"),
                 request.form.get("start_date", date.today().isoformat()),
                 request.form.get("end_date") or None,
                 request.form.get("unit", "szt."),
                 float(request.form.get("initial_value", 0)),
                 float(target),
                 float(request.form.get("current_value", request.form.get("initial_value", 0)))) ,
            )
            db.commit()
            flash("Cel został utworzony.", "success")
            return redirect(url_for("goals"))
    items = db.execute(
        """SELECT g.*, c.name category_name, c.color category_color
           FROM goals g LEFT JOIN categories c ON c.id = g.category_id
           WHERE g.user_id = ? ORDER BY g.archived, g.end_date""",
        (session["user_id"],),
    ).fetchall()
    categories = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name",
        (session["user_id"],),
    ).fetchall()
    return render_template("goals.html", goals=items, categories=categories)


@app.route("/goals/<int:goal_id>/progress", methods=["POST"])
@login_required
def goal_progress(goal_id):
    db = get_db()
    owned(db, "goals", goal_id)
    value = float(request.form.get("value", 0))
    note = request.form.get("note", "").strip()
    db.execute(
        "INSERT INTO goal_entries (goal_id, value, note, entry_date) VALUES (?, ?, ?, ?)",
        (goal_id, value, note, date.today().isoformat()),
    )
    db.execute(
        "UPDATE goals SET current_value = current_value + ? WHERE id = ?",
        (value, goal_id),
    )
    db.commit()
    flash("Postęp celu zarejestrowany.", "success")
    return redirect(url_for("goals"))


@app.route("/goals/<int:goal_id>/archive", methods=["POST"])
@login_required
def goal_archive(goal_id):
    db = get_db()
    owned(db, "goals", goal_id)
    db.execute(
        "UPDATE goals SET archived = 1, status = 'archiwizowany' WHERE id = ?",
        (goal_id,),
    )
    db.commit()
    return redirect(url_for("goals"))


@app.route("/habits", methods=["GET", "POST"])
@login_required
def habits():
    db = get_db()
    today_iso = date.today().isoformat()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name:
            db.execute(
                """INSERT INTO habits (user_id, category_id, name, habit_type, target_value, unit)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (session["user_id"], request.form.get("category_id") or None, name,
                 request.form.get("habit_type", "ogólny"),
                 request.form.get("target_value") or None,
                 request.form.get("unit") or None),
            )
            db.commit()
            flash("Nawyk dodany.", "success")
        return redirect(url_for("habits"))
    items = db.execute(
        """SELECT h.*, c.name category_name, c.color category_color,
                  hl.value log_value
           FROM habits h LEFT JOIN categories c ON c.id = h.category_id
           LEFT JOIN habit_logs hl ON hl.habit_id = h.id AND hl.date = ?
           WHERE h.user_id = ? AND h.active = 1 ORDER BY h.name""",
        (today_iso, session["user_id"]),
    ).fetchall()
    categories = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name",
        (session["user_id"],),
    ).fetchall()
    return render_template("habits.html", habits=items, categories=categories)


@app.route("/habits/<int:habit_id>/log", methods=["POST"])
@login_required
def habit_log(habit_id):
    db = get_db()
    row = db.execute(
        "SELECT * FROM habits WHERE id = ? AND user_id = ?",
        (habit_id, session["user_id"]),
    ).fetchone()
    if not row:
        abort(404)
    value = float(request.form.get("value", 1))
    db.execute(
        """INSERT INTO habit_logs (habit_id, date, value, note) VALUES (?, ?, ?, ?)
           ON CONFLICT(habit_id, date) DO UPDATE SET value = excluded.value,
           note = excluded.note""",
        (habit_id, date.today().isoformat(), value, request.form.get("note", "").strip()),
    )
    db.commit()
    flash("Dzisiejszy nawyk zapisany.", "success")
    return redirect(url_for("habits"))


@app.route("/categories", methods=["GET", "POST"])
@login_required
def categories():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name:
            db.execute(
                "INSERT INTO categories (user_id, name, color, icon) VALUES (?, ?, ?, ?)",
                (session["user_id"], name, request.form.get("color", "#7A9B76"),
                 request.form.get("icon", "bi-circle")),
            )
            db.commit()
            flash("Kategoria dodana.", "success")
        return redirect(url_for("categories"))
    items = db.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name",
        (session["user_id"],),
    ).fetchall()
    return render_template("categories.html", categories=items)


@app.route("/statistics")
@login_required
def statistics():
    db = get_db()
    user_id = session["user_id"]
    period = request.args.get("period", "month")
    end = date.today()
    match period:
        case "week":
            start = end - timedelta(days=7)
        case "quarter":
            start = end - timedelta(days=90)
        case "year":
            start = end - timedelta(days=365)
        case _:
            start = end.replace(day=1)
    start_param = request.args.get("start", start.isoformat())
    end_param = request.args.get("end", end.isoformat())
    try:
        start = datetime.strptime(start_param, "%Y-%m-%d").date()
        end = datetime.strptime(end_param, "%Y-%m-%d").date()
    except ValueError:
        start, end = date.today().replace(day=1), date.today()

    summary = db.execute(
        """SELECT COUNT(*) total,
                  SUM(CASE WHEN status = 'wykonane' THEN 1 ELSE 0 END) done
           FROM tasks WHERE user_id = ? AND date BETWEEN ? AND ?""",
        (user_id, start.isoformat(), end.isoformat()),
    ).fetchone()
    category_stats = db.execute(
        """SELECT c.name, c.color,
                  COUNT(t.id) total,
                  SUM(CASE WHEN t.status = 'wykonane' THEN 1 ELSE 0 END) done
           FROM tasks t JOIN categories c ON c.id = t.category_id
           WHERE t.user_id = ? AND t.date BETWEEN ? AND ?
           GROUP BY c.id, c.name, c.color ORDER BY total DESC""",
        (user_id, start.isoformat(), end.isoformat()),
    ).fetchall()
    habit_stats = db.execute(
        """SELECT h.name, COUNT(hl.id) logs,
                  COALESCE(MAX(hl.value), 0) max_value
           FROM habits h LEFT JOIN habit_logs hl ON hl.habit_id = h.id
           WHERE h.user_id = ? AND hl.date BETWEEN ? AND ?
           GROUP BY h.id, h.name""",
        (user_id, start.isoformat(), end.isoformat()),
    ).fetchall()
    goal_stats = db.execute(
        """SELECT g.name, g.current_value, g.target_value, g.unit,
                  c.name category_name
           FROM goals g LEFT JOIN categories c ON c.id = g.category_id
           WHERE g.user_id = ?""",
        (user_id,),
    ).fetchall()
    total = summary["total"] or 0
    done = summary["done"] or 0
    percent = round(done / total * 100) if total else 0
    weighted = db.execute(
        """SELECT COALESCE(SUM(CASE WHEN status='wykonane' THEN priority ELSE 0 END), 0)
                  / NULLIF(SUM(priority), 0) weighted
           FROM tasks WHERE user_id = ? AND date BETWEEN ? AND ?""",
        (user_id, start.isoformat(), end.isoformat()),
    ).fetchone()["weighted"]
    weighted_percent = round((weighted or 0) * 100)
    return render_template(
        "statistics.html", period=period, start=start, end=end,
        total=total, done=done, percent=percent,
        weighted_percent=weighted_percent,
        category_stats=category_stats, habit_stats=habit_stats,
        goal_stats=goal_stats,
    )


@app.route("/statistics/export")
@login_required
def statistics_export():
    db = get_db()
    start = request.args.get("start", date.today().replace(day=1).isoformat())
    end = request.args.get("end", date.today().isoformat())
    rows = db.execute(
        """SELECT t.date, t.name, t.status, t.priority, c.name category
           FROM tasks t LEFT JOIN categories c ON c.id = t.category_id
           WHERE t.user_id = ? AND t.date BETWEEN ? AND ?
           ORDER BY t.date, t.priority DESC""",
        (session["user_id"], start, end),
    ).fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Data", "Zadanie", "Status", "Priorytet", "Kategoria"])
    for row in rows:
        writer.writerow([row["date"], row["name"], row["status"], row["priority"], row["category"]])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=lifetrack_statystyki.csv"},
    )


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    db = get_db()
    if request.method == "POST":
        db.execute(
            """INSERT INTO settings (user_id, reminder_minutes, theme)
               VALUES (?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET reminder_minutes = excluded.reminder_minutes,
               theme = excluded.theme""",
            (session["user_id"], int(request.form.get("reminder_minutes", 30)),
             request.form.get("theme", "jasny")),
        )
        db.commit()
        flash("Ustawienia zapisane.", "success")
        return redirect(url_for("settings"))
    values = db.execute(
        "SELECT * FROM settings WHERE user_id = ?", (session["user_id"],)
    ).fetchone()
    return render_template("settings.html", settings=values)


@app.errorhandler(400)
def bad_request(error):
    flash("Niepoprawne żądanie formularza.", "danger")
    return redirect(request.referrer or url_for("today")), 400


@app.errorhandler(404)
def not_found(error):
    return render_template("errors/404.html"), 404


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000)
