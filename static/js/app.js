/**
 * Rysuje wykres Chart.js na podstawie danych JSON wyrenderowanych przez Jinja2.
 * @param {string} canvasId ID elementu canvas, na którym ma być wykres.
 * @param {string} dataId ID elementu script z obiektem JSON.
 * @param {{key: string, label: string, color: string}[]} datasets Serie danych:
 *   klucz w JSON, podpis widoczny na wykresie i kolor.
 * @param {string} chartType Rodzaj wykresu Chart.js; domyślnie słupkowy.
 * @returns {void} Niczego nie zwraca; modyfikuje DOM i tworzy wykres.
 */
function drawChart(canvasId, dataId, datasets, chartType = "bar") {
  // canvas jest celem rysowania, a dataElement zawiera JSON wysłany z serwera.
  const canvas = document.getElementById(canvasId);
  const dataElement = document.getElementById(dataId);
  // Ten sam plik JS działa na każdej stronie, więc pomijamy widoki bez wykresu
  // albo strony, na której zewnętrzna biblioteka Chart.js nie została załadowana.
  if (!canvas || !dataElement || !window.Chart) return;

  // JSON.parse zamienia tekst umieszczony w elemencie script z powrotem w obiekt.
  const data = JSON.parse(dataElement.textContent);
  if (!data.labels.length) {
    // Pusty wykres nie niesie informacji; pokaż komunikat i usuń jego canvas.
    canvas.parentElement.insertAdjacentHTML(
      "beforeend",
      '<p class="empty-state">Brak danych w wybranym okresie.</p>'
    );
    canvas.remove();
    return;
  }

  // Dla każdej serii wybieramy tablicę po dataset.key i przypisujemy jej etykietę
  // oraz kolor; HTML może więc przekazać kilka serii do tego samego kodu.
  new Chart(canvas, {
    type: chartType,
    data: {
      labels: data.labels,
      datasets: datasets.map(dataset => ({
        label: dataset.label,
        data: data[dataset.key],
        backgroundColor: dataset.color,
        borderRadius: 5
      }))
    },
    options: {
      responsive: true,
      maintainAspectRatio: true,
      plugins: { legend: { position: "bottom" } },
      // Oś Y zaczyna się od zera wyłącznie na wykresie słupkowym; inne typy
      // Chart.js otrzymują domyślne osie.
      scales: chartType === "bar"
        ? { y: { beginAtZero: true, ticks: { precision: 0 } } }
        : {}
    }
  });
}

/**
 * Dodaje kalendarzowe miesiące, ograniczając dzień do końca miesiąca.
 * @param {Date} startDate Data początkowa.
 * @param {number} months Liczba miesięcy do dodania.
 * @returns {Date} Nowa data; wejściowy obiekt Date nie jest modyfikowany.
 *
 * Przykład: 31 stycznia nie ma odpowiednika w lutym, więc wynikiem jest
 * ostatni dostępny dzień lutego zamiast przypadkowego przejścia do marca.
 */
function addCalendarMonths(startDate, months) {
  // Date liczy miesiące od 0 do 11; indeks docelowy może wykroczyć poza ten zakres.
  const year = startDate.getFullYear();
  const month = startDate.getMonth();
  const targetMonthIndex = month + months;
  // Dzielenie całkowite ustala rok, a modulo daje miesiąc docelowy.
  const targetYear = year + Math.floor(targetMonthIndex / 12);
  const normalizedMonth = ((targetMonthIndex % 12) + 12) % 12;
  // Dzień 0 kolejnego miesiąca oznacza ostatni dzień miesiąca docelowego.
  const lastDay = new Date(targetYear, normalizedMonth + 1, 0).getDate();
  return new Date(targetYear, normalizedMonth, Math.min(startDate.getDate(), lastDay));
}

/**
 * Formatuje lokalną datę jako yyyy-mm-dd, bez konwersji do UTC.
 * @param {Date} date Data do sformatowania.
 * @returns {string} Tekst akceptowany przez pole HTML typu date.
 */
