const $ = (selector) => document.querySelector(selector);
const all = (selector) => [...document.querySelectorAll(selector)];
const session = $("main").dataset.session;
const isPrivate = $("main").dataset.private === "yes";
const money = (paise) =>
  (paise / 100)
    .toLocaleString("en-US", {
      style: "currency",
      currency: "INR",
    })
    .replace(/^-/, "−");
let sortKey = "date",
  ascending = false,
  scope = {};
const pageSize = 50;
let rows = [],
  matches = [],
  page = 0;
// Only visible transactions need table cells and editing controls.
function transaction(record, order) {
  const d = record.dataset;
  const capitalize = (value) => value.charAt(0).toUpperCase() + value.slice(1);
  const description = record.textContent;
  const values = [
    d.label,
    description,
    d.cat,
    capitalize(d.type),
    d.treatment === "transfer" ? "Internal transfer" : capitalize(d.treatment),
    d.account,
    d.money,
  ];
  return {
    ...reportingEntry(d, order),
    dataset: { ...d },
    description,
    values,
    search: values.join(" ").toLowerCase(),
  };
}

function rowElement(record, printing = false) {
  const row = document.createElement("tr");
  Object.assign(row.dataset, record.dataset);
  for (const text of record.values) row.insertCell().textContent = text;
  row.cells[6].className = Number(record.dataset.amount) > 0 ? "pos" : "neg";
  if (!printing && scope.period && allocatedCredits.has(record)) {
    const label = document.createElement("small");
    label.textContent = "Allocated to " + monthLabel(allocatedCredits.get(record));
    row.cells[0].append(document.createElement("br"), label);
  }
  if (session) {
    const edit = document.createElement("button");
    edit.className = "edit";
    edit.textContent = record.dataset.cat;
    edit.setAttribute("aria-label", "Edit category for " + record.description);
    row.cells[2].replaceChildren(edit);
  }
  return row;
}

function goToPage(index) {
  showPage(index);
  $("#txn-table").focus({ preventScroll: true });
  $("#txn-table").scrollIntoView();
}

function showPage(index) {
  const pages = Math.ceil(matches.length / pageSize);
  page = Math.max(0, Math.min(index, pages - 1));
  const start = page * pageSize;
  $("#txn-table tbody").replaceChildren(...matches.slice(start, start + pageSize).map(rowElement));
  for (const pager of all(".pager")) {
    pager.hidden = pages <= 1;
    const picker = pager.querySelector("select");
    if (picker.length !== pages) {
      picker.replaceChildren();
      for (let i = 0; i < pages; i++) picker.add(new Option(`Page ${i + 1} of ${pages}`, i));
    }
    picker.selectedIndex = page;
    pager.querySelector(".previous").disabled = page === 0;
    pager.querySelector(".next").disabled = page >= pages - 1;
  }
}

// Only full reports print transaction rows, independent of filters or pagination.
const amountsVisible = () => $("#report").classList.contains("totals-visible");
window.addEventListener("beforeprint", () => {
  // Native print events cannot wait for PNG conversion. Plotly draws these
  // SVG traces synchronously. Scale the existing viewports only in print.
  if ($("#pdf").disabled && !document.body.classList.contains("print-ready")) {
    document.body.classList.add("print-failed");
    return;
  }
  if (!document.body.classList.contains("print-ready")) {
    renderAllCharts().catch(() => {});
    for (const chart of printCharts()) {
      const layers = [...chart.querySelectorAll(".main-svg")];
      if (!layers.length) document.body.classList.add("print-failed");
      for (const svg of layers) {
        const width = svg.getAttribute("width"),
          height = svg.getAttribute("height");
        svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
        chart.style.setProperty("--chart-ratio", `${width} / ${height}`);
      }
    }
  }
  if (!amountsVisible()) return;
  const fragment = document.createDocumentFragment();
  for (const row of rows) {
    if (postedMembership && !postedMembership.has(row)) continue;
    const element = rowElement(row, true);
    if (row.description.length > 1200) element.classList.add("oversized");
    fragment.append(element);
  }
  $("#txn-table tbody").replaceChildren(fragment);
});
window.addEventListener("afterprint", () => {
  document.body.classList.remove("print-failed");
  for (const svg of all(".plotly-graph-div .main-svg")) svg.removeAttribute("viewBox");
  for (const chart of all(".plotly-graph-div")) chart.style.removeProperty("--chart-ratio");
  if (amountsVisible()) showPage(page);
});
const fields = () => all("#filters input, #filters select");
const filters = () => Object.fromEntries(fields().map((f) => [f.id.slice(4), f.value]));

