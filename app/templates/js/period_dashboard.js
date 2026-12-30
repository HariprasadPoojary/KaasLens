// Rebuild scoped summaries from the ledger before applying display limits.
function cashTotals(entries) {
  let incoming = 0,
    outgoing = 0;
  for (const row of entries) {
    if (row.paise > 0) incoming += row.paise;
    else outgoing -= row.paise;
  }
  return { in: incoming, out: outgoing, all: incoming - outgoing };
}

function amountButton(kind, amount, options = {}) {
  const button = document.createElement("button");
  button.className = "figure";
  button.title = "View matching transactions";
  button.dataset.kind = kind;
  button.dataset.options = JSON.stringify(options);
  const value = document.createElement("b");
  value.append(maskedAmount(amount));
  button.append(value);
  return button;
}

function tableRow(body, ...values) {
  const tr = body.insertRow();
  for (const value of values) tr.insertCell().append(value);
  return tr;
}

function scopedCash(posted) {
  const totals = cashTotals(posted);
  for (const kind of ["in", "out", "all"]) {
    $('#financial-summary [data-kind="' + kind + '"] b span').textContent = money(totals[kind]);
  }
  const accounts = Map.groupBy(posted, (r) => r.dataset.group);
  $(".context strong").textContent =
    Array.from(accounts.values(), (group) => group[0].dataset.account).join(" / ") ||
    "No posted transactions";
  for (const [id, groups] of [
    ["cash-accounts", accounts],
    ["monthly-cash", Map.groupBy(posted, (r) => r.month)],
  ]) {
    const body = $("#" + id + " tbody");
    body.replaceChildren();
    for (const key of [...groups.keys()].sort()) {
      const group = groups.get(key),
        cash = cashTotals(group),
        account = id === "cash-accounts";
      tableRow(
        body,
        account ? group[0].dataset.account : monthLabel(key),
        ...["in", "out", "all"].map((kind) =>
          amountButton(kind, cash[kind], account ? { account: key } : { month: key }),
        ),
      );
    }
    if (!groups.size) tableRow(body, "No posted transactions").cells[0].colSpan = 4;
  }
}

function scopedRankings(posted) {
  const groups = Map.groupBy(
    posted.filter((r) => r.treatment === "purchase"),
    (r) => JSON.stringify([r.description, r.dataset.cat]),
  );
  const ranked = Array.from(groups.values(), (group) => ({
    row: group[0],
    count: group.length,
    total: financialTotals(group).purchase,
  })).sort((a, b) => b.total - a.total || a.row.description.localeCompare(b.row.description));
  for (const id of ["merchants", "upi"]) {
    const panel = $("#" + id);
    if (!panel) continue;
    const items = ranked
      .filter((item) => (item.row.dataset.cat === "UPI & Transfers") === (id === "upi"))
      .slice(0, id === "upi" ? 10 : 15);
    panel.hidden = !items.length;
    const body = panel.querySelector("tbody");
    body.replaceChildren();
    for (const { row, count, total } of items) {
      const {
        description,
        dataset: { cat: category, parts },
      } = row;
      const name = document.createElement("span");
      if (!parts) name.textContent = description;
      else
        JSON.parse(parts).forEach((part, i) => {
          if (i % 2) name.append(maskedText(part));
          else name.append(part);
        });
      tableRow(
        body,
        name,
        category,
        count,
        amountButton("purchase", total, { description, category }),
      );
    }
  }
}

