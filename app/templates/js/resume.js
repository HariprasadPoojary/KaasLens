// Form values stay in the server's temporary preview. Only view preferences go in the tab.
const previewPanel = document.getElementById("preview-panel");
const draftStatus = document.getElementById("draft-status");
const resumePanel = document.getElementById("resume-panel");
const selectionPanel = document.getElementById("selection-panel");
let drafts = {};
let dirty = false;
let saving = null;
let debounce;
let expires;
let storageAvailable = true;
let failedSelection = null;
let restoreFailures = 0;
const resumeRetry = document.getElementById("resume-retry");
const resumeNew = document.getElementById("resume-new");
resumeRetry.onclick = resumePreview;
resumeNew.onclick = startNewImport;

const expiryWarning = document.getElementById("preview-expiry");
const keepReviewing = document.createElement("button");
keepReviewing.type = "button";
keepReviewing.textContent = "Keep reviewing";
keepReviewing.onclick = () => {
	if (!activePreview || reviewBusy) return;
	if (dirty || saving) return flushDrafts();
	return reloadPreview();
};
expiryWarning.querySelector("a").replaceWith(keepReviewing);
document.querySelector(".mast").append(expiryWarning);

const retrySelection = document.getElementById("retry-selection");
retrySelection.onclick = () => {
	if (failedSelection) updateReview(failedSelection);
};

function draftUsage(body) {
	const limits = activePreview.draft_limits;
	const bytes = new TextEncoder().encode(body).length;
	const count = Object.keys(drafts).length;
	if (!count) return 0;
	// Count UTF-8 bytes, reserving space for edits on unchecked sheets.
	const overhead =
		JSON.stringify({ revision: activePreview.revision, drafts: {} })
			.length - 2;
	return Math.max(
		count / limits.groups,
		bytes / limits.request,
		(bytes - overhead) / limits.bytes,
	);
}

function draftBody() {
	return JSON.stringify({ revision: activePreview.revision, drafts });
}

function viewState() {
	const sections = {};
	for (const detail of previewPanel.querySelectorAll(
		"details[data-section]",
	)) {
		sections[detail.dataset.section] = detail.open;
	}
	return { scroll: window.scrollY, sections };
}

function rememberPreview() {
	if (!activePreview) return;
	storageAvailable = importSession.write({
		id: activePreview.preview_id,
		expires,
		...viewState(),
	});
}

function touchPreview() {
	expires = Date.now() + activePreview.idle_seconds * 1000;
	rememberPreview();
}

function showDraftStatus() {
	document.getElementById("retry-save").hidden = true;
	const pending = Object.keys(drafts).length;
	retrySelection.hidden = !failedSelection;
	draftStatus.textContent = failedSelection
		? "Selection not applied. Retry or reload the preview."
		: !storageAvailable
			? "Tab storage unavailable · Stay on this page"
			: dirty
				? "Saving changes…"
				: pending && draftUsage(draftBody()) >= 0.85
					? "Draft almost full. Apply some edits before adding more."
					: pending
						? "Saved temporarily · Apply pending edits before confirming"
						: "Preview expires after 15 minutes of inactivity";
	document.getElementById("confirm-btn").disabled =
		!activePreview.can_confirm || pending > 0 || Boolean(failedSelection);
	document.getElementById("reset-drafts").hidden = !pending;
}

function clearPreview() {
	clearTimeout(debounce);
	dirty = false;
	activePreview = null;
	restoreFailures = 0;
	failedSelection = null;
	drafts = {};
	importSession.write(null);
	document.getElementById("preview-content").replaceChildren();
	previewPanel.hidden = resumePanel.hidden = true;
	selectionPanel.hidden = false;
}

function previewError(response, data) {
	if (response.status === 410) {
		clearPreview();
		throw new Error(
			"This preview expired or was cleared. Choose your statements again.",
		);
	}
	if (response.status === 409)
		document.getElementById("refresh-preview").hidden = false;
	throw new Error(data.error || "Could not update this preview.");
}

function startNewImport() {
	const state = importSession.read();
	if (
		!state ||
		reviewBusy ||
		!confirm(
			"Start a new import? You will lose this preview and all its changes.",
		)
	)
		return;
	// An unreachable server will expire the abandoned preview on its own.
	clearPreview();
	document.getElementById("file-input").focus({ preventScroll: true });
	fetch("/preview/" + state.id, { method: "DELETE", keepalive: true }).catch(
		() => {},
	);
}

async function resumePreview() {
	const state = importSession.read();
	if (!state || reviewBusy) return;
	history.scrollRestoration = "manual";
	selectionPanel.hidden = true;
	resumePanel.hidden = false;
	const status = document.getElementById("resume-status");
	resumeRetry.hidden = resumeNew.hidden = true;
	status.textContent = "Restoring your preview…";
	reviewBusy = true;
	try {
		const response = await fetch("/preview/" + state.id, {
			signal: AbortSignal.timeout(30000),
		});
		if (response.status === 410) {
			clearPreview();
			reportError(
				"This preview expired or was cleared. Choose your statements again.",
			);
			return;
		}
		if (!response.ok) throw new Error();
		const data = await response.json();
		failedSelection = null;
		renderPreview(data, state);
		restoreFailures = 0;
		resumePanel.hidden = true;
	} catch {
		status.textContent =
			"Could not restore the preview. Check that KaasLens is running.";
		resumeRetry.hidden = false;
		restoreFailures++;
		resumeNew.hidden = restoreFailures < 2;
	} finally {
		reviewBusy = false;
	}
}

