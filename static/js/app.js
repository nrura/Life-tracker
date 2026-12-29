// Wykres kategorii korzysta z danych rzeczywistych przekazanych przez Jinja.
const chartDataElement = document.getElementById("chartCategoryData");
const chartElement = document.getElementById("categoryChart");
if (chartDataElement && chartElement) {
  const data = JSON.parse(chartDataElement.textContent);
  new Chart(chartElement, {
    type: "bar",
    data: {
      labels: data.labels,
      datasets: [
        { label: "Wszystkie", data: data.total, backgroundColor: "#dfe5da" },
        { label: "Wykonane", data: data.done, backgroundColor: "#7a9274" }
      ]
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom" } },
      scales: { y: { beginAtZero: true, ticks: { precision: 0 } } }
    }
  });
}