function maskedAmount(paise) {
  return maskedText(money(paise));
}
function maskedText(text) {
  const wrapper = document.createElement("span");
  wrapper.className = "total";
  const value = document.createElement("span");
  value.textContent = text;
  wrapper.append(value);
  return wrapper;
}

function filterTable(editedId) {
  const f = filters();
  const query = f.search.trim().toLowerCase();
  const period = reportPeriods.get(scope.period);
  const membership = period ? new Set(period.entries) : postedMembership;
  matches = [];
  for (const row of rows) {
    const d = row.dataset;
    const amount = Number(d.amount);
    const match =
      (!membership || membership.has(row)) &&
      (!query || row.search.includes(query)) &&
      (!f.cat || f.cat === d.cat) &&
      (!f.direction || (f.direction === "in" ? amount > 0 : amount < 0)) &&
      (!f.treatment ||
        f.treatment === d.treatment ||
        (f.treatment === "expenses" && ["purchase", "refund"].includes(d.treatment)) ||
        (f.treatment === "savings" && ["purchase", "refund", "income"].includes(d.treatment))) &&
      (!f["date-from"] || f["date-from"] <= d.date) &&
      (!f["date-to"] || f["date-to"] >= d.date) &&
      (scope.account === undefined || String(scope.account) === d.group) &&
      (!scope.categories || scope.categories.includes(d.cat)) &&
      (!scope.description || scope.description === row.description);
    if (match) matches.push(row);
  }
  const count = matches.length;
  const active = fields().filter((field) => field.id !== "txn-search" && field.value).length;
  $("#toggle-filters").textContent = active ? `Filters (${active})` : "Filters";
  const position = editedId == null ? 0 : matches.findIndex((row) => row.dataset.idx === editedId);
  showPage(position < 0 ? page : Math.floor(position / pageSize));
  $("#scope").textContent =
    period?.label ||
    scope.description ||
    scope.categories?.join(", ") ||
    (scope.account !== undefined
      ? rows.find((r) => r.dataset.group === String(scope.account))?.dataset.account
      : "") ||
    "";
  if ((period?.manual || period?.adjustment) && ["income", "savings"].includes(f.treatment)) {
    $("#scope").append(
      " · Manual opening salary ",
      maskedAmount(period.adjustment),
      " (separate from bank transactions)",
    );
  }
  const { purchase, refund } = financialTotals(matches);
  const counter = $("#txn-count");
  counter.textContent = `${count} of ${period ? period.entries.length : (postedMembership?.size ?? rows.length)} transactions`;
  if (purchase || refund) {
    counter.append(
      "\nPurchases ",
      maskedAmount(purchase),
      " − refunds ",
      maskedAmount(refund),
      " = ",
      maskedAmount(purchase - refund),
      " net expenses",
    );
  }
  $("#txn-empty").hidden = count !== 0;
  $("#csv").disabled = count === 0;
}

function clearTableFilters() {
  scope = {};
  fields().forEach((f) => (f.value = ""));
  filterTable();
}

function inspect(kind, options = {}) {
  fields().forEach((f) => (f.value = ""));
  scope = options;
  if (options.period && options.period !== "all")
    scope.identity = periodIdentity(reportPeriods.get(options.period));
  if (kind === "in" || kind === "out") $("#txn-direction").value = kind;
  else if (kind !== "all") $("#txn-treatment").value = kind;
  if (options.category) $("#txn-cat").value = options.category;
  if (options.month) {
    const [year, month] = options.month.split("-").map(Number);
    $("#txn-date-from").value = options.month + "-01";
    $("#txn-date-to").value = options.month + "-" + new Date(year, month, 0).getDate();
  }
  if (options.day) $("#txn-date-from").value = $("#txn-date-to").value = options.day;
  filterTable();
  $("#transactions").focus({ preventScroll: true });
  $("#transactions").scrollIntoView();
}

function sortTable(key, asc) {
  sortKey = key;
  ascending = asc;
  // Read the sort key once per row instead of on every comparison.
  const keyed = rows.map((row) => ({
    row,
    value:
      key === "amount"
        ? Number(row.dataset.amount)
        : key === "description"
          ? row.description.toLowerCase()
          : row.dataset[key === "category" ? "cat" : key].toLowerCase(),
  }));
  keyed.sort(({ value: x }, { value: y }) => (x < y ? -1 : x > y ? 1 : 0) * (asc ? 1 : -1));
  rows = keyed.map((item) => item.row);
  for (const button of all(".sort")) {
    const active = key === button.dataset.sort;
    button.parentNode.setAttribute(
      "aria-sort",
      active ? (asc ? "ascending" : "descending") : "none",
    );
    button.querySelector("span").textContent = active ? (asc ? "↑" : "↓") : "";
  }
}

