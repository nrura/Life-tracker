function drawChart(canvasId, dataId, datasets, chartType = "bar") {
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
