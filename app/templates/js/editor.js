async function endPrivateSession() {
    try {
        const response = await fetch("/api/sessions/" + session, {method:"DELETE"});
        if (!response.ok && response.status !== 404) throw new Error();
        location.replace("/");
    } catch { alert("Could not end this session. Check the local app and try again."); }
}

async function editCategory(row) {
    const d = row.dataset;
    const dialog = $("#correction");
    const save = $("#editor button[type=submit]");
    save.disabled = true;
    $("#edit-error").textContent = "";
    $("#detail").textContent = row.cells[1].textContent;
    $("#edit-amount").textContent = row.cells[6].textContent;
    $("#category").replaceChildren();
    if (!isPrivate) $("#future").hidden = true;
    dialog.showModal();
    try {
        const info = await request("/review/" + session + "/categories/" + d.idx);
        for (const category of info.categories) $("#category").add(new Option(category,category));
        $("#category").value = d.cat;
        if (!isPrivate) {
            $("#future").hidden = !info.direction;
            $("#remember").checked = Boolean(info.direction);
            $("#merchant").value = info.merchant;
            $("#direction").textContent = info.direction;
            $("#conflict").textContent = info.matches.length
                ? "Matching rules in order — " + info.matches.join(", ") + ". A new merchant rule takes priority."
                : "A specific merchant rule takes priority on future imports.";
        }
        save.disabled = false;
        $("#category").focus();
        $("#editor").onsubmit = async event => {
            event.preventDefault();
            save.disabled = true;
            try {
                const remember = !isPrivate && $("#remember").checked;
                const payload = {overrides:{[d.idx]:$("#category").value}, remember};
                if (remember) payload.merchant = $("#merchant").value.trim();
                const result = await request("/review/" + session, payload);
                dialog.close();
                await refreshReport(row, result);
            } catch (error) {
                if (dialog.open) $("#edit-error").textContent = error.message;
                else alert("Correction saved. Reload the report to see updated totals.");
                save.disabled = false;
            }
        };
    } catch (error) { $("#edit-error").textContent = error.message; }
}

// Refresh from the authoritative analysis without putting filters or private rows in storage.
async function refreshReport(row, result) {
    const state = filters(), y = row.getBoundingClientRect().top;
    const left = $("#txn-table").parentNode.scrollLeft;
    const response = await fetch(location.pathname, {cache:"no-store"});
    if (!response.ok) throw new Error();
    const fresh = new DOMParser().parseFromString(await response.text(), "text/html");
    chartObserver?.disconnect();
    for (const chart of all(".js-plotly-plot")) Plotly.purge(chart);
    // Keep the current page's privacy choice across an inline category correction.
    fresh.querySelector("#toggle-totals").replaceWith($("#toggle-totals"));
    fresh.querySelector("main").classList.toggle("totals-visible", $("main").classList.contains("totals-visible"));
    $("main").replaceWith(fresh.querySelector("main"));
    await bindDashboard(state, row.dataset.idx);
    const updated = all("#txn-table tbody tr").find(r => r.dataset.idx === row.dataset.idx);
    const feedback = $("#feedback");
    feedback.className = "notice ok";
    feedback.textContent = result.notice || "Category saved. Only this transaction changed.";
    if (result.rules?.length) showRules(result.rules, feedback);
    const visible = updated?.isConnected;
    if (!visible) feedback.append(" The edited row no longer matches these filters.");
    const target = visible ? updated.querySelector("button") : $("#transactions");
    target.focus({preventScroll:true});
    $("#txn-table").parentNode.scrollLeft = left;
    if (visible) window.scrollBy(0, updated.getBoundingClientRect().top - y);
    else target.scrollIntoView();
}

if (session) $("#cancel-edit").onclick = () => $("#correction").close();
if (isPrivate) window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });
