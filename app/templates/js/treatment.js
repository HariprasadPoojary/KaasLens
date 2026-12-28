document.getElementById("search").oninput = (event) => {
	const query = event.target.value.toLowerCase().trim().replace(/[,₹]/g, "");
	for (const row of document.querySelectorAll("tbody tr")) {
		row.hidden = ![...row.cells]
			.slice(0, 5)
			.some((cell) =>
				cell.textContent
					.toLowerCase()
					.replace(/[,₹]/g, "")
					.replace("−", "-")
					.includes(query),
			);
	}
	document.getElementById("no-results").hidden = !!document.querySelector(
		"tbody tr:not([hidden])",
	);
};
const save = document.getElementById("save");
const treatments = document.getElementById("treatments");
const status = document.getElementById("status");
const pending = new Map();
let saving = false;

treatments.onchange = (event) => {
	if (saving) return;
	const row = event.target.closest("tr");
	const select = row.querySelector("select[data-index]");
	const category = row.querySelector(".refund-category");
	const refund = select.value === "refund";
	if (category) category.disabled = !refund;
	const changed =
		select.value !== select.dataset.original ||
		(refund && category && category.value !== category.dataset.original);
	select.classList.toggle("changed", Boolean(changed));
	if (changed) {
		pending.set(select.dataset.index, {
			treatment: select.value,
			refund_category: refund ? category?.value || "" : "",
		});
	} else pending.delete(select.dataset.index);
	const count = pending.size;
	save.disabled = !count;
	status.textContent = count
		? count + (count === 1 ? " pending change" : " pending changes")
		: "";
};
window.addEventListener("beforeunload", (event) => {
	if (!pending.size) return;
	event.preventDefault();
	event.returnValue = true;
});
save.onclick = async () => {
	if (saving || !pending.size) return;
	saving = treatments.inert = save.disabled = true;
	status.textContent = "Saving changes…";
	const overrides = Object.fromEntries(pending);
	try {
		const response = await fetch(location.pathname, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({ overrides }),
		});
		const data = await response.json();
		if (!response.ok)
			throw new Error(data.error || "Could not save changes.");
		pending.clear();
		location.href = data.report_url;
	} catch (error) {
		saving = treatments.inert = save.disabled = false;
		status.textContent =
			error.message || "Could not save changes. Try again.";
	}
};
