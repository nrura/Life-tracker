# LifeTrack – osobisty asystent codzienności

LifeTrack to aplikacja internetowa, która pomaga organizować codzienne obowiązki, planować zadania, budować nawyki i realizować własne cele. Łączy funkcje kalendarza, planera dziennego oraz trackera postępów w jednym miejscu.

Aplikacja nie wymaga zakładania konta ani logowania.

## Funkcjonalności

### Dzisiaj

- Planowanie codziennych obowiązków.
- Dodawanie, edytowanie i usuwanie zadań.
- Określanie priorytetów, kategorii i terminów.
- Oznaczanie wykonanych zadań.
- Dodawanie notatek dziennych.
- Monitorowanie realizacji planu dnia.

### Kalendarz

- Miesięczny widok zaplanowanych zadań.
- Przegląd planu wybranego dnia.
- Dodawanie i edytowanie wydarzeń.
- Planowanie zadań cyklicznych, wykonywanych codziennie lub w wybranych dniach tygodnia.
- Niezależne oznaczanie wykonania poszczególnych wystąpień zadania.

### Cele i nawyki

- Samodzielne definiowanie celów i wartości docelowych.
- Wybór okresu realizacji: tydzień, miesiąc, kwartał lub rok.
- Automatyczne obliczanie daty zakończenia.
- Dodawanie postępów niezależnie od planu dnia.
- Monitorowanie realizacji za pomocą pasków postępu.
- Przegląd historii osiągnięć.

Użytkownik może monitorować m.in. liczbę przeczytanych książek, wykonanych treningów, godzin nauki lub zgromadzonych oszczędności.

### Statystyki

- Podsumowanie wykonanych i niewykonanych zadań.
- Analiza realizacji zadań według kategorii.
- Monitorowanie postępów w realizacji celów.
- Analiza danych w wybranym okresie.
- Prezentacja wyników za pomocą wykresów.

## Wykorzystane technologie

| Technologia | Zastosowanie |
|---|---|
| Python | Logika aplikacji i obliczenia |
| Flask | Obsługa aplikacji internetowej |
| SQLite | Przechowywanie danych |
| SQL | Pobieranie i modyfikowanie danych |
| HTML i CSS | Struktura i wygląd aplikacji |
| Bootstrap 5 | Responsywny interfejs |
| Jinja2 | Dynamiczne generowanie stron |
| JavaScript | Interaktywne elementy formularzy |
| Chart.js | Wizualizacja danych |

## Baza danych i prywatność

Aplikacja wykorzystuje relacyjną bazę danych SQLite, w której przechowywane są zadania, kategorie, cele, historia postępów oraz notatki.

Dane poszczególnych użytkowników są rozdzielane za pomocą anonimowych profili powiązanych z przeglądarką. Użytkownik nie musi podawać adresu e-mail ani hasła.

Usunięcie plików cookie lub zmiana przeglądarki może spowodować utratę dostępu do dotychczasowego profilu.

## Struktura projektu

- `app.py` – główna logika aplikacji, routing i obsługa formularzy.
- `database.py` – tworzenie i obsługa bazy danych SQLite.
- `templates/` – szablony stron HTML i Jinja2.
- `static/css/` – wygląd aplikacji.
- `static/js/` – interaktywne funkcje i wykresy.
- `tests/` – testy poprawności działania.
- `requirements.txt` – lista wymaganych bibliotek.
- `README.md` – opis projektu.

## Uruchomienie aplikacji

Wymagany jest Python 3.10 lub nowszy.

### Instalacja bibliotek

```bash
pip install -r requirements.txt
```

### Uruchomienie aplikacji

```bash
python -m flask --app app run --host=0.0.0.0
```

Aplikacja działa na porcie 5000. Baza danych i domyślne kategorie tworzą się automatycznie.

W przypadku testowania na lokalnym serwerze HTTP można użyć:

```bash
LIFETRACK_COOKIE_SECURE=0 python -m flask --app app run
```

Przy publicznym wdrożeniu należy korzystać z HTTPS i skonfigurować stały, poufny klucz sesji `LIFETRACK_SECRET_KEY`.

W GitHub Codespaces aplikację można otworzyć za pomocą zakładki Ports.

## Zastosowane rozwiązania programistyczne

### Flask i Jinja2

Routing Flask umożliwia przechodzenie pomiędzy zakładkami aplikacji oraz obsługę formularzy. Metoda GET służy do pobierania danych, natomiast POST do ich przesyłania i zapisywania.

Szablony Jinja2 wykorzystują wspólny szablon `base.html`, dzięki czemu nie ma potrzeby powielania kodu odpowiedzialnego za wygląd i nawigację.

### SQLite i SQL

Aplikacja wykorzystuje podstawowe operacje CRUD:

- **Create (INSERT)** – dodawanie danych.
- **Read (SELECT)** – odczytywanie danych.
- **Update (UPDATE)** – aktualizowanie danych.
- **Delete (DELETE)** – usuwanie danych.

Zapytania SQL wykorzystują również filtrowanie, sortowanie, grupowanie, łączenie tabel i funkcje agregujące.

Parametryzowane zapytania SQL oraz walidacja formularzy pomagają zabezpieczyć dane użytkownika.

### Zadania cykliczne

Zadanie cykliczne stanowi podstawę do generowania kolejnych wystąpień w kalendarzu. Każde wystąpienie posiada indywidualny status wykonania, dzięki czemu odhaczenie zadania jednego dnia nie zmienia jego statusu w pozostałych dniach.

### Monitorowanie celów

Każdy wpis dotyczący realizacji celu jest zapisywany w bazie danych wraz z datą. Na podstawie zapisanych wartości aplikacja oblicza aktualny postęp.

Procent realizacji celu obliczany jest według wzoru:

**Procent realizacji = (aktualna wartość / wartość docelowa) × 100%**

### Analiza danych

Dane zapisane w SQLite są przetwarzane za pomocą zapytań SQL i funkcji języka Python. Wyniki prezentowane są w postaci wskaźników, podsumowań i wykresów Chart.js.

## Testy

Testy aplikacji można uruchomić poleceniem:

```bash
pytest -q
```

## Możliwości dalszego rozwoju

W przyszłości aplikacja może zostać rozszerzona o:

- Powiadomienia i przypomnienia.
- Synchronizację danych pomiędzy urządzeniami.
- Dodatkowe wykresy i statystyki.
- Eksport danych i raportów.

---

LifeTrack powstał z myślą o osobach, które chcą lepiej organizować swoją codzienność, rozwijać dobre nawyki i świadomie monitorować realizację własnych celów.