function downloadTransactionsCsv() {
  const safe = (value) =>
    /^[\s\u0000-\u001f]*[=+@\-＝＋－＠\t\r\n]/u.test(value) ? "'" + value : value;
  const csv = [["date", "description", "amount", "type", "category", "account", "treatment"]];
  for (const row of matches) {
    const d = row.dataset;
    csv.push([
      d.date,
      safe(row.description),
      d.amount,
      safe(d.type),
      safe(d.cat),
      safe(d.account),
      safe(d.treatment),
    ]);
  }
  const body = csv
    .map((r) => r.map((v) => '"' + v.replaceAll('"', '""') + '"').join(","))
    .join("\r\n");
  downloadFile(
    new Blob(["\uFEFF", body], { type: "text/csv;charset=utf-8" }),
    "financial-transactions.csv",
  );
}

function downloadFile(blob, filename) {
  const link = document.createElement("a");
  link.download = filename;
  link.href = URL.createObjectURL(blob);
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function canPrint() {
  return $("#comparison-panel").hidden || !!$("#comparison-table thead");
}
function printCharts() {
  return $("#dashboard-content").hidden ? [] : all(".plotly-graph-div");
}

async function downloadPdf() {
  // Hold both the reporting cycle and visibility while capturing the charts.
  if ($("#pdf").disabled) return;
  const full = amountsVisible();
  const report = $("#report"),
    generation = dashboardGeneration;
  report.inert = true;
  $("#pdf").disabled = true;
  $("#toggle-totals").disabled = true;
  $("#period-controls").inert = true;
  try {
    await document.fonts.ready;
    await renderAllCharts();
    const images = [];
    for (const chart of printCharts()) {
      const img = new Image();
      img.className = "print-chart";
      img.alt = chart.getAttribute("aria-label");
      // Plotly exports a separate SVG outside the report, beyond the reach of its CSS.
      const layout = { ...chart.layout };
      if (!full) {
        for (const axis of ["xaxis", "yaxis"]) {
          if (layout[axis]?.tickprefix === "₹")
            layout[axis] = {
              ...layout[axis],
              showticklabels: false,
            };
        }
      }
      img.src = await Plotly.toImage(
        { data: chart.data, layout },
        {
          format: "png",
          width: chart.id === "share" ? 260 : 690,
          height: chart.layout.height,
          scale: 2,
        },
      );
      await img.decode();
      images.push([chart, img]);
    }
    if (!report.isConnected || generation !== dashboardGeneration || full !== amountsVisible())
      throw new Error("Report changed");
    for (const [chart, img] of images) chart.after(img);
    document.body.classList.add("print-ready");
    await window.print();
  } catch {
    alert(
      "Could not prepare all charts. Select Download PDF to retry. If this continues, reload the report.",
    );
  } finally {
    document.body.classList.remove("print-ready");
    all(".print-chart").forEach((i) => i.remove());
    report.inert = false;
    $("#pdf").disabled = !canPrint();
    $("#toggle-totals").disabled = false;
    $("#period-controls").inert = false;
  }
}

// The same embedded library powers local and file:// reports.
let chartObserver;
let figures;
const pendingCharts = new WeakMap();

function renderChart(el) {
  if (!pendingCharts.has(el))
    pendingCharts.set(
      el,
      drawChart(el).catch((error) => {
        pendingCharts.delete(el);
        throw error;
      }),
    );
  return pendingCharts.get(el);
}

async function drawChart(el) {
  if (!window.Plotly) {
    const source = $("#plotly-source");
    const script = document.createElement("script");
    script.textContent = source.textContent;
    source.replaceWith(script);
  }
  const id = el.id,
    fig = figures[id];
  if (el.clientWidth < 430) fig.layout.xaxis.nticks = 3;
  if (id === "daily" && el.clientWidth < 430) fig.layout.height = 268;
  el.style.minHeight = fig.layout.height + "px";
  await Plotly.newPlot(el, fig.data, fig.layout, {
    responsive: true,
    displayModeBar: false,
  });
  if (!el.isConnected) return;
  el.on("plotly_click", (event) => {
    const point = event.points[0];
    if (!point) return;
    const i = point.pointNumber;
    if (id === "share") all(".slice-key button")[i].click();
    if (id === "net")
      all("#categories tbody tr")[i].querySelector('[data-kind="expenses"]').click();
    if (id === "daily") inspect("expenses", { day: point.data.x[i] });
    if (id === "monthly") {
      const month = all("#monthly-summary tbody tr")[i];
      month.querySelectorAll("button")[[0, 3, 4][point.curveNumber]].click();
    }
  });
}

function renderAllCharts() {
  return Promise.all(printCharts().map(renderChart));
}

function watchDashboard() {
  if ($("#dashboard-content").hidden) return;
  if (!chartObserver) return renderAllCharts();
  for (const chart of all(".plotly-graph-div")) {
    if (chart.id === "monthly" && window.Plotly) {
      renderChart(chart).catch(() => {
        chart.textContent = "Chart unavailable. See the report tables for exact values.";
      });
    } else chartObserver.observe(chart);
  }
}

function observeCharts() {
  chartObserver = null;
  figures = JSON.parse($("#figures").textContent);
  bindPeriods();
  if (!window.IntersectionObserver) return watchDashboard();
  chartObserver = new IntersectionObserver(
    (entries) => {
      for (const { target, isIntersecting } of entries) {
        if (!isIntersecting || !target.isConnected) continue;
        chartObserver.unobserve(target);
        renderChart(target).catch(() => {
          target.textContent = "Chart unavailable. See the report tables for exact values.";
        });
      }
    },
    { rootMargin: "100px" },
  );
  watchDashboard();
}

function bindDashboard(state = {}, editedId) {
  const source = $("#transaction-source");
  rows = Array.from(source.content.children, transaction);
  source.remove();
  for (const f of fields()) {
    const value = state[f.id.slice(4)] || "";
    if (f.id === "txn-cat" && value && ![...f.options].some((o) => o.value === value))
      f.add(new Option(value, value));
    f.value = value;
  }
  const toggle = $("#toggle-filters");
  toggle.onclick = () =>
    toggle.setAttribute("aria-expanded", toggle.getAttribute("aria-expanded") !== "true");
  for (const picker of all(".pager select")) {
    picker.onchange = () => goToPage(picker.selectedIndex);
  }
  for (const button of all(".pager button")) {
    button.onclick = () => goToPage(page + (button.matches(".next") ? 1 : -1));
  }
  $("#filters").oninput = () => filterTable();
  $("#filters").onsubmit = (event) => event.preventDefault();
  $("#filters").onreset = (event) => {
    event.preventDefault();
    clearTableFilters();
  };
  $("#report").onclick = (event) => {
    const button = event.target.closest(".figure");
    if (button) inspect(button.dataset.kind, JSON.parse(button.dataset.options));
  };
  for (const button of all(".sort"))
    button.onclick = () => {
      sortTable(button.dataset.sort, button.dataset.sort !== sortKey || !ascending);
      filterTable();
    };
  $("#csv").onclick = downloadTransactionsCsv;
  $("#pdf").onclick = downloadPdf;
  if (isPrivate) {
    $("#end-private").onclick = endPrivateSession;
    window.addEventListener("pagehide", () => (document.documentElement.hidden = true), {
      once: true,
    });
  }
  $("#txn-table").onclick = async (event) => {
    const button = event.target.closest(".edit");
    if (!button) return;
    if (!(await flushPeriodSave())) {
      $("#period-status").scrollIntoView({ block: "center" });
      return;
    }
    editCategory(button.closest("tr"));
  };
  sortTable(sortKey, ascending);
  const priorScope = scope;
  const charts = observeCharts();
  if (priorScope !== scope) clearTableFilters();
  else if (
    scope.period &&
    (!reportPeriods.has(scope.period) ||
      (scope.identity && periodIdentity(reportPeriods.get(scope.period)) !== scope.identity))
  )
    clearTableFilters();
  else filterTable(editedId);
  return charts;
}

async function leaveReport(url) {
  if (!(await flushPeriodSave())) {
    $("#period-status").scrollIntoView({ block: "center" });
    return;
  }
  await rememberAndLeave(session, url, {
    filters: filters(),
    sortKey,
    ascending,
    page,
    scope,
    navigation: [...navigationByMode],
    left: $("#txn-table").parentNode.scrollLeft,
    expanded: $("#toggle-filters").getAttribute("aria-expanded"),
  });
}

async function openDashboard() {
  const saved =
    session && !isPrivate && history.state?.reportReturn ? await restoreReturn(session) : null;
  if (saved) {
    for (const [mode, nav] of saved.navigation) navigationByMode.set(mode, nav);
    ({ sortKey, ascending, page, scope } = saved);
  }
  await bindDashboard(saved?.filters);
  if (saved) {
    $("#toggle-filters").setAttribute("aria-expanded", saved.expanded);
    $("#txn-table").parentNode.scrollLeft = saved.left;
    requestAnimationFrame(() => scrollTo(0, saved.y));
  }
}

if (session && !isPrivate) {
  document.addEventListener("click", (event) => {
    const link = event.target.closest('a[href="/settings"], a[href^="/budgets"]');
    if (!link || event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    leaveReport(link.href);
  });
}
openDashboard();
