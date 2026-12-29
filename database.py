# Ten plik odpowiada za warstwę danych aplikacji LifeTrack.
# sqlite3 jest wbudowaną biblioteką Pythona — pozwala tworzyć i wykonywać
# zapytania SQLite bez instalowania zewnętrznego serwera bazodanowego.
import sqlite3
from pathlib import Path


# Ścieżka do pliku bazy jest względna do lokalizacji tego pliku, więc aplikacja
# działa tak samo niezależnie od bieżącego katalogu uruchomienia.
DATABASE = Path(__file__).resolve().parent / "lifetrack.db"


def get_db() -> sqlite3.Connection:
    """Tworzy połączenie SQLite i włącza pełną obsługę kluczy obcych.

    Argumentów nie przyjmuje — wybiera stałą ścieżkę DATABASE.
    Zwraca obiekt sqlite3.Connection, w którym row_factory pozwala odczytywać
    kolumny po nazwie (np. wiersz["name"]). Po użyciu połączenie należy zamknąć.
    """
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    """Tworzy lub uzupełnia strukturę tabel przy każdym uruchomieniu.

    Instrukcja CREATE TABLE IF NOT EXISTS jest operacją definiującą schemat:
    nie usuwa istniejących danych, tylko tworzy brakujące obiekty. Migracje
    sprawdzają nazwy kolumn i dodają nowe pola, aby zachować dane poprzednich
    wersji aplikacji.
    """
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE,
            password_hash TEXT,
            onboarded INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            name TEXT NOT NULL,
            color TEXT NOT NULL DEFAULT '#7A9B76',
            icon TEXT NOT NULL DEFAULT 'bi-circle',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category_id INTEGER,
            goal_id INTEGER,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            date TEXT NOT NULL,
            time TEXT,
            due_date TEXT,
            priority INTEGER NOT NULL DEFAULT 2,
            status TEXT NOT NULL DEFAULT 'zaplanowane',
            reminder TEXT,
            recurrence TEXT NOT NULL DEFAULT 'none',
            recurrence_days TEXT,
            recurrence_interval INTEGER NOT NULL DEFAULT 1,
            series_id INTEGER,
            occurrence_date TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL,
            FOREIGN KEY (goal_id) REFERENCES goals(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS task_occurrences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'zaplanowane',
            UNIQUE(task_id, date),
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS goals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category_id INTEGER,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            goal_type TEXT NOT NULL DEFAULT 'ilościowy',
            start_date TEXT NOT NULL,
            end_date TEXT,
            unit TEXT NOT NULL DEFAULT 'szt.',
            initial_value REAL NOT NULL DEFAULT 0,
            target_value REAL NOT NULL,
            current_value REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'aktywny',
            archived INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS goal_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            goal_id INTEGER NOT NULL,
            value REAL NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            entry_date TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            genre TEXT NOT NULL DEFAULT '',
            author TEXT NOT NULL DEFAULT '',
            savings_type TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (goal_id) REFERENCES goals(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS habits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category_id INTEGER,
            name TEXT NOT NULL,
            habit_type TEXT NOT NULL DEFAULT 'ogólny',
            target_value REAL,
            unit TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS habit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            habit_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            value REAL NOT NULL DEFAULT 1,
            note TEXT NOT NULL DEFAULT '',
            UNIQUE(habit_id, date),
            FOREIGN KEY (habit_id) REFERENCES habits(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task_id INTEGER,
            title TEXT NOT NULL,
            remind_at TEXT NOT NULL,
            read INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            UNIQUE(user_id, date)
        );
        CREATE TABLE IF NOT EXISTS settings (
            user_id INTEGER PRIMARY KEY,
            reminder_minutes INTEGER NOT NULL DEFAULT 30,
            theme TEXT NOT NULL DEFAULT 'jasny',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS app_secrets (
            name TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_tasks_user_date ON tasks(user_id, date);
        CREATE INDEX IF NOT EXISTS idx_goal_entries_goal_date ON goal_entries(goal_id, entry_date);
        CREATE INDEX IF NOT EXISTS idx_habit_logs_date ON habit_logs(habit_id, date);
        """)
        columns = {
            row["name"]: row["notnull"]
            for row in db.execute("PRAGMA table_info(users)").fetchall()
        }
        if columns.get("email") or columns.get("password_hash"):
            db.execute("PRAGMA foreign_keys = OFF")
            try:
                db.execute("BEGIN")
                db.execute("""
                    CREATE TABLE users_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        email TEXT UNIQUE,
                        password_hash TEXT,
                        onboarded INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                db.execute("""
                    INSERT INTO users_new (id, name, email, password_hash, onboarded, created_at)
                    SELECT id, name, email, password_hash, onboarded, created_at FROM users
                """)
                db.execute("DROP TABLE users")
                db.execute("ALTER TABLE users_new RENAME TO users")
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.execute("PRAGMA foreign_keys = ON")

        # Migracja dodaje pola specyficzne dla kategorii do istniejącej historii
        # realizacji. PRAGMA table_info zwraca kolumny starego schematu; ALTER TABLE
        # dopisuje brakujące kolumny bez kasowania dotychczasowych wpisów.
        goal_entry_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(goal_entries)").fetchall()
        }
        for column_name in ("title", "genre", "author", "savings_type"):
            if column_name not in goal_entry_columns:
                db.execute(
                    f"ALTER TABLE goal_entries ADD COLUMN {column_name} TEXT NOT NULL DEFAULT ''"
                )
