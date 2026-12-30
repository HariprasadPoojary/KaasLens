// The report source always supplies signed decimal strings with two places.
// Keep the confirmed reference and original order even after table sorting.
function reportingEntry(d, order) {
  const paise = Number(d.amount.replace(".", ""));
  return {
    id: d.idx,
    order,
    date: d.date,
    month: d.date.slice(0, 7),
    paise,
    treatment: d.treatment,
    salary: d.cat === "Salary" && d.type === "credit" && d.treatment === "income" && paise > 0,
  };
}

// Each confirmed row has a single destination. Periods reference the ledger
// directly so a drill-down never needs to reconstruct membership from dates.
function summarizePeriods(ledger, periodFor = (row) => row.month, opening = null, keys = []) {
  // A salary-only month can lose its only row, and a corrected cycle may be quiet.
  const groups = new Map(keys.map((key) => [key, []]));
  if (opening) groups.set(opening.key, []);
  for (const row of ledger) {
    const key = periodFor(row);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  return Array.from(groups, ([key, entries]) => {
    const adjustment = opening?.key === key ? opening.paise : 0;
    return { key, entries, adjustment, ...financialTotals(entries, adjustment) };
  });
}

function financialTotals(entries, opening = 0) {
  let income = opening,
    purchase = 0,
    refund = 0;
  for (const row of entries) {
    if (row.treatment === "income") income += row.paise;
    if (row.treatment === "purchase") purchase -= row.paise;
    if (row.treatment === "refund") refund += row.paise;
  }
  const expenses = purchase - refund,
    savings = income - expenses;
  return {
    income,
    purchase,
    refund,
    expenses,
    savings,
    rate: income > 0 ? ((100 * savings) / income).toFixed(1) + "%" : null,
  };
}

function salarySchedule(ledger, primary = {}) {
  const eligible = new Map();
  const paydays = new Map();
  let first = ledger[0]?.date,
    last = first;
  for (const row of ledger) {
    if (row.date < first) first = row.date;
    if (row.date > last) last = row.date;
    if (!row.salary) continue;
    eligible.set(row.id, row);
    const current = paydays.get(row.month);
    if (
      !current ||
      row.date > current.date ||
      (row.date === current.date && row.order > current.order)
    ) {
      paydays.set(row.month, row);
    }
  }
  for (const [month, id] of Object.entries(primary)) {
    const row = eligible.get(id);
    if (row?.month !== month) throw new RangeError("Choose a Salary credit from that month.");
    paydays.set(month, row);
  }
  return { first, last, eligible, paydays };
}

// Use UTC calendar arithmetic so daylight saving and local time never change a bank date.
function followingMonth(month) {
  const date = new Date(month + "-01T00:00:00Z");
  date.setUTCMonth(date.getUTCMonth() + 1);
  return date.toISOString().slice(0, 7);
}

function openingSalary(value, first) {
  if (value === "") return null;
  if (!first || typeof value !== "string" || !/^\d+(\.\d{1,2})?$/.test(value)) {
    throw new RangeError("Enter a non-negative opening salary with up to two decimal places.");
  }
  const [rupees, fraction = ""] = value.split(".");
  const paise = Number(rupees + fraction.padEnd(2, "0"));
  if (!Number.isSafeInteger(paise)) throw new RangeError("Opening salary is too large.");
  return { key: first.slice(0, 7), paise, label: "Manual opening salary" };
}

function budgetMonths(ledger, { primary, allocations = {}, opening = "" } = {}) {
  const { first, last, eligible, paydays } = salarySchedule(ledger, primary);
  const adjustment = openingSalary(opening, first);
  const moved = new Set(Array.from(paydays.values(), (row) => row.id));
  // An explicit false keeps even the primary salary on its posting month.
  for (const [id, forward] of Object.entries(allocations)) {
    if (!eligible.has(id) || typeof forward !== "boolean") {
      throw new RangeError("Choose whether to move an eligible Salary credit.");
    }
    if (forward) moved.add(id);
    else moved.delete(id);
  }
  const months = [...new Set(ledger.map((row) => row.month))];
  const periods = summarizePeriods(
    ledger,
    (row) => (moved.has(row.id) ? followingMonth(row.month) : row.month),
    adjustment,
    months,
  );
  periods.sort((a, b) => a.key.localeCompare(b.key));
  const nextMonth = last && periods.at(-1).key > last.slice(0, 7) ? periods.pop() : null;
  const totalIncome = periods.reduce((sum, p) => sum + p.income, nextMonth?.income ?? 0);
  if (!Number.isSafeInteger(totalIncome)) throw new RangeError("Total income is too large.");
  return { periods, nextMonth, opening: adjustment, moved, paydays };
}

function cycleBoundaries(paydays, corrections) {
  const dates = Array.from(paydays.values(), (row) => row.date).sort();
  const first = dates[0],
    last = dates.at(-1);
  const months = new Set(paydays.keys());
  for (const date of corrections) {
    const parsed = new Date(date + "T00:00:00Z");
    if (
      typeof date !== "string" ||
      !Number.isFinite(parsed.getTime()) ||
      parsed.toISOString().slice(0, 10) !== date ||
      !first ||
      date <= first ||
      date >= last ||
      months.has(date.slice(0, 7))
    ) {
      throw new RangeError("Choose one valid date per missing month between paydays.");
    }
    months.add(date.slice(0, 7));
    dates.push(date);
  }
  return corrections.length ? dates.sort() : dates;
}

function salaryCycles(ledger, { primary, corrections = [] } = {}) {
  const { first, last, paydays } = salarySchedule(ledger, primary);
  const starts = cycleBoundaries(paydays, corrections);
  if (!starts.length || first.slice(0, 7) === last.slice(0, 7)) {
    return { available: false, periods: [], paydays };
  }
  const leading = first < starts[0];
  if (leading) starts.unshift(first);
  // Walk chronological rows once without reordering the transaction table.
  let index = 0;
  const ordered = [...ledger].sort((a, b) => a.date.localeCompare(b.date));
  const periods = summarizePeriods(
    ordered,
    (row) => {
      while (index + 1 < starts.length && row.date >= starts[index + 1]) index++;
      return starts[index];
    },
    null,
    starts,
  );
  for (const [i, period] of periods.entries()) {
    const next = starts[i + 1];
    const partial = (leading && i === 0) || !next;
    const extended = !partial && followingMonth(period.key.slice(0, 7)) < next.slice(0, 7);
    period.end = last;
    if (next) {
      const end = new Date(next + "T00:00:00Z");
      end.setUTCDate(end.getUTCDate() - 1);
      period.end = end.toISOString().slice(0, 10);
    }
    period.status = partial ? "Partial" : extended ? "Extended" : "Regular";
    period.corrected = corrections.includes(period.key);
    // Even two observed paydays cannot prove continuous statement coverage.
    period.coverage = "uncertain";
    period.includeInAverage = !partial && !extended;
    period.includeInComparison = !partial;
  }
  return { available: true, periods, paydays };
}
