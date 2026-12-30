// Periods share the report ledger. Cash flow and bank-date filters always use rows.
let reportPeriods = new Map();
let flushPeriodSave;

const monthFormat = new Intl.DateTimeFormat("en-US", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const monthLabel = (key) => monthFormat.format(new Date(key + "-01T00:00:00Z"));
const periodLabel = (period) =>
  period.end ? period.key + " – " + period.end : monthLabel(period.key);

function periodFigure(kind, period) {
  const button = document.createElement("button");
  button.className = "figure";
  button.title = "View matching transactions";
  button.dataset.kind = kind;
  button.dataset.options = JSON.stringify({ period: period.key });
  const amount = document.createElement("b");
  amount.className = "total";
  const value = document.createElement("span");
  value.textContent = money(period[kind]);
  amount.append(value);
  button.append(amount);
  return button;
}

function periodTable(periods, cycles) {
  $("#monthly-summary h2").textContent = cycles
    ? "Salary-to-Salary summary"
    : "Budget Month summary";
  $("#monthly-summary th").textContent = cycles ? "Cycle" : "Budget month";
  const body = $("#monthly-summary tbody");
  body.replaceChildren();
  for (const period of periods) {
    const row = body.insertRow();
    const label = row.insertCell();
    label.textContent = periodLabel(period);
    if (cycles) {
      const note = document.createElement("small");
      note.textContent = period.status + (period.corrected ? " · Corrected start" : "");
      label.append(document.createElement("br"), note);
    }
    for (const kind of ["income", "purchase", "refund", "expenses", "savings"]) {
      row.insertCell().append(periodFigure(kind, period));
    }
    const rate = row.insertCell();
    rate.className = "total";
    const text = document.createElement("span");
    text.textContent = period.rate ?? "—";
    rate.append(text);
  }
}

function showAllocations(budget) {
  const summary = $("#allocation-summary");
  if (budget.opening) {
    const line = document.createElement("span");
    line.append(
      budget.opening.label + " · " + monthLabel(budget.opening.key) + " ",
      maskedAmount(budget.opening.paise),
    );
    summary.append(line);
  }
  const next = budget.nextMonth;
  if (next) {
    const line = document.createElement("span");
    line.append(
      "Allocated to " + monthLabel(next.key) + " outside this report ",
      periodFigure("income", next),
    );
    summary.append(line);
  }
}

function installPeriodView() {
  // Keep the server-rendered Calendar Month values (including rounding) intact.
  const summary = $("#financial-summary").cloneNode(true);
  const table = $("#monthly-summary").cloneNode(true);
  const average = $("#monthly + p").cloneNode(true);
  const monthly = structuredClone(figures.monthly);
  const chartLabel = $("#monthly").getAttribute("aria-label");
  let initial = true;

  return (mode, result) => {
    const calendar = mode === "calendar",
      cycles = mode === "salary";
    const title = cycles ? "Salary-to-Salary" : "Budget Month";
    reportPeriods.clear();
    $("#allocation-summary").replaceChildren();
    if (initial && calendar) {
      initial = false;
      return;
    }
    initial = false;
    $("#financial-summary").replaceWith(summary.cloneNode(true));
    $("#monthly-summary").replaceWith(table.cloneNode(true));
    $("#monthly + p").replaceWith(average.cloneNode(true));
    $(".overview h2").textContent = calendar ? "Monthly overview" : title + " overview";
    const chart = $("#monthly");
    chart.setAttribute(
      "aria-label",
      calendar
        ? chartLabel
        : title + " income, net expenses and savings. Exact values in the summary table.",
    );
    figures.monthly = structuredClone(monthly);
    if (!calendar) {
      const { periods, nextMonth } = result;
      const entries = periods.flatMap((p) => p.entries);
      const adjustment = result.opening?.paise ?? 0;
      const totals = financialTotals(entries, adjustment);
      reportPeriods.set("all", { label: title, entries, adjustment });
      for (const p of periods) reportPeriods.set(p.key, { ...p, label: periodLabel(p) });
      if (nextMonth)
        reportPeriods.set(nextMonth.key, {
          ...nextMonth,
          label: "Allocated to " + monthLabel(nextMonth.key),
        });
      if (!cycles) showAllocations(result);
      for (const kind of ["income", "expenses", "purchase", "refund", "savings"]) {
        const button = $('#financial-summary [data-kind="' + kind + '"]');
        button.dataset.options = JSON.stringify({ period: "all" });
        button.querySelector("b span").textContent = money(totals[kind]);
      }
      const unit = cycles ? "cycle" : "budget month";
      $("#financial-summary small").textContent =
        periods.length + " " + unit + (periods.length === 1 ? "" : "s");
      $("#financial-summary small.total span").textContent = totals.rate
        ? totals.rate + " of income"
        : "Savings rate unavailable (zero income)";
      periodTable(periods, cycles);
      const regular = periods.filter((p) => !cycles || p.includeInAverage);
      const note = $("#monthly + p");
      note.textContent = cycles
        ? "Average net expenses per regular cycle "
        : "Average net expenses per budget month ";
      if (regular.length)
        note.append(maskedAmount(regular.reduce((sum, p) => sum + p.expenses, 0) / regular.length));
      else note.textContent = "No regular cycles to average.";
      if (cycles) note.append(" Partial and extended cycles are excluded. Coverage is uncertain.");
      const labels = periods.map((p) => (cycles ? p.key : monthLabel(p.key)));
      figures.monthly.layout.bargap = periods.length === 1 ? 0.64 : 0.3;
      for (const [i, kind] of ["income", "expenses", "savings"].entries()) {
        const trace = figures.monthly.data[i];
        trace.x = labels;
        trace.y = periods.map((p) => p[kind] / 100);
        if (cycles) {
          trace.customdata = periods.map((p) => periodLabel(p) + " · " + p.status);
          trace.hovertemplate = "%{customdata}<br>" + trace.hovertemplate;
        }
      }
    }
    if (pendingCharts.has(chart)) {
      Plotly.purge(chart);
      pendingCharts.delete(chart);
      renderChart(chart).catch(() => {
        chart.textContent = "Chart unavailable. See the report tables for exact values.";
      });
    }
  };
}

function periodSaver(state) {
  let pending, saving;
  const status = $("#period-status"),
    retry = $("#retry-periods");
  const saved = isPrivate ? "Saved for this private session" : "Saved to this report";
  status.textContent = !session
    ? "Changes stay in this open copy"
    : state.choices
      ? saved
      : "Changes save automatically";
  if (state.stale) {
    $("#period-warning").hidden = false;
    $("#period-warning").textContent =
      "Review changed which credits qualify as Salary. Unavailable choices were removed. Check the reporting cycle and paydays.";
  }
  async function drain() {
    retry.hidden = true;
    status.textContent = "Saving…";
    while (pending) {
      const choices = pending;
      try {
        const response = await fetch("/report/" + session + "/periods", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ revision: state.revision ?? 0, choices }),
        });
        if (!response.ok) {
          if (response.status === 409 || response.status === 404) {
            status.textContent =
              response.status === 409
                ? "Report changed elsewhere. Reload before editing."
                : "Report expired or deleted. Changes could not be saved.";
            return false;
          }
          throw new Error();
        }
        state.revision = (await response.json()).revision;
        if (pending === choices) pending = null;
      } catch {
        status.textContent = "Changes not saved. Retry before leaving.";
        retry.hidden = false;
        return false;
      }
    }
    status.textContent = saved;
    $("#period-warning").hidden = true;
    return true;
  }
  function save(choices) {
    if (!session) return;
    pending = choices;
    if (!saving) saving = drain().finally(() => (saving = null));
  }
  retry.onclick = () => save(pending);
  flushPeriodSave = () => saving ?? !pending;
  if (session) {
    const link = $("#download-html");
    link.onclick = async (event) => {
      event.preventDefault();
      if (!(await flushPeriodSave())) {
        status.scrollIntoView({ block: "center" });
        return;
      }
      try {
        const response = await fetch(link.href + "?revision=" + (state.revision ?? 0));
        if (response.status === 409) return alert("Report changed. Reload before downloading.");
        if (response.status === 404)
          return alert("Report expired or deleted. Download unavailable.");
        if (!response.ok) throw new Error();
        downloadFile(await response.blob(), "kaaslens-report.html");
      } catch {
        alert("Could not download HTML. Check the local app and try again.");
      }
    };
  }
  window.onbeforeunload = (event) => {
    if (pending) event.preventDefault();
  };
  return save;
}

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") $("#salary-tooltip").hidden = true;
});

