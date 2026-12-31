const sessionId = __SESSION_ID__;
const privateMode = "__REVIEW_MODE__" === "private";
document.getElementById("mode-description").textContent = privateMode
  ? "Changes apply only to this private report"
  : "Use the dashboard to remember other merchants";
const overrides = {};
const records = [...document.getElementById("records").content.children];
const search = document.getElementById("review-search");
const picker = document.getElementById("page");
const table = document.querySelector("#queue tbody");
const size = 50;
let results = records,
  current = 0,
  locked = false;
function showPage(index) {
  const pages = Math.ceil(results.length / size);
  current = Math.max(0, Math.min(index, pages - 1));
  const start = current * size;
  document.getElementById("pages").hidden = pages < 2;
  document.getElementById("prev").disabled = current === 0;
  document.getElementById("next").disabled = current >= pages - 1;
  if (picker.length !== pages) {
    picker.replaceChildren();
    for (let i = 0; i < pages; i++) picker.add(new Option(`Page ${i + 1} of ${pages}`, i));
  }
  picker.selectedIndex = current;
  document.getElementById("review-count").textContent = results.length
    ? `${start + 1}–${Math.min(start + size, results.length)} of ${results.length}`
    : "No matches. Try another description.";
  table.replaceChildren();
  for (const record of results.slice(start, start + size)) {
    const d = record.dataset;
    const row = table.insertRow();
    row.insertCell().textContent = d.date;
    row.insertCell().textContent = record.textContent;
    const amount = row.insertCell();
    amount.textContent = d.amount;
    amount.className = d.amount.startsWith("+") ? "pos" : "neg";
    row.insertCell().textContent = d.category;
    const select = document.getElementById(d.kind).content.firstElementChild.cloneNode(true);
    select.prepend(new Option("Keep " + d.category, ""));
    select.dataset.idx = d.idx;
    select.className = "cat-select";
    select.setAttribute("aria-label", "Category for " + record.textContent);
    select.value = overrides[d.idx] || "";
    select.disabled = locked;
    select.classList.toggle("changed", !!select.value);
    row.insertCell().append(select);
  }
}
table.onchange = ({ target }) => {
  const key = target.dataset.idx;
  if (target.value) overrides[key] = target.value;
  else delete overrides[key];
  target.classList.toggle("changed", !!target.value);
  updateCount();
};
search.oninput = () => {
  const q = search.value.trim().toLowerCase();
  results = records.filter((record) => record.textContent.toLowerCase().includes(q));
  showPage(0);
};
function movePage(index) {
  showPage(index);
  const queue = document.getElementById("queue");
  const controls = document.querySelector(".review-tools");
  window.scrollBy(0, queue.getBoundingClientRect().top - controls.offsetHeight - 8);
  queue.scrollLeft = 0;
}
picker.onchange = () => movePage(picker.selectedIndex);
document.getElementById("prev").onclick = () => movePage(current - 1);
document.getElementById("next").onclick = () => movePage(current + 1);
showPage(0);
window.addEventListener("beforeunload", (event) => {
  if (locked || !Object.keys(overrides).length) return;
  event.preventDefault();
  event.returnValue = true;
});
function updateCount() {
  const n = Object.keys(overrides).length;
  document.getElementById("save-btn").disabled = !n || locked;
  const el = document.getElementById("change-count");
  el.innerHTML = n > 0 ? `<strong>${n}</strong> change${n !== 1 ? "s" : ""} pending` : "";
}
async function saveChanges() {
  if (!Object.keys(overrides).length) {
    document.getElementById("status").textContent = "No changes to save";
    return;
  }
  const btn = document.getElementById("save-btn");
  const status = document.getElementById("status");
  btn.disabled = locked = true;
  showPage(current);
  status.innerHTML = "Updating report…";
  try {
    const res = await fetch(`/review/${sessionId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        overrides,
        remember: document.getElementById("remember-rules")?.checked || false,
      }),
    });
    if (!res.ok) {
      const e = await res.json();
      throw new Error(e.error);
    }
    const data = await res.json();
    if (data.rules || data.notice) {
      status.textContent = data.notice || "Corrections saved.";
      if (data.rules) showRules(data.rules, status);
      const link = document.createElement("a");
      link.href = data.report_url;
      link.textContent = "Open updated dashboard";
      status.append(" ", link);
      document.getElementById("change-count").textContent = "";
    } else window.location.href = data.report_url;
  } catch (err) {
    status.textContent = err.message;
    btn.disabled = locked = false;
    showPage(current);
  }
}

document.getElementById("save-btn").onclick = saveChanges;

function leaveReport(url) {
  return rememberAndLeave(sessionId, url, {
    search: search.value,
    current,
    left: document.getElementById("queue").scrollLeft,
  });
}
if (!privateMode && history.state?.reportReturn) {
  restoreReturn(sessionId).then((saved) => {
    if (!saved) return;
    search.value = saved.search;
    search.oninput();
    showPage(saved.current);
    document.getElementById("queue").scrollLeft = saved.left;
    requestAnimationFrame(() => scrollTo(0, saved.y));
  });
}
