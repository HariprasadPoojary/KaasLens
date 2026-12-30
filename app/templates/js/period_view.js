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
  return amountButton(kind, period[kind], { period: period.key });
}

function periodTable(periods, cycles, calendar) {
  $("#monthly-summary h2").textContent = cycles
    ? "Salary-to-Salary summary"
    : calendar
      ? "Calendar Month summary"
      : "Budget Month summary";
  $("#monthly-summary th").textContent = cycles ? "Cycle" : calendar ? "Month" : "Budget month";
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

// Navigation is deliberately local to this open tab, including across an
// inline correction. Use both boundaries to detect a changed payday cycle.
const navigationByMode = new Map();
let postedMembership = null;
let dashboardGeneration = 0;
const allocatedCredits = new Map();
const periodIdentity = (p) => (p.end ? p.key + "/" + p.end : p.key);
const detailedLabel = (p) =>
  periodLabel(p) + (p.status ? " · " + p.status : "") + (p.corrected ? " · Corrected start" : "");

function coverageNote(periods) {
  const note = $("#coverage-note"),
    lines = [];
  const incomplete = periods.filter((p) => p.coverage === "incomplete");
  if (incomplete.length) {
    lines.push(
      "Incomplete coverage for " +
        incomplete.map(periodLabel).join(" and ") +
        ". A date cutoff, skipped entry or partial cycle limits these totals." +
        (periods.length === 2 ? " Changes are hidden." : ""),
    );
  } else if (periods.some((p) => p.coverage === "uncertain"))
    lines.push("Coverage is uncertain. Statements may omit activity within these dates.");
  for (const p of periods) {
    if (!p.entries.length)
      lines.push("No confirmed transactions belong to this period. It cannot be compared.");
    if (p.missingPay)
      lines.push(periodLabel(p) + " has no salary allocated from the previous month.");
  }
  note.hidden = !lines.length;
  note.textContent = lines.join(" ");
}

function comparisonTable(a, b) {
  const { coverage, summary, categories } = comparePeriods(a, b);
  const changes = coverage !== "incomplete";
  const notes = $("#comparison-notes");
  notes.replaceChildren();
  for (const p of [a, b])
    if (p.manual) {
      const line = document.createElement("p");
      line.append(
        periodLabel(p) + " includes manual opening salary of ",
        maskedAmount(p.adjustment),
        " in income and savings.",
      );
      notes.append(line);
    }
  if (changes)
    notes.append("Change is comparison minus baseline. Percentages require a positive baseline.");
  const table = $("#comparison-table");
  table.replaceChildren();
  const head = table.createTHead().insertRow();
  const titles = ["Measure", "Baseline · " + detailedLabel(a), "Comparison · " + detailedLabel(b)];
  if (changes) titles.push("Change", "Change %");
  for (const title of titles) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = title;
    head.append(th);
  }
  const labels = {
    income: "Income",
    purchase: "Purchases",
    refund: "Refunds",
    expenses: "Net spending",
    savings: "Savings",
  };
  function group(metrics, category) {
    const body = table.createTBody();
    if (category !== undefined) {
      const name = document.createElement("th");
      name.scope = "rowgroup";
      name.colSpan = titles.length;
      name.textContent = category;
      body.insertRow().append(name);
    }
    for (const { kind, before, after, change, percent } of metrics) {
      const tr = tableRow(
        body,
        labels[kind],
        amountButton(kind, before, { period: a.key, category }),
        amountButton(kind, after, { period: b.key, category }),
      );
      if (changes) {
        tr.insertCell().append(maskedAmount(change));
        tr.insertCell().append(maskedText(percent === null ? "—" : percent + "%"));
      }
      Array.from(tr.cells).forEach((cell, i) => (cell.dataset.title = titles[i]));
      if (kind === "expenses") tr.className = "net-line";
    }
  }
  group(summary);
  for (const c of categories) group(c.figures, c.category);
  if (!categories.length) notes.append(" Neither period has purchases or refunds.");
}

