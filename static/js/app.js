function drawChart(canvasId, dataId, datasets, chartType = "bar") {
  // Funkcja pobiera dane JSON przygotowane przez Jinja2 i tworzy wykres
  // Chart.js. canvas to miejsce na stronie, a dataElement przechowuje dane.
  const canvas = document.getElementById(canvasId);
  const dataElement = document.getElementById(dataId);
  if (!canvas || !dataElement || !window.Chart) return;

  const data = JSON.parse(dataElement.textContent);
  if (!data.labels.length) {
    canvas.parentElement.insertAdjacentHTML(
      "beforeend",
      '<p class="empty-state">Brak danych w wybranym okresie.</p>'
    );
    canvas.remove();
    return;
  }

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
      scales: chartType === "bar"
        ? { y: { beginAtZero: true, ticks: { precision: 0 } } }
        : {}
    }
  });
}

// Dodawanie miesięcy w JavaScript zachowuje zasadę ostatniego dnia miesiąca.
// Przykład: 31 stycznia nie może zostać przesunięty na 31 luty; funkcja wybiera
// maksymalny dostępny dzień, a miesiąc i rok są obliczane przez Date.
function addCalendarMonths(startDate, months) {
  const year = startDate.getFullYear();
  const month = startDate.getMonth();
  const targetMonthIndex = month + months;
  const targetYear = year + Math.floor(targetMonthIndex / 12);
  const normalizedMonth = ((targetMonthIndex % 12) + 12) % 12;
  const lastDay = new Date(targetYear, normalizedMonth + 1, 0).getDate();
  return new Date(targetYear, normalizedMonth, Math.min(startDate.getDate(), lastDay));
}

// Funkcja formatuje datę lokalnie do ISO yyyy-mm-dd bez przesunięcia strefy.
function toLocalIso(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

// Automatycznie aktualizuje datę zakończenia celu po zmianie okresu.
function updateGoalEndDate() {
  const startInput = document.getElementById("goalStart");
  const periodInput = document.getElementById("goalPeriod");
  const endInput = document.getElementById("goalEnd");
  if (!startInput || !periodInput || !endInput || !startInput.value) return;

  const parts = startInput.value.split("-").map(Number);
  const start = new Date(parts[0], parts[1] - 1, parts[2]);
  let end;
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
  endInput.value = toLocalIso(end);
}

const goalPeriod = document.getElementById("goalPeriod");
if (goalPeriod) {
  goalPeriod.addEventListener("change", updateGoalEndDate);
  updateGoalEndDate();
}

// Powtarzalność może mieć dodatkowe dni tygodnia. JS ukrywa ten blok, jeśli
// użytkownik wybierze jednorazowe zadanie lub powtarzanie codzienne.
function updateRecurrenceFields() {
  document.querySelectorAll(".recurrence-control").forEach((select) => {
    const form = select.closest("form");
    const days = form ? form.querySelector(".recurrence-days") : null;
    if (days) days.classList.toggle("d-none", select.value !== "weekly");
  });
}

document.querySelectorAll(".recurrence-control").forEach((select) => {
  select.addEventListener("change", updateRecurrenceFields);
});
updateRecurrenceFields();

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
