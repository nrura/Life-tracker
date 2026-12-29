# LifeTrack – osobisty asystent codzienności i realizacji celów

LifeTrack to pełna aplikacja internetowa do organizowania dnia, zadań, notatek, nawyków i celów. Została przygotowana jako projekt zaliczeniowy na kierunku Analityka Gospodarcza w oparciu o Flask i SQLite.

## Charakterystyka i funkcjonalności

- anonimowy profil tworzony automatycznie w podpisanej sesji przeglądarki,
- izolację zadań, celów, nawyków, kategorii i ustawień pomiędzy sesjami,
- konfigurator pierwszego uruchomienia z możliwością pominięcia,
- dashboard „Dzisiaj” z zadaniami, zaległościami, nawykami i celami,
- miesięczny kalendarz z przejściem do planera dnia,
- planer dzienny z priorytetami, kategoriami i notatkami,
- cele ilościowe, wartościowe, czasowe i inne,
- nawyki z dziennymi wpisami i jednostkami,
- własne i domyślne kategorie,
- statystyki z filtrami, wykresami i eksportem CSV,
- ochronę formularzy przed CSRF, bezpieczne atrybuty cookie i parametryzowane zapytania SQL.

LifeTrack nie wymaga konta, adresu e-mail ani hasła. Przy pierwszej wizycie aplikacja
tworzy anonimowy profil w bazie SQLite i wiąże go z podpisanym, chronionym cookie
przeglądarki. Dane są filtrowane według identyfikatora tego profilu; inne przeglądarki
otrzymują odrębny profil. Nie czyść cookies, jeśli chcesz wrócić do zapisanych danych.
Profile nie są odzyskiwalne po utracie cookie.

Baza pozwala zapisywać cykliczność zadań w polach `recurrence`, `recurrence_interval` i `recurrence_days`. Pełne generowanie przyszłych wystąpień, edycja pojedynczego wystąpienia i zakończenie serii są planowanym dalszym modułem.

## Technologie

Python 3, Flask, Jinja2, SQLite i `sqlite3`, HTML5, CSS3, Bootstrap 5, Bootstrap Icons, JavaScript, Chart.js oraz Werkzeug.

## Architektura

- `app.py` – konfiguracja, routing, sesje i CRUD,
- `database.py` – połączenie SQLite i inicjalizacja schematu,
- `templates/` – szablony Jinja2 dziedziczące po `base.html`,
- `static/css/style.css` – wygląd aplikacji,
- `static/js/app.js` – wykresy Chart.js,
- `tests/` – testy Flask z tymczasową bazą SQLite.

## Schemat bazy danych

- `users 1—N categories/tasks/goals/habits/notes/reminders/settings`,
- `categories 1—N tasks/goals/habits`,
- `goals 1—N goal_entries`,
- `habits 1—N habit_logs`,
- `tasks 1—N task_occurrences`,
- `users 1—1 settings`.

Schemat wykorzystuje klucze główne i obce, ograniczenia `UNIQUE`, indeksy dat oraz usuwanie kaskadowe.

## Instalacja i uruchomienie

Wymagany Python 3.10 lub nowszy.

```bash
pip install -r requirements.txt
python -m flask --app app run --host=0.0.0.0
```

Alternatywnie:

```bash
python app.py
```

Przy pierwszym uruchomieniu baza i domyślne kategorie są tworzone automatycznie.
Wdrożenie powinno używać trwałego, losowego klucza sesji ustawionego w środowisku:

```bash
export LIFETRACK_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
```

Cookie sesji ma domyślnie atrybuty `Secure`, `HttpOnly` i `SameSite=Lax`; aplikację
w środowisku publicznym należy udostępniać przez HTTPS. Dla lokalnego serwera HTTP
można ustawić `LIFETRACK_COOKIE_SECURE=0`. Jeśli `LIFETRACK_SECRET_KEY` nie jest
ustawiony, aplikacja generuje klucz i zachowuje go w tabeli `app_secrets` bazy SQLite,
co utrzymuje sesje pomiędzy restartami.

## Testy

```bash
pytest -q
```

## GitHub Codespaces

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m flask --app app run --host=0.0.0.0 --port=5000
```

Następnie otwórz port `5000`.

## PythonAnywhere

1. Utwórz aplikację webową typu Flask z obsługą HTTPS.
2. Sklonuj repozytorium do katalogu projektu.
3. Utwórz środowisko wirtualne i zainstaluj `requirements.txt`.
4. W WSGI zaimportuj `from app import app as application`.
5. Ustaw stały `LIFETRACK_SECRET_KEY` jako zmienną środowiskową.
6. Przeładuj aplikację. Katalog projektu musi umożliwiać zapis lokalnej bazy SQLite.

## Techniki i moduł analityczny

Kod wykorzystuje funkcje i klasy pomocnicze, type hints, wyjątki, operacje daty i czasu,
instrukcje warunkowe i `match-case`, parametryzowane zapytania SQL oraz dziedziczenie
szablonów Jinja2. Przy aktualizacji starszej bazy ograniczenia pól logowania są
migrowane do postaci opcjonalnej; istniejące profile i dane są zachowywane.

Moduł statystyczny oblicza odsetek wykonanych zadań, ważony wskaźnik priorytetów, liczbę wykonanych i pozostałych zadań, realizację według kategorii oraz zapisane nawyki i cele. Dostępne są okresy tygodniowy, miesięczny, kwartalny, roczny i własny oraz eksport CSV.

## Dalszy rozwój

- automatyczne tworzenie wystąpień zadań cyklicznych,
- edycja jednego wystąpienia i zakończenie serii,
- przypomnienia i opcjonalne powiadomienia przeglądarkowe,
- pełne serie nawyków i najdłuższa seria,
- rozbudowane formularze finansów, zdrowia, nauki i aktywności,
- wykresy liniowe i kwartalne raporty,
- PWA.