function renderFinancial(mode, result, selected) {
  const cycles = mode === "salary",
    calendar = mode === "calendar";
  const title = $("#print-period").textContent;
  const periods = selected
    ? [selected]
    : result.periods.filter((p) => cycles || p.posted.length || p.entries.length);
  const entries = periods.flatMap((p) => p.entries);
  const adjustment = selected ? selected.adjustment : (result.opening?.paise ?? 0);
  const totals = financialTotals(entries, adjustment);
  reportPeriods.set("all", { label: title, entries, adjustment });
  if (mode === "budget") {
    if (!selected) showAllocations(result);
    else {
      if (selected.manual) showAllocations({ opening: result.opening });
      for (const row of [
        ...selected.entries.filter((r) => r.month !== selected.key),
        ...selected.posted.filter((r) => result.moved.has(r.id)),
      ]) {
        const line = document.createElement("span");
        const incoming = row.month !== selected.key;
        line.append(
          "Salary posted " + row.dataset.label + " · ",
          maskedAmount(row.paise),
          incoming
            ? " included in this month’s income"
            : " allocated to " +
                monthLabel(followingMonth(row.month)) +
                (result.nextMonth?.key === followingMonth(row.month) ? " outside this report" : ""),
        );
        $("#allocation-summary").append(line);
      }
    }
  }
  for (const kind of ["income", "expenses", "purchase", "refund", "savings"]) {
    const button = $('#financial-summary [data-kind="' + kind + '"]');
    button.dataset.options = JSON.stringify({ period: selected?.key ?? "all" });
    button.querySelector("b span").textContent = money(totals[kind]);
  }
  const unit = cycles ? "cycle" : calendar ? "month" : "budget month";
  $("#financial-summary small").textContent = selected
    ? detailedLabel(selected)
    : periods.length + " " + unit + (periods.length === 1 ? "" : "s");
  $("#financial-summary small.total span").textContent = totals.rate
    ? totals.rate + " of income"
    : "Savings rate unavailable (zero income)";
  periodTable(periods, cycles, calendar);
  const regular = periods.filter((p) => !cycles || p.includeInAverage);
  const note = $("#monthly + p");
  if (selected) note.textContent = detailedLabel(selected);
  else {
    note.textContent = cycles
      ? "Average net expenses per regular cycle "
      : "Average net expenses per budget month ";
    if (regular.length)
      note.append(maskedAmount(regular.reduce((sum, p) => sum + p.expenses, 0) / regular.length));
    else note.textContent = "No regular cycles to average.";
    if (cycles) note.append(" Partial and extended cycles are excluded. Coverage is uncertain.");
  }
  $(".overview h2").textContent = title + " overview";
  $("#monthly").setAttribute(
    "aria-label",
    title + " income, net expenses and savings. Exact values in the summary table.",
  );
  const labels = periods.map((p) => (cycles ? p.key : monthLabel(p.key)));
  figures.monthly.layout.bargap = periods.length === 1 ? 0.64 : 0.3;
  for (const [i, kind] of ["income", "expenses", "savings"].entries()) {
    const trace = figures.monthly.data[i];
    trace.x = labels;
    trace.y = periods.map((p) => p[kind] / 100);
    if (cycles) {
      trace.customdata = periods.map(detailedLabel);
      trace.hovertemplate = "%{customdata}<br>" + trace.hovertemplate;
    }
  }
  if (selected) {
    scopedCash(selected.posted);
    scopedRankings(selected.posted);
    scopedSpending(selected);
  }
}

