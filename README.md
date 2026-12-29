
# LifeTrack – osobisty asystent codzienności

LifeTrack to aplikacja internetowa, która pomaga organizować codzienne obowiązki, planować zadania, budować nawyki i realizować własne cele. Łączy funkcje kalendarza, planera dziennego oraz trackera postępów w jednym miejscu.

Celem aplikacji jest ułatwienie codziennego funkcjonowania, lepsza organizacja czasu oraz zwiększenie systematyczności w realizowaniu własnych planów.

## Funkcjonalności aplikacji

### Plan dnia

- Dodawanie, edytowanie i usuwanie zadań.
- Określanie priorytetu, kategorii, daty i opcjonalnej godziny.
- Planowanie zadań jednorazowych i cyklicznych.
- Oznaczanie wykonanych zadań.
- Dodawanie notatek dziennych.
- Monitorowanie realizacji planu dnia.

### Kalendarz

- Przegląd zaplanowanych zadań w widoku miesięcznym.
- Przechodzenie pomiędzy miesiącami.
- Wyświetlanie planu wybranego dnia.
- Dodawanie i edytowanie wydarzeń.

### Cele i nawyki

- Tworzenie własnych celów i określanie ich wartości docelowych.
- Wybór okresu realizacji: tydzień, miesiąc, kwartał lub rok.
- Automatyczne wyznaczanie daty zakończenia.
- Dodawanie informacji o osiągniętych postępach.
- Monitorowanie realizacji za pomocą pasków postępu.
- Przegląd historii osiągnięć.

Użytkownik może monitorować dowolne cele, np. liczbę przeczytanych książek, wykonanych treningów, godzin nauki lub zgromadzonych oszczędności.

### Statystyki

- Podsumowanie wykonanych i niewykonanych zadań.
- Analiza realizacji zadań według kategorii.
- Monitorowanie postępów w realizacji celów.
- Prezentacja danych w formie wykresów.
- Filtrowanie wyników według okresu.

## Wykorzystane technologie

| Technologia | Zastosowanie |
|---|---|
| Python | Logika aplikacji i przetwarzanie danych |
| Flask | Tworzenie aplikacji internetowej |
| SQLite | Przechowywanie danych |
| SQL | Pobieranie, dodawanie i modyfikowanie danych |
| HTML i CSS | Struktura i wygląd strony |
| Bootstrap 5 | Estetyczny i responsywny interfejs |
| Jinja2 | Dynamiczne wyświetlanie danych |
| JavaScript | Interaktywne elementy aplikacji |
| Chart.js | Tworzenie wykresów |

## Baza danych

Aplikacja wykorzystuje relacyjną bazę danych SQLite, w której przechowywane są zadania, kategorie, cele, historia postępów oraz notatki.

Dane są zapisywane automatycznie, dzięki czemu użytkownik może powrócić do wcześniej utworzonych planów i monitorować swoje osiągnięcia w czasie.

Aplikacja nie wymaga zakładania konta ani logowania. Dane poszczególnych użytkowników są rozdzielane za pomocą anonimowych profili powiązanych z przeglądarką.

## Struktura projektu

- `app.py` – główna logika aplikacji i obsługa jej funkcjonalności.
- `database.py` – tworzenie i obsługa bazy danych.
- `templates/` – szablony stron HTML.
- `static/css/` – wygląd aplikacji.
- `static/js/` – interaktywne funkcje i wykresy.
- `tests/` – testy poprawności działania.
- `requirements.txt` – lista wymaganych bibliotek.
- `README.md` – opis projektu.

## Uruchomienie aplikacji

Do uruchomienia aplikacji wymagany jest Python 3.10 lub nowszy.

Zainstaluj wymagane biblioteki:

```bash
pip install -r requirements.txt
```

Uruchom aplikację:

```bash
python -m flask --app app run --host=0.0.0.0
```

Aplikacja działa na porcie 5000. Baza danych jest tworzona automatycznie podczas pierwszego uruchomienia.

W środowisku GitHub Codespaces aplikację można otworzyć bezpośrednio w przeglądarce za pomocą zakładki Ports.

Przed publicznym wdrożeniem należy skonfigurować stały, poufny klucz sesji `LIFETRACK_SECRET_KEY`.

## Zastosowane rozwiązania programistyczne

Podczas tworzenia aplikacji wykorzystano:

- funkcje, pętle i instrukcje warunkowe,
- operacje na datach i czasie,
- routing Flask oraz metody GET i POST,
- formularze i walidację danych,
- operacje CRUD na bazie danych,
- parametryzowane zapytania SQL,
- filtrowanie, grupowanie i analizę danych,
- dziedziczenie szablonów Jinja2,
- dynamiczne generowanie wykresów,
- obsługę błędów i wyjątków.

## Możliwości dalszego rozwoju

W przyszłości aplikacja może zostać rozszerzona o powiadomienia, synchronizację danych pomiędzy urządzeniami, dodatkowe statystyki oraz możliwość eksportowania raportów.

---

LifeTrack powstał z myślą o osobach, które chcą lepiej organizować swoją codzienność, rozwijać dobre nawyki i świadomie monitorować realizację własnych celów.