function toLocalIso(date) {
  // getMonth() jest indeksowany od zera; padStart zapewnia dwie cyfry.
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

/**
 * Aktualizuje pole daty zakończenia na podstawie daty początkowej i okresu.
 * Nie przyjmuje argumentów: czyta formularz z DOM; nie zwraca wartości.
 */
function updateGoalEndDate() {
  // Wyszukanie elementów po stałym id formularza celu.
  const startInput = document.getElementById("goalStart");
  const periodInput = document.getElementById("goalPeriod");
  const endInput = document.getElementById("goalEnd");
  // Skrypt jest ładowany także na innych widokach; bez formularza nic nie robimy.
  if (!startInput || !periodInput || !endInput || !startInput.value) return;

  // Pole date ma postać yyyy-mm-dd; składniki tworzą datę lokalną bez przesunięcia UTC.
  const parts = startInput.value.split("-").map(Number);
  const start = new Date(parts[0], parts[1] - 1, parts[2]);
  let end;
  // Tydzień to siedem dób, a pozostałe okresy liczymy kalendarzowo, aby
  // uwzględnić miesiące różnej długości i lata przestępne.
  if (periodInput.value === "week") {
    end = new Date(start);
    end.setDate(end.getDate() + 7);
  } else if (periodInput.value === "month") {
    end = addCalendarMonths(start, 1);
  } else if (periodInput.value === "quarter") {
    end = addCalendarMonths(start, 3);
  } else {
    end = addCalendarMonths(start, 12);
  }
  // Przypisanie value aktualizuje pole, które przeglądarka wyśle w formularzu.
  endInput.value = toLocalIso(end);
}

// Zmiana okresu od razu aktualizuje datę końcową; pierwsze wywołanie ustawia
// ją również po początkowym wyrenderowaniu strony.
const goalPeriod = document.getElementById("goalPeriod");
if (goalPeriod) {
  goalPeriod.addEventListener("change", updateGoalEndDate);
  updateGoalEndDate();
}

/**
 * Pokazuje wybór dni tygodnia tylko dla tygodniowej powtarzalności zadania.
 * Nie przyjmuje argumentów i nie zwraca wartości; aktualizuje klasy elementów DOM.
 */
function updateRecurrenceFields() {
  // Strona może zawierać wiele formularzy z niezależnym wyborem cyklu.
  document.querySelectorAll(".recurrence-control").forEach((select) => {
    // closest wiąże select z polami dni w tym samym formularzu.
    const form = select.closest("form");
    const days = form ? form.querySelector(".recurrence-days") : null;
    // d-none ukrywa nieużywane pola; dni tygodnia mają sens tylko dla cyklu weekly.
    if (days) days.classList.toggle("d-none", select.value !== "weekly");
  });
}

// Po zmianie cyklu przeliczamy widoczność pól, a wywołanie poniżej synchronizuje
// widok także przy pierwszym załadowaniu strony lub edycji istniejącego zadania.
document.querySelectorAll(".recurrence-control").forEach((select) => {
  select.addEventListener("change", updateRecurrenceFields);
});
updateRecurrenceFields();

// Każde wywołanie wskazuje element canvas i odpowiadający mu JSON utworzony
// w statistics.html. key wybiera właściwą tablicę liczb, a label/color opisują serię.
drawChart("categoryChart", "chartCategoryData", [
  { key: "total", label: "Wszystkie", color: "#dfe5da" },
  { key: "done", label: "Wykonane", color: "#7a9274" }
]);
drawChart("goalChart", "chartGoalData", [
  { key: "target", label: "Cel", color: "#dfe5da" },
  { key: "current", label: "Postęp", color: "#7a9274" }
]);
drawChart("habitChart", "chartHabitData", [
  { key: "logs", label: "Wykonania", color: "#7a9274" }
]);
