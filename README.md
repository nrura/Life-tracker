# LifeTrack

LifeTrack to prosty planer dnia i realizacji celów przygotowany jako projekt
studencki. Aplikacja używa anonimowego profilu przeglądarki — nie wymaga rejestracji,
logowania, adresu e-mail ani hasła.

## Główne zakładki

- **Dzisiaj** — zadania na bieżący dzień, priorytety, kategorie, postęp wykonania,
  zbliżające się terminy, nawyki i notatka dzienna.
- **Kalendarz** — widok miesiąca, przechodzenie między miesiącami i plan wybranego
  dnia. Zadania mogą powtarzać się codziennie lub w wybrane dni tygodnia; każde
  wystąpienie ma osobny status.
- **Cele i nawyki** — jeden prosty formularz, gotowe propozycje, dodawanie postępów,
  paski realizacji, odhaczanie nawyków i historia ich wykonania.
- **Statystyki** — wykonanie zadań, postęp celów i historia nawyków w okresie
  tygodnia, miesiąca lub roku. Widok używa maksymalnie trzech wykresów Chart.js.

Wbudowane kategorie można uzupełniać własnymi. Aplikacja nie implementuje
powiadomień push, zewnętrznych API ani osobnych modułów tematycznych.

## Technologie

Python 3.10+, Flask, SQLite (`sqlite3`), SQL, Jinja2, HTML, CSS, Bootstrap 5,
Bootstrap Icons i Chart.js.

## Uruchomienie

```bash
pip install -r requirements.txt
LIFETRACK_COOKIE_SECURE=0 python -m flask --app app run
```

`LIFETRACK_COOKIE_SECURE=0` jest przeznaczone wyłącznie do lokalnego serwera HTTP.
W publicznym wdrożeniu użyj HTTPS i pozostaw bezpieczne cookie włączone
(domyślnie `Secure`). Ustaw trwały, losowy klucz sesji:

```bash
export LIFETRACK_SECRET_KEY="wygenerowany-losowy-klucz"
```

Jeżeli klucz nie jest podany, aplikacja zapisze wygenerowany klucz w SQLite.
Baza `lifetrack.db` i domyślne kategorie tworzą się automatycznie.

## Dane i prywatność

Każda przeglądarka otrzymuje odrębny anonimowy profil, wskazywany przez podpisane
cookie sesji (`HttpOnly`, `SameSite=Lax`). Zapytania ograniczają dane do identyfikatora
tego profilu. Wyczyść cookies tylko wtedy, gdy chcesz rozpocząć nowy profil; utraconego
profilu nie można odzyskać. Aktualizacja schematu zachowuje istniejących użytkowników
i ich zapisane zadania, cele, nawyki oraz notatki.

## Struktura projektu

- `app.py` — konfiguracja Flask, anonimowe sesje, routing, walidacja i operacje CRUD.
- `database.py` — połączenie SQLite, schemat i migracja starszych profili.
- `templates/` — strony Jinja2 dziedziczące po `base.html`.
- `static/css/style.css` — wygląd szałwiowy i kremowy.
- `static/js/app.js` — maksymalnie trzy wykresy statystyk.
- `tests/` — testy routingu, izolacji danych, zadań, cykliczności, celów i nawyków.

## Testy

```bash
pytest -q
```
