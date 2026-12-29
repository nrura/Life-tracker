# Ten plik odpowiada za połączenie z lokalną bazą SQLite i schemat jej tabel.
# sqlite3 jest częścią standardowej biblioteki Pythona i wykonuje SQL bez
# osobnego serwera. pathlib.Path składa ścieżkę pliku przenośnie (bez ręcznego
# łączenia separatorów systemowych).
import sqlite3
from pathlib import Path


# Plik bazy znajduje się przy tym module, a nie w katalogu, z którego
# przypadkowo uruchomiono aplikację. Testy mogą podmienić tę stałą na plik tymczasowy.
DATABASE = Path(__file__).resolve().parent / "lifetrack.db"


def get_db() -> sqlite3.Connection:
    """Tworzy połączenie SQLite i włącza pełną obsługę kluczy obcych.

    Argumentów nie przyjmuje — wybiera stałą ścieżkę DATABASE.
    Zwraca obiekt sqlite3.Connection, w którym row_factory pozwala odczytywać
    kolumny po nazwie (np. wiersz["name"]). Po użyciu połączenie należy zamknąć.
    """
    # connect otwiera plik lub tworzy go, jeśli jeszcze nie istnieje.
    connection = sqlite3.connect(DATABASE)
    # Row pozwala używać nazw kolumn, co czytelniejsze i bezpieczniejsze
    # względem zmian kolejności kolumn niż odwoływanie się wyłącznie indeksem.
    connection.row_factory = sqlite3.Row
    # SQLite domyślnie nie egzekwuje kluczy obcych dla nowego połączenia.
    # Włączamy je tutaj, aby ON DELETE CASCADE/SET NULL działały przy każdym użyciu.
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    """Tworzy lub uzupełnia strukturę tabel przy każdym uruchomieniu.

    Instrukcja CREATE TABLE IF NOT EXISTS jest operacją definiującą schemat:
    nie usuwa istniejących danych, tylko tworzy brakujące obiekty. Migracje
    sprawdzają nazwy kolumn i dodają nowe pola, aby zachować dane poprzednich
    wersji aplikacji.

    Argumenty: brak. Zwraca: None; tworzy tabele/indeksy i migruje stary schemat.
    """
    # Menedżer kontekstu połączenia zatwierdza transakcję przy sukcesie i wycofuje
    # ją przy wyjątku. get_db ustawia row_factory, więc także PRAGMA zwraca wiersze
    # dostępne po nazwie kolumny.
    with get_db() as db:
        # Tabele reprezentują osobne encje. INTEGER PRIMARY KEY AUTOINCREMENT
        # tworzy identyfikator rekordu, a FOREIGN KEY wiąże go z rekordem nadrzędnym.
        # ON DELETE CASCADE usuwa dane zależne razem z właścicielem; SET NULL
        # zachowuje zadanie/cel po usunięciu kategorii, ale odłącza kategorię.
        db.executescript("""
        -- Profil ma unikalny klucz główny. Pola logowania są opcjonalne, bo
        -- aktualna aplikacja używa anonimowych profili przeglądarki.
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE,
            password_hash TEXT,
            onboarded INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        -- Kategorie należą do profilu; NULL user_id pozwala zachować zgodność
        -- schematu ze starszymi kategoriami współdzielonymi.
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            name TEXT NOT NULL,
            color TEXT NOT NULL DEFAULT '#7A9B76',
            icon TEXT NOT NULL DEFAULT 'bi-circle',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        -- Zadanie należy do użytkownika; kategoria i cel są opcjonalnymi
        -- powiązaniami. Daty przechowujemy jako tekst ISO yyyy-mm-dd, aby SQLite
        -- mogło porównywać je zakresowo i aplikacja mogła je parsować w Pythonie.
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
        -- Każdy cykliczny termin może mieć własny status; UNIQUE(task_id, date)
        -- zabrania dwóch statusów tego samego wystąpienia. Usunięcie zadania
        -- kaskadowo usuwa jego historię.
        CREATE TABLE IF NOT EXISTS task_occurrences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'zaplanowane',
            UNIQUE(task_id, date),
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        );
        -- Cel jest własnością użytkownika. current_value to bieżąca suma historii,
        -- natomiast target_value to oczekiwana wartość; wpisy źródłowe są w goal_entries.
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
        -- Każdy wpis historii wskazuje jeden cel. Relacja jeden-do-wielu pozwala
        -- dodać, poprawić lub usunąć pojedynczy postęp i ponownie go zsumować.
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
        -- Nawyki należą do użytkownika; category_id może być pusty. active
        -- pozwala ukryć nawyk bez kasowania jego historii logów.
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
        -- Unikalność nawyku i daty zapewnia najwyżej jeden log dziennie.
        CREATE TABLE IF NOT EXISTS habit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            habit_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            value REAL NOT NULL DEFAULT 1,
            note TEXT NOT NULL DEFAULT '',
            UNIQUE(habit_id, date),
            FOREIGN KEY (habit_id) REFERENCES habits(id) ON DELETE CASCADE
        );
        -- Przypomnienia mogą wskazywać zadanie; usunięcie profilu lub zadania
        -- automatycznie usuwa powiązane powiadomienie.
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
        -- Klucz UNIQUE(user_id, date) pozwala przechowywać jedną notatkę na dzień
        -- i używać INSERT ... ON CONFLICT do jej późniejszej aktualizacji.
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            UNIQUE(user_id, date)
        );
        -- Ustawienia mają user_id jako klucz główny, więc profil ma jeden zestaw
        -- ustawień; jest to zarazem klucz obcy do users.id.
        CREATE TABLE IF NOT EXISTS settings (
            user_id INTEGER PRIMARY KEY,
            reminder_minutes INTEGER NOT NULL DEFAULT 30,
            theme TEXT NOT NULL DEFAULT 'jasny',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        -- Sekrety aplikacji są indeksowane nazwą, np. session_signing dla Flask.
        CREATE TABLE IF NOT EXISTS app_secrets (
            name TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        -- Indeksy przyspieszają filtrowanie po właścicielu/dacie i po celu/dacie;
        -- nie zmieniają wyników zapytań, a tylko skracają wyszukiwanie.
        CREATE INDEX IF NOT EXISTS idx_tasks_user_date ON tasks(user_id, date);
        CREATE INDEX IF NOT EXISTS idx_goal_entries_goal_date ON goal_entries(goal_id, entry_date);
        CREATE INDEX IF NOT EXISTS idx_habit_logs_date ON habit_logs(habit_id, date);
        """)
        # PRAGMA table_info opisuje kolumny users. notnull=1 przy email/password
        # hash oznacza stary schemat z obowiązkowym logowaniem; nowa wersja
        # przebudowuje tabelę, aby zachować rekordy, lecz dopuścić profil anonimowy.
        columns = {
            row["name"]: row["notnull"]
            for row in db.execute("PRAGMA table_info(users)").fetchall()
        }
        if columns.get("email") or columns.get("password_hash"):
            # SQLite nie pozwala usuwać ograniczeń NOT NULL przez prosty ALTER.
            # Wyłączamy sprawdzanie kluczy obcych tylko na czas kontrolowanej
            # przebudowy tabeli, a operacje wykonujemy w jednej transakcji.
            db.execute("PRAGMA foreign_keys = OFF")
            try:
                # BEGIN rozpoczyna migrację; nowa tabela ma docelowy schemat.
                db.execute("BEGIN")
                # Kopiujemy wszystkie kolumny i identyfikatory, dzięki czemu
                # istniejące profile oraz powiązania innych tabel nie tracą danych.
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
                # Sukces zatwierdza całą przebudowę jako jeden krok.
                db.commit()
            except Exception:
                # W razie dowolnego błędu przywracamy stan sprzed migracji,
                # a następnie ponownie zgłaszamy wyjątek zamiast go ukrywać.
                db.rollback()
                raise
            finally:
                # Przywracamy kontrolę relacji również po błędzie migracji.
                db.execute("PRAGMA foreign_keys = ON")

        # Migracja dodaje pola specyficzne dla kategorii do istniejącej historii
        # realizacji. PRAGMA table_info zwraca kolumny starego schematu; ALTER TABLE
        # dopisuje brakujące kolumny bez kasowania dotychczasowych wpisów.
        # Odczyt nazw istniejących pól pozwala bezpiecznie uzupełniać starsze
        # bazy, nie dodając ponownie kolumn już obecnych.
        goal_entry_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(goal_entries)").fetchall()
        }
        for column_name in ("title", "genre", "author", "savings_type"):
            if column_name not in goal_entry_columns:
                # Nazwa pola pochodzi z powyższej stałej listy, a nie z wejścia
                # użytkownika; wartości domyślne zachowują poprawność dawnych wpisów.
                db.execute(
                    f"ALTER TABLE goal_entries ADD COLUMN {column_name} TEXT NOT NULL DEFAULT ''"
                )
