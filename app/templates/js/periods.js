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
function summarizePeriods(ledger, periodFor = (row) => row.month, opening = null) {
  const groups = new Map();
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
