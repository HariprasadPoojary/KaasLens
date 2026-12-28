const historySearch = document.getElementById("history-search");
const historyStatus = document.getElementById("history-status");
const historyList = document.getElementById("recent-sessions");
let loadingHistory = false;
function filterHistory() {
    const query = historySearch.value.trim().toLowerCase();
    let count = 0;
    for (const item of historyList.querySelectorAll(".session-entry")) {
        item.hidden = !item.querySelector(".session-info").textContent.toLowerCase().includes(query);
        if (!item.hidden) count++;
    }
    historyStatus.textContent = query
        ? (count ? `${count} matching report${count === 1 ? "" : "s"}` : "No matching reports. Try a different filename or date.")
        : "";
}
async function loadHistory() {
    const button = document.getElementById("more-reports");
    if (!button) return filterHistory();
    if (loadingHistory) return;
    loadingHistory = true;
    historyList.inert = true;
    button.disabled = true;
    historyStatus.textContent = "Loading saved reports…";
    try {
        const response = await fetch("/api/history");
        if (!response.ok) throw new Error();
        const fresh = document.createElement("template");
        fresh.innerHTML = await response.text();
        historyList.replaceChildren(fresh.content);
        filterHistory();
    } catch {
        historyStatus.textContent = "Could not load older reports. Select Show all reports to retry.";
        button.disabled = false;
    } finally {
        historyList.inert = false;
        loadingHistory = false;
    }
}
historySearch.oninput = loadHistory;
if (historySearch.value) loadHistory();

async function deleteSession(sessionId) {
    if (
        !window.confirm(
            "Delete this report and its saved session? This cannot be undone.",
        )
    )
        return;
    let response;
    try {
        response = await fetch(
            `/api/sessions/${encodeURIComponent(sessionId)}`,
            { method: "DELETE" },
        );
    } catch {
        window.alert("Could not reach the app to delete the session.");
        return;
    }
    if (!response.ok) {
        const error = await response.json();
        window.alert(error.error || "Could not delete the session.");
        return;
    }
    document
        .querySelector(`[data-session-id="${sessionId}"]`)
        ?.remove();
    if (document.getElementById("more-reports") && !historyList.querySelector(".session-entry")) {
        await loadHistory();
        return;
    }
    filterHistory();
    if (!document.querySelector(".session-entry")) {
        historySearch.value = "";
        historyStatus.textContent = "";
        document.getElementById("recent-sessions").innerHTML =
            '<p class="recent-empty">No saved reports yet</p>';
    }
}


window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });
