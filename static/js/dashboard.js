// Desenha cada gráfico com o JSON do endereço em data-metric.
const COLORS = ["#2166b0", "#c2541f"];
const number = new Intl.NumberFormat("pt-BR");

Chart.defaults.animation = false;
Chart.defaults.locale = "pt-BR";
Chart.defaults.maintainAspectRatio = false;
Chart.defaults.color = "#566460";
Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;

function format(value, unit) {
  return value === null ? "sem dados" : number.format(value) + unit;
}

function short(text) {
  return text.length > 28 ? text.slice(0, 27) + "…" : text;
}

function options(type, unit, seriesCount) {
  const value = {
    beginAtZero: true,
    max: unit === "%" ? 100 : undefined,
    ticks: { precision: 0, maxTicksLimit: 6, callback: (n) => format(n, unit) },
    grid: { color: "#e3e8e5" },
    border: { display: false },
  };
  const name = { grid: { display: false }, border: { color: "#d5dcd8" } };
  const horizontal = type === "bar";
  if (horizontal) {
    name.ticks = {
      autoSkip: false,
      callback(index) { return short(this.getLabelForValue(index)); },
    };
  }
  return {
    indexAxis: horizontal ? "y" : "x",
    scales: horizontal ? { x: value, y: name } : { x: name, y: value },
    interaction: { mode: "index", axis: horizontal ? "y" : "x", intersect: false },
    plugins: {
      legend: { display: seriesCount > 1, align: "start", labels: { boxWidth: 12, boxHeight: 12 } },
      tooltip: {
        callbacks: {
          label: (item) => `${item.dataset.label}: ${format(item.raw, unit)}`,
        },
      },
    },
  };
}

function table(metric, unit) {
  const element = document.createElement("table");
  element.className = "grid";
  const row = (parent, cells, tag) => {
    const line = parent.insertRow();
    cells.forEach((text, index) => {
      const cell = document.createElement(index === 0 ? "th" : tag);
      if (cell.tagName === "TH") cell.scope = tag === "th" ? "col" : "row";
      cell.textContent = text;
      line.append(cell);
    });
  };
  row(element.createTHead(), ["", ...metric.series.map((series) => series.label)], "th");
  const body = element.createTBody();
  metric.labels.forEach((label, index) => {
    row(body, [label, ...metric.series.map((series) => format(series.data[index], unit))], "td");
  });
  return element;
}

async function draw(section) {
  const { metric: url, type, unit } = section.dataset;
  const box = section.querySelector(".chart-box");
  const message = section.querySelector(".chart-message");
  const say = (text) => {
    box.hidden = true;
    message.textContent = text;
    message.hidden = false;
  };

  let metric;
  try {
    const response = await fetch(url, { headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error(response.status);
    metric = await response.json();
  } catch {
    say("Não foi possível carregar. Atualize a página.");
    return;
  }
  // O filtro pode ter mudado durante a espera.
  if (!section.isConnected) return;
  if (!metric.series.some((series) => series.data.some((value) => value !== null && (value > 0 || unit)))) {
    say("Nenhum dado no período.");
    return;
  }

  if (type === "bar") box.style.height = `${metric.labels.length * 34 + 50}px`;
  new Chart(section.querySelector("canvas"), {
    type,
    data: {
      labels: metric.labels,
      datasets: metric.series.map((series, index) => ({
        ...series,
        borderColor: COLORS[index],
        backgroundColor: COLORS[index],
        borderWidth: type === "line" ? 2 : 0,
        pointRadius: 4,
        borderRadius: 4,
        maxBarThickness: 18,
      })),
    },
    options: options(type, unit, metric.series.length),
  });
  section.querySelector(".chart-table").append(table(metric, unit));
  section.querySelector("details").hidden = false;
}

// Roda na carga da página e a cada troca feita pelo HTMX.
htmx.onLoad((element) => {
  Object.values(Chart.instances)
    .filter((chart) => !chart.canvas?.isConnected)
    .forEach((chart) => chart.destroy());
  element.querySelectorAll("[data-metric]").forEach(draw);
});