function bindPeriods() {
  const state = JSON.parse($("#period-preferences").textContent);
  let choices = state.choices ?? {
    mode: "calendar",
    primary: {},
    allocations: {},
    opening: "",
    corrections: [],
  };
  const save = periodSaver(state);
  const render = installPeriodView();
  const { eligible, first, last, paydays } = salarySchedule(rows);
  const salary = $('#period-modes [value="salary"]');
  const multiple = first.slice(0, 7) !== last.slice(0, 7);
  salary.disabled = !multiple || !eligible.size;
  const unavailable = !multiple
    ? "Salary-to-Salary needs transactions in multiple months."
    : "Salary-to-Salary needs a positive Salary credit treated as income.";
  if (salary.disabled) {
    const label = salary.labels[0];
    const tooltip = $("#salary-tooltip");
    const help = [];
    if (!multiple)
      help.push("Only one month has activity. Include transactions from at least two months.");
    if (!eligible.size)
      help.push(
        "No qualifying payday found. In the app, find your pay deposit under Transactions. Set its category to Salary and its treatment to Income.",
      );
    tooltip.textContent = help.join("\n");
    label.tabIndex = 0;
    label.setAttribute("aria-describedby", tooltip.id);
    label.onmouseenter = label.onfocus = () => {
      tooltip.hidden = false;
      const bounds = label.getBoundingClientRect();
      const below = window.innerHeight - bounds.bottom;
      tooltip.classList.toggle("above", below < tooltip.offsetHeight + 10 && below < bounds.top);
    };
  }
  const opening = $("#opening"),
    boundary = $("#boundary");
  opening.value = choices.opening;
  $("#opening-month").textContent = "for " + monthLabel(first.slice(0, 7));
  const controls = [];
  for (const row of [...eligible.values()].sort(
    (a, b) => a.date.localeCompare(b.date) || a.order - b.order,
  )) {
    const line = document.createElement("div");
    line.className = "payday";
    const detail = document.createElement("span");
    detail.append(
      row.dataset.label + " · Credit " + (controls.length + 1) + " · ",
      maskedAmount(row.paise),
    );
    const primary = document.createElement("input");
    primary.type = "radio";
    primary.name = "primary-" + row.month;
    primary.value = row.id;
    primary.onchange = () => update({ primary: { ...choices.primary, [row.month]: row.id } });
    const move = document.createElement("input");
    move.type = "checkbox";
    move.value = row.id;
    move.onchange = () =>
      update({ allocations: { ...choices.allocations, [row.id]: move.checked } });
    line.append(detail);
    for (const [input, text] of [
      [primary, "Primary"],
      [move, "To " + monthLabel(followingMonth(row.month))],
    ]) {
      const label = document.createElement("label");
      input.setAttribute(
        "aria-label",
        text + " · " + row.dataset.label + " · Credit " + (controls.length + 1),
      );
      label.append(input, text);
      line.append(label);
    }
    $("#paydays").append(line);
    controls.push({ row, primary, move });
  }

  function update(patch) {
    const next = { ...choices, ...patch };
    let result;
    try {
      if (next.mode === "budget") result = budgetMonths(rows, next);
      if (next.mode === "salary") result = salaryCycles(rows, next);
    } catch (error) {
      $("#period-error").textContent = error.message;
      return false;
    }
    $("#period-error").textContent = "";
    choices = next;
    const budget = choices.mode === "budget",
      cycles = choices.mode === "salary";
    const selected = $('#period-modes [value="' + choices.mode + '"]');
    selected.checked = true;
    $("#print-period").textContent = selected.labels[0].textContent.trim();
    const hint = budget
      ? "Move selected salary credits to the following month. Purchases and refunds stay on their bank dates."
      : cycles
        ? "Each cycle starts on payday and ends the day before the next payday. The chart labels show start dates."
        : "Group income and expenses by bank date.";
    $("#period-hint").textContent = hint + (salary.disabled ? " " + unavailable : "");
    $("#payday-settings").hidden = !budget && !cycles;
    $("#payday-settings summary").textContent = budget
      ? "Paydays and allocations"
      : "Paydays and cycle boundaries";
    $("#opening-settings").hidden = !budget;
    $("#payday-help").textContent = !eligible.size
      ? "No qualifying Salary credits in this report."
      : "Choose one primary payday per month for both views." +
        (budget
          ? " Checked credits fund the month shown. Uncheck to keep pay in its bank month."
          : "");
    for (const { row, primary, move } of controls) {
      primary.checked = (result?.paydays ?? paydays).get(row.month).id === row.id;
      move.parentElement.hidden = !budget;
      if (budget) move.checked = result.moved.has(row.id);
    }
    $("#correction-form").hidden =
      !cycles ||
      !(choices.corrections.length || result.periods.some((p) => p.status === "Extended"));
    $("#boundaries").replaceChildren();
    for (const day of choices.corrections) {
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Remove " + day;
      remove.onclick = () => update({ corrections: choices.corrections.filter((d) => d !== day) });
      $("#boundaries").append(remove);
    }
    render(choices.mode, result);
    if (patch) {
      if (scope.period) clearTableFilters();
      save(choices);
    }
    return true;
  }
  $("#period-modes").onchange = (event) => update({ mode: event.target.value });
  $("#opening-form").onsubmit = (event) => {
    event.preventDefault();
    opening.blur();
  };
  opening.onchange = () => {
    const value = opening.value.trim().replace(/^0+(?=\d)/, "");
    if (!update({ opening: value })) {
      $("#period-error").textContent += " The previous amount still applies.";
    }
    opening.value = choices.opening;
  };
  $("#correction-form").onsubmit = (event) => {
    event.preventDefault();
    if (update({ corrections: [...choices.corrections, boundary.value] })) boundary.value = "";
  };
  update();
  $("#period-controls").hidden = false;
}