function draftValues(group) {
	return Array.from(group.querySelectorAll("input, select"), (field) =>
		field.type === "checkbox" ? String(field.checked) : field.value,
	);
}

function restoreFields(group, values) {
	const fields = () => group.querySelectorAll("input, select");
	if (group.dataset.draft.startsWith("mapping:")) {
		const header = fields()[0];
		if (
			!Array.from(header.options).some(
				(option) => option.value === values[0],
			)
		)
			return;
		header.value = values[0];
		header.dispatchEvent(new Event("change"));
	}
	fields().forEach((field, i) => {
		if (field.type === "checkbox") field.checked = values[i] === "true";
		else field.value = values[i] ?? "";
	});
}

function finishRender(data, state) {
	document.getElementById("refresh-preview").hidden = !failedSelection;
	drafts = {};
	dirty = false;
	for (const group of previewPanel.querySelectorAll("[data-draft]")) {
		const key = group.dataset.draft;
		group.dataset.original = JSON.stringify(draftValues(group));
		if (data.drafts[key]) {
			drafts[key] = data.drafts[key];
			restoreFields(group, drafts[key]);
			group.classList.add("pending");
		}
	}
	for (const detail of previewPanel.querySelectorAll(
		"details[data-section]",
	)) {
		const open = state?.sections?.[detail.dataset.section];
		if (typeof open === "boolean") detail.open = open;
	}
	selectionPanel.hidden = resumePanel.hidden = true;
	previewPanel.hidden = false;
	if (state) window.scrollTo(0, state.scroll);
	touchPreview();
	showDraftStatus();
}

function recordEdit(event) {
	const group = event.target.closest("[data-draft]");
	if (!group || !activePreview || reviewBusy) return;
	const key = group.dataset.draft;
	const values = draftValues(group);
	const encoded = JSON.stringify(values);
	if (
		encoded ===
		(drafts[key] ? JSON.stringify(drafts[key]) : group.dataset.original)
	)
		return;
	if (encoded === group.dataset.original) delete drafts[key];
	else drafts[key] = values;
	group.classList.toggle("pending", Boolean(drafts[key]));
	dirty = true;
	showDraftStatus();
	clearTimeout(debounce);
	debounce = setTimeout(flushDrafts, 300);
}

async function saveChanges() {
	while (dirty && activePreview) {
		dirty = false;
		try {
			const body = draftBody();
			if (draftUsage(body) > 1)
				throw new Error(
					"Draft full. Apply individual edits or undo them before leaving.",
				);
			const response = await fetch(
				"/preview/" + activePreview.preview_id + "/drafts",
				{
					method: "POST",
					headers: { "Content-Type": "application/json" },
					body,
				},
			);
			const data = await response.json();
			if (response.status === 413)
				throw new Error(
					"Draft full. Apply individual edits or undo them before leaving.",
				);
			if (!response.ok) previewError(response, data);
			activePreview.revision = data.revision;
			touchPreview();
			showDraftStatus();
		} catch (error) {
			dirty = Boolean(activePreview);
			draftStatus.textContent = "Changes not saved";
			document.getElementById("retry-save").hidden = false;
			reportError(error.message);
			return false;
		}
	}
	return true;
}

function flushDrafts() {
	clearTimeout(debounce);
	if (!saving) {
		if (dirty) reportError("");
		saving = saveChanges().finally(() => {
			saving = null;
		});
	}
	return saving;
}

async function resetDrafts() {
	if (
		reviewBusy ||
		!confirm(
			"Discard visible pending edits? Applied changes and edits on unchecked sheets will stay in this preview.",
		)
	)
		return;
	reviewBusy = previewPanel.inert = true;
	const previous = drafts;
	try {
		if (saving) await saving;
		if (!activePreview) return;
		drafts = {};
		dirty = true;
		if (await flushDrafts())
			renderPreview({ ...activePreview, drafts: {} });
		else drafts = previous;
	} finally {
		reviewBusy = previewPanel.inert = false;
	}
}

async function discardPreview() {
	if (reviewBusy || !confirm("Discard this preview and all its changes?"))
		return;
	reviewBusy = previewPanel.inert = true;
	try {
		if (saving) await saving;
		if (!activePreview) return;
		const response = await fetch("/preview/" + activePreview.preview_id, {
			method: "DELETE",
		});
		if (!response.ok) throw new Error();
		clearPreview();
		selectedFiles = [];
		renderFileList();
		reportError("");
		document.getElementById("file-input").focus({ preventScroll: true });
		window.scrollTo(0, 0);
	} catch {
		reportError("Could not discard the preview. Try again.");
	} finally {
		reviewBusy = previewPanel.inert = false;
	}
}

previewPanel.addEventListener("input", recordEdit);
previewPanel.addEventListener("change", recordEdit);
window.addEventListener("pagehide", rememberPreview);
window.addEventListener("beforeunload", (event) => {
	if (
		dirty ||
		saving ||
		(activePreview && (!storageAvailable || reviewBusy))
	) {
		event.preventDefault();
		event.returnValue = true;
	}
});
document.addEventListener("click", async (event) => {
	const link = event.target.closest("a[href]");
	if (
		!link ||
		event.ctrlKey ||
		event.metaKey ||
		event.shiftKey ||
		link.hash === "#top"
	)
		return;
	if (reviewBusy) {
		event.preventDefault();
		return;
	}
	if (!activePreview) return;
	if (!dirty && !saving) return;
	event.preventDefault();
	if (await flushDrafts()) location.assign(link.href);
});