function plotLabel(value) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function scopedShares(categories, total) {
  if (!figures.share) return;
  const chart = $("#share"),
    panel = chart.closest("section");
  if (!total) {
    panel.querySelector(".distribution").remove();
    panel.querySelector("p").textContent =
      "No purchases in this period. Refunds are counted separately.";
    return;
  }
  const ordered = Array.from(categories, ([label, c]) => ({
    label,
    value: c.purchase,
    categories: [label],
  }))
    .filter((c) => c.value)
    .sort((a, b) => b.value - a.value);
  const slices = ordered.slice(0, 7),
    rest = ordered.slice(7);
  if (rest.length)
    slices.push({
      label: "Remaining categories",
      value: rest.reduce((sum, c) => sum + c.value, 0),
      categories: rest.map((c) => c.label),
    });
  const trace = figures.share.data[0];
  trace.labels = slices.map((c) => plotLabel(c.label));
  trace.values = slices.map((c) => c.value / 100);
  const key = $(".slice-key");
  key.replaceChildren();
  for (const [i, c] of slices.entries()) {
    const button = amountButton("purchase", c.value, { categories: c.categories });
    const dot = document.createElement("i"),
      label = document.createElement("span"),
      percent = document.createElement("b");
    dot.style.background = trace.marker.colors[i];
    label.textContent = c.label;
    percent.textContent = ((100 * c.value) / total).toFixed(1) + "%";
    button.replaceChildren(dot, label, percent);
    key.append(button);
  }
  const top = slices[0];
  panel
    .querySelector("p")
    .replaceChildren(
      "Largest share · " + top.label + " ",
      amountButton("purchase", top.value, { category: top.label }),
    );
}

function scopedSpending(p) {
  const categories = expenseCategories(p.entries);
  const body = $("#categories tbody");
  body.replaceChildren();
  for (const [category, c] of categories) {
    tableRow(
      body,
      category,
      c.count,
      ...["purchase", "refund", "expenses"].map((kind) =>
        amountButton(kind, c[kind], { category }),
      ),
      (p.purchase ? (100 * c.purchase) / p.purchase : 0).toFixed(1) + "%",
    );
  }
  scopedShares(categories, p.purchase);
  if (!categories.size) {
    tableRow(body, "No purchases or refunds to summarize.").cells[0].colSpan = 6;
    for (const chart of all("#daily, #net")) {
      const panel = chart.closest("section");
      panel.replaceChildren(panel.querySelector("h2"), "No purchases or refunds in this period.");
    }
    return;
  }
  const net = figures.net,
    bars = net.data[0],
    top = [...categories].slice(0, 12);
  bars.x = top.map(([, c]) => c.expenses / 100);
  bars.y = top.map((_, i) => i);
  bars.customdata = top.map(([name]) => plotLabel(name));
  bars.marker.color = bars.x.map((x) => (x >= 0 ? "#d76237" : "#008570"));
  net.layout.height = Math.max(205, 44 * top.length + 52);
  net.layout.yaxis.tickvals = bars.y;
  net.layout.yaxis.ticktext = top.map(([name]) =>
    plotLabel(name.length > 22 ? name.slice(0, 21) + "…" : name),
  );
  $("#net").previousElementSibling.textContent =
    (categories.size > 12 ? "Top 12 by net expenses. " : "") +
    "Negative amounts mean refunds exceeded purchases.";
  const days = new Map();
  for (const r of p.entries)
    if (["purchase", "refund"].includes(r.treatment))
      days.set(r.date, (days.get(r.date) ?? 0) - r.paise);
  const daily = figures.daily,
    line = daily.data[0];
  line.x = [...days.keys()].sort();
  line.y = line.x.map((day) => days.get(day) / 100);
  line.mode = days.size <= 60 ? "lines+markers" : "lines";
  daily.layout.height = Math.min(440, Math.max(268, 40 * categories.size));
  daily.layout.xaxis.tickmode = days.size === 1 ? "array" : "auto";
  daily.layout.xaxis.tickvals = days.size === 1 ? line.x : undefined;
  const peak = line.x.reduce((a, b) => (days.get(a) >= days.get(b) ? a : b));
  $("#daily + p")?.remove();
  if (days.get(peak) > 0) {
    const note = document.createElement("p");
    note.append(
      "Highest net spending on " + peak + " ",
      amountButton("expenses", days.get(peak), { day: peak }),
    );
    $("#daily").after(note);
  }
}