function installPeriodView() {
  const original = $("#dashboard-content").cloneNode(true);
  const range = $(".dashboard-heading strong").textContent;
  const accounts = $(".context strong").textContent;
  const picker = $("#browse-period"),
    previous = $("#previous-period"),
    next = $("#next-period");
  const compare = $("#compare-periods"),
    baseline = $("#baseline"),
    comparison = $("#comparison");
  let nav,
    mode,
    result,
    initial = true;
  function choose(key) {
    nav.key = key;
    draw();
  }
  picker.onchange = () => choose(picker.value);
  previous.onclick = () => choose(picker.options[picker.selectedIndex - 1].value);
  next.onclick = () => choose(picker.options[picker.selectedIndex + 1].value);
  compare.onclick = () => {
    nav.comparing = !nav.comparing;
    draw();
  };
  $("#swap-periods").onclick = () => {
    nav.pair.reverse();
    draw();
  };
  baseline.onchange = comparison.onchange = () => {
    nav.pair = [baseline.value, comparison.value];
    draw();
  };
  function draw(message = "") {
    dashboardGeneration++;
    const periods = result.periods;
    reportPeriods.clear();
    allocatedCredits.clear();
    if (mode === "budget") {
      for (const p of periods)
        for (const row of p.entries) if (row.month !== p.key) allocatedCredits.set(row, p.key);
    }
    for (const p of periods) reportPeriods.set(p.key, { ...p, label: periodLabel(p) });
    if (result.nextMonth)
      reportPeriods.set(result.nextMonth.key, {
        ...result.nextMonth,
        label: "Allocated to " + monthLabel(result.nextMonth.key),
      });
    const selected = periods.find((p) => periodIdentity(p) === nav.key);
    if (nav.key && !selected) {
      scope = {};
      message = "The chosen period changed. Showing All periods.";
      nav.key = "";
    }
    picker.value = nav.key;
    previous.disabled = picker.selectedIndex <= 1;
    next.disabled = !selected || picker.selectedIndex === periods.length;
    const available = periods.filter((p) => p.entries.length);
    const eligible = available.filter((p) => p.status !== "Partial");
    const byId = new Map(available.map((p) => [periodIdentity(p), p]));
    if (nav.pair && !nav.pair.every((key) => !key || byId.has(key))) {
      if (nav.comparing) scope = {};
      nav.pair = null;
      message = "The comparison periods changed. Choose a new pair.";
    }
    if (!nav.pair && eligible.length >= 2) nav.pair = eligible.slice(-2).map(periodIdentity);
    if (available.length < 2) nav.comparing = false;
    const comparing = nav.comparing;
    compare.disabled = available.length < 2;
    compare.setAttribute("aria-pressed", String(comparing));
    compare.textContent = comparing ? "Back to dashboard" : "Compare periods";
    $("#browse-controls").hidden = comparing;
    $("#compare-controls").hidden = !comparing;
    if (eligible.length < 2)
      message +=
        " Comparison needs two periods with confirmed transactions. " +
        (available.length < 2
          ? "Try another view or upload statements together."
          : "Select a Partial cycle manually or try another view.");
    $("#navigation-note").textContent = message.trim();
    if (!initial) {
      chartObserver?.disconnect();
      for (const chart of all(".js-plotly-plot")) Plotly.purge(chart);
      $("#dashboard-content").replaceWith(original.cloneNode(true));
      figures = JSON.parse($("#figures").textContent);
    }
    $("#dashboard-content").hidden = comparing;
    $("#comparison-panel").hidden = !comparing;
    $(".context strong").textContent = accounts;
    const active = comparing ? null : selected;
    postedMembership = active ? new Set(active.posted) : null;
    $('.dashboard-heading a[href="#transactions"]').textContent =
      "Transactions (" + (postedMembership?.size ?? rows.length) + ")";
    $(".dashboard-heading h1").textContent = comparing
      ? "Spending comparison"
      : "Financial dashboard";
    $(".dashboard-heading strong").textContent = active ? detailedLabel(active) : range;
    coverageNote(active ? [active] : []);
    if (comparing) {
      const [a, b] = (nav.pair ?? []).map((key) => byId.get(key));
      for (const [select, self, other] of [
        [baseline, a, b],
        [comparison, b, a],
      ]) {
        const options = available.map((p) => {
          const option = new Option(detailedLabel(p), periodIdentity(p));
          option.disabled = p === other;
          return option;
        });
        if (!self) options.unshift(new Option("Choose a period", ""));
        select.replaceChildren(...options);
        select.value = self ? periodIdentity(self) : "";
      }
      $("#swap-periods").disabled = !a || !b;
      if (a && b) {
        coverageNote([a, b]);
        comparisonTable(a, b);
      } else {
        $("#comparison-table").replaceChildren();
        $("#comparison-notes").textContent = "Choose both periods to include a Partial cycle.";
      }
    } else if (active || mode !== "calendar") renderFinancial(mode, result, active);
    const rangeLabel = comparing
      ? canPrint()
        ? "Comparison · " +
          baseline.selectedOptions[0].text +
          " vs " +
          comparison.selectedOptions[0].text
        : "Select both periods before printing"
      : active
        ? detailedLabel(active)
        : "All periods";
    $("#print-range").textContent = rangeLabel;
    $("#pdf-scope").textContent =
      "PDF · " +
      $("#print-period").textContent +
      " · " +
      rangeLabel +
      (comparing && canPrint() ? " · Full includes all report transactions." : "");
    $("#report").classList.toggle("single-period", !!active);
    $("#pdf").disabled = !canPrint();
    if (!initial) {
      watchDashboard();
      clearTableFilters();
    }
    initial = false;
  }
  return (view, schedule) => {
    const switched = mode && mode !== view;
    const previousChoice = nav?.key;
    mode = view;
    result = schedule;
    if (!navigationByMode.has(mode)) navigationByMode.set(mode, { key: "", comparing: false });
    nav = navigationByMode.get(mode);
    picker.replaceChildren(
      new Option("All periods", ""),
      ...result.periods.map((p) => new Option(detailedLabel(p), periodIdentity(p))),
    );
    draw(
      switched && previousChoice && !nav.key
        ? "Showing All periods in this view. Your previous selection stays in its view."
        : "",
    );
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
  const evidence = JSON.parse($("#statement-coverage").textContent);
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
      result = reportingSchedule(rows, next, evidence);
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
