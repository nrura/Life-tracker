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

## Omówienie kodu i zastosowanych technik programistycznych

### Struktura aplikacji i routing Flask

Plik `app.py` tworzy obiekt `Flask`, a dekoratory `@app.route(...)` łączą adres
URL z funkcją języka Python. Metoda `GET` służy zwykle do wyświetlenia strony,
a `POST` do przesłania danych formularza. Przykłady: `/planner` obsługuje oba
rodzaje żądań, natomiast `/tasks/<id>/status` oczekuje `POST`, bo zmienia stan
bazy. Parametr `<int:task_id>` przekazuje liczbę z adresu do argumentu funkcji.

Szablony Jinja2 dziedziczą po `base.html` dzięki `{% extends "base.html" %}`.
Bloki `block title` i `block content` wypełniają wspólną strukturę strony.
Zmienne przekazane przez `render_template(...)`, np. `tasks` lub `categories`,
są dostępne w HTML. Instrukcje `{% for %}` i `{% if %}` tworzą listy i warunki.
Wspólne pola zadań znajdują się w `_task_form_fields.html` i są używane przez
formularze dodawania oraz edycji dzięki `include`.

### Baza SQLite i relacje

`database.py` otwiera plik `lifetrack.db` przez wbudowaną bibliotekę `sqlite3`.
Tabele mają klucze główne `id`; pola `user_id`, `category_id`, `goal_id` i
`task_id` są kluczami obcymi, które odnoszą rekordy do innych tabel. Przykładowo
wpis realizacji (`goal_entries`) należy do celu przez `goal_id`, a usunięcie celu
powoduje usunięcie jego wpisów dzięki `ON DELETE CASCADE`. Dane użytkownika są
dodatkowo izolowane w zapytaniach przez `WHERE user_id = ?`.

Parametry `?` to podstawowa forma parametryzowanego zapytania SQL. Chroni dane
przed wstrzykiwaniem SQL i pozwala oddzielić treść użytkownika od poleceń bazy.
Operacje CRUD oznaczają: tworzenie przez `INSERT`, odczyt przez `SELECT`,
aktualizację przez `UPDATE` i usunięcie przez `DELETE`. Migracja w `init_db()`
dopisuje brakujące kolumny i nie usuwa istniejących rekordów.

### Daty i formularze

Daty są zapisywane jako tekst w formacie ISO `rrrr-mm-dd`, co pozwala
porównywać je w SQLite i łatwo przekazywać do pól `type="date"`. Data
rozpoczęcia celu jest ustawiana na bieżący dzień. Tydzień to 7 dni, miesiąc,
kwartał i rok są dodawane jako miesiące kalendarzowe. Funkcja
`add_calendar_months()` wybiera najmniejszy z dnia początkowego i ostatniego
dnia miesiąca docelowego, dlatego 31 stycznia może przejść na 28 lub 29 lutego.

W zadaniu godzina jest opcjonalna. Gdy pole jest puste, `save_task()` zapisuje
wartość `NULL`, a widok pokazuje „Bez określonej godziny” zamiast wymyślonej
godziny bieżącej.

### Zadania cykliczne

Model zapisuje jeden rekord serii w tabeli `tasks`. Funkcja `tasks_for_range()`
algorytmicznie generuje wystąpienia na wybrany zakres: dla codziennych zadań
dodaje każdy dzień, a dla tygodniowych sprawdza `isoweekday()` względem
`recurrence_days`. Status dnia osobnego wystąpienia jest trzymany w
`task_occurrences`, co pozwala oznaczyć jeden poniedziałek jako wykonany bez
zmiany wszystkich pozostałych dni. Tabela ma unikalną parę `task_id, date`,
więc powtórne zapisanie statusu aktualizuje ten sam rekord, a nie tworzy duplikatu.

### Realizacje celów i statystyki

Każdy postęp jest osobnym wpisem w `goal_entries`. Po dodaniu, edycji lub
usunięciu aplikacja wykonuje funkcję agregującą `SUM(value)`, zapisuje sumę do
`goals.current_value` i odtwarza procent jako `current_value / target_value * 100`.
Dla kategorii Czytanie i Finanse formularz dodatkowo zapisuje tytuł, autora,
gatunek lub rodzaj oszczędności. Te dane nie tworzą zadań w planerze.

Statystyki pobierają dane SQL i przekazują do Jinja2 etykiety oraz wartości.
Szablon umieszcza je jako JSON w elementach `<script type="application/json">`,
a JavaScript w `static/js/app.js` odczytuje JSON i przekazuje dane do trzech
wykresów Chart.js.

### JavaScript i Bootstrap

JavaScript obsługuje zmianę listy powtarzalności i automatyczne obliczanie daty
końca celu. Instrukcje warunkowe sprawdzają wybór użytkownika, a zdarzenia
`change` uruchamiają funkcje po zmianie pola formularza. Bootstrap dostarcza klasy
`card`, `btn`, `form-control`, `modal` i `collapse` oraz responsywny układ siatki.
Bootstrap nie zna naszej bazy — tylko prezentuje formularze i obsługuje interakcje,
natomiast decyzje i zapis danych wykonuje Flask.

### Bezpieczeństwo i walidacja

Każdy formularz przesyła token CSRF; serwer porównuje go z podpisaną sesją.
Sesja anonymous przechowuje `user_id` generowany przez aplikację, a nie id
przesłane w formularzu. Formularzów nie ufamy: sprawdzane są wymagane nazwy,
liczby, zakresy priorytetów i formaty dat. Błędne ID zwracają stronę 404,
a błędne dane formularza są obsługiwane komunikatami flash.

### Przykładowe pytania egzaminacyjne

**Dlaczego Flask używa metod GET i POST?**
GET pobiera stronę lub dane, POST przesyła dane, które prowadzą do zmiany
rekordów w bazie. Dzięki temu adres URL i intencja operacji są czytelne.

**Jak działa dziedziczenie szablonów Jinja2?**
Każda strona rozszerza `base.html`, korzystając ze wspólnego nagłówka, panelu
nawigacji i sekcji treści. To ogranicza powielanie kodu HTML.

**Co chroni zapytania przed SQL injection?**
Wartości użytkownika są przekazywane zamiast wstawiania ich do tekstu SQL:
`?` oznacza miejsce parametru, a `sqlite3` zabezpiecza i poprawnie traktuje treść.

**Dlaczego wystąpienia cykliczne nie są duplikowane?**
`tasks` przechowuje wzór serii, a `task_occurrences` przechowuje osobny status
tylko dla konkretnej daty. Funkcja generuje widok wystąpień w pamięci, zamiast
dodawać dziesiątki rekordów zadania.

**Jak jest obliczany postęp celu?**
SQL `SUM(value)` sumuje wpisy danego celu, wynik trafia do `current_value`,
a szablon dzieli bieżącą wartość przez wartość docelową i mnoży przez 100.
