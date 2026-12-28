			let selectedFiles = [];
			let activePreview = null;
			let reviewBusy = false;

			const zone = document.getElementById("dropzone");
			zone.addEventListener("dragover", (e) => {
				e.preventDefault();
				zone.classList.add("drag-over");
			});
			zone.addEventListener("dragleave", () =>
				zone.classList.remove("drag-over"),
			);
			zone.addEventListener("drop", (e) => {
				e.preventDefault();
				zone.classList.remove("drag-over");
				addFiles([...e.dataTransfer.files]);
			});
			document
				.getElementById("file-input")
				.addEventListener("change", (e) =>
					{ addFiles([...e.target.files]); e.target.value = ''; },
				);
			function addFiles(f) {
				const supported = (file) => /\.(csv|xlsx|xls|pdf)$/i.test(file.name);
				const invalid = f.filter((file) => !supported(file));
				reportError(invalid.length ? "Unsupported file type · " + invalid.map(file => file.name).join(", ") : "");
				selectedFiles.push(...f.filter(supported));
				renderFileList();
			}
			function removeFile(i) {
				selectedFiles.splice(i, 1);
				renderFileList();
			}
			function renderFileList() {
				const fileList = document.getElementById("file-list");
				fileList.replaceChildren();
				selectedFiles.forEach((file, index) => {
					const item = document.createElement("div");
					item.className = "file-item";
					const name = document.createElement("span");
					name.className = "file-name";
					name.textContent = file.name;
					const size = document.createElement("span");
					size.className = "file-size";
					size.textContent = `${(file.size / 1024).toFixed(1)} KB`;
					const remove = document.createElement("button");
					remove.className = "file-remove";
					remove.textContent = "Remove";
					remove.addEventListener("click", () => removeFile(index));
					remove.setAttribute("aria-label", "Remove " + file.name);
                    item.append(name, size, remove);
					fileList.append(item);
				});
				const count = selectedFiles.length;
                zone.parentElement.classList.toggle("has-files", count > 0);
                document.getElementById("drop-title").textContent = count
                    ? count + (count === 1 ? " file selected" : " files selected")
                    : "Drop bank statements here";
                const choose = document.getElementById("choose-files");
                choose.classList.toggle("primary", !count);
                choose.textContent = count ? "Add files" : "Choose files";
                document.getElementById("file-input").setAttribute("aria-label", choose.textContent);
                document.getElementById("pdf-note").hidden = !selectedFiles.some(file => /\.pdf$/i.test(file.name));
                document.getElementById("analyze-btn").disabled = !count;
			}
			const dateFormat = new Intl.DateTimeFormat("en-IN", {
                day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
            });
            function readableDate(value) {
                if (!value) return "";
                const date = new Date(value);
                return Number.isNaN(date.getTime()) ? value : dateFormat.format(date);
            }
            function dateSummary(from, to) {
                from = readableDate(from);
                to = readableDate(to);
                if (from && to) return from + " – " + to;
                if (from) return "From " + from;
                if (to) return "Until " + to;
                return "All dates";
            }
            const dateFrom = document.getElementById("date-from");
            const dateTo = document.getElementById("date-to");
            function updateDateLabel() {
                document.getElementById("date-label").textContent = dateSummary(dateFrom.value, dateTo.value);
            }
            dateFrom.oninput = dateTo.oninput = updateDateLabel;
            updateDateLabel();
            function appendDateFilters(form) {
				const from = document.getElementById("date-from").value;
				const to = document.getElementById("date-to").value;
				if (from) form.append("date_from", from);
				if (to) form.append("date_to", to);
			}
            function node(tag, text, className) {
                const element = document.createElement(tag);
                if (text !== undefined) element.textContent = text;
                if (className) element.className = className;
                return element;
            }
            const money = (value) => value == null ? "—" : value.toLocaleString("en-US", {style: "currency", currency: "INR"});
            function control(label, handler) {
                const button = node("button", label, "review-control");
                button.type = "button";
                button.addEventListener("click", handler);
                return button;
            }
            function inputField(parent, label, type, value) {
                const field = node("label", label, "review-field");
                const input = node("input");
                input.type = type;
                input.value = value ?? "";
                field.append(input);
                parent.append(field);
                return input;
            }
            function reportError(message) {
                const box = document.getElementById("error-box");
                box.textContent = message;
                box.style.display = message ? "block" : "none";
                if (message) box.scrollIntoView({block:'nearest'});
            }
            function renderMapping(parent, file, table, detected) {
                const group = node("details", undefined, "review-item");
                group.dataset.section = group.dataset.draft = "mapping:" + file.index + ":" + table.table;
                group.open = table.mapping_required;
                group.append(node("summary", table.mapping_required ? "Confirm column mapping" : "Column mapping"));
                if (detected) group.append(detected);
                const headerLabel = node("label", "Header row ", "review-field");
                const header = node("select");
                const options = [...table.header_options];
                if (!options.some(option => option.row === table.header_row)) options.push({row: table.header_row, values: table.headers});
                for (const option of options) {
                    const item = node("option", `${option.location || `Row ${option.row}`}: ${option.values.join(" | ")}`);
                    item.value = option.row;
                    header.append(item);
                }
                header.value = table.header_row;
                headerLabel.append(header);
                group.append(headerLabel);
                const fields = node("div", undefined, "review-grid");
                const selects = {};
                const labels = {date: "Date", description: "Description", amount: "Signed amount", debit: "Debit", credit: "Credit", direction: "Direction", balance: "Balance", reference: "Reference", account: "Account number", bank: "Bank"};
                const rebuild = () => {
                    fields.replaceChildren();
                    const values = options.find(option => option.row === Number(header.value)).values;
                    for (const [key, label] of Object.entries(labels)) {
                        const field = node("label", label, "review-field");
                        const select = node("select");
                        const none = node("option", "None"); none.value = ""; select.append(none);
                        values.forEach((value, index) => {
                            const option = node("option", `${index + 1}. ${value || "(blank)"}`);
                            option.value = index;
                            select.append(option);
                        });
                        select.value = Number(header.value) === table.header_row ? (table.mapping[key] ?? "") : "";
                        selects[key] = select;
                        field.append(select); fields.append(field);
                    }
                };
                header.addEventListener("change", rebuild); rebuild();
                group.append(fields, control("Apply mapping", () => {
                    const mapping = Object.fromEntries(Object.entries(selects).filter(([, select]) => select.value !== "").map(([key, select]) => [key, Number(select.value)]));
                    updateReview({action: "mapping", file: file.index, table: table.table, header_row: Number(header.value), mapping});
                }));
                parent.append(group);
            }
            function renderFlagged(parent, file, table, row) {
                const item = node("div", undefined, "review-item");
                item.dataset.draft = ["row", file.index, table.table, row.row].join(":");
                const position = `File ${file.index + 1} · ${file.name}${table.name ? ` / ${table.name}` : ""} · ${row.location || `row ${row.row}${row.end_row !== row.row ? `–${row.end_row}` : ""}`}`;
                item.append(node("strong", position), node("p", row.skipped ? "Skipped" : row.corrected ? "Corrected" : row.issues.join(", "), "preview-warning"));
                if (row.raw.length) item.append(node("p", row.raw.join(" | "), "preview-file"));
                const fields = node("div", undefined, "review-grid");
                const date = inputField(fields, "Date", "date", row.date);
                const description = inputField(fields, "Description", "text", row.description);
                const amount = inputField(fields, "Signed amount (negative = debit)", "text", row.amount);
                const balance = "balance" in table.mapping ? inputField(fields, "Running balance (optional)", "text", row.balance) : null;
                const base = {file: file.index, table: table.table, row: row.row};
                item.append(fields, control("Save correction", () => updateReview({...base, action: "correct", date: date.value, description: description.value, amount: amount.value, ...(balance ? {balance: balance.value} : {})})));
                if (!row.skipped) item.append(control("Skip row", () => updateReview({...base, action: "skip"})));
                if (row.corrected || row.skipped) item.append(control("Restore original", () => updateReview({...base, action: "restore"})));
                parent.append(item);
            }
            function renderPreview(data, state = activePreview && viewState()) {
                activePreview = data;
                document.getElementById("confirm-btn").disabled = !data.can_confirm;
                const content = document.getElementById("preview-content");
                content.replaceChildren();
                const heading = node("div", undefined, "line");
                heading.append(node("h1", "Review transactions"),
                    node("span", data.mode === "private" ? "Private · Temporary" : "Standard · Save on confirmation", "sub"));
                content.append(heading);
                const stats = node("div", undefined, "summary-stats");
                const addStat = (label, value) => { const item = node("div", undefined, "summary-stat"); item.append(node("span", label), node("strong", value)); stats.append(item); };
                addStat(data.review_required ? "Valid transactions" : "Transactions", String(data.transaction_count));
                if (data.date_range.length) addStat("Statement period", `${readableDate(data.date_range[0])} – ${readableDate(data.date_range[1])}`);
                if (!data.review_required && data.can_confirm) { addStat("Credits", money(data.credit_total)); addStat("Debits", money(data.debit_total)); }
                content.append(stats);
                if (data.review_required) content.append(node("p", "Review needed before you can open the report", "notice"));
                else if (!data.can_confirm) content.append(node("p", "No transactions are included. Change the date filter, sheet selection or files.", "preview-summary"));
                const counts = data.counts;
                const breakdown = node("details", undefined, "summary-counts");
                breakdown.dataset.section = "counts";
                breakdown.append(node("summary", `${counts.final} included from ${counts.candidates} rows · Details`), node("p", `Imported: ${counts.imported} · Corrected: ${counts.corrected} · Skipped: ${counts.skipped} · Unresolved: ${counts.unresolved}`), node("p", `Valid: ${counts.imported + counts.corrected} · Duplicate rows excluded: ${counts.duplicates} · Outside date filter: ${counts.filtered} · Included: ${counts.final}`));
                content.append(breakdown);
                const dates = node("div", undefined, "review-grid");
                const from = inputField(dates, "From date", "date", data.date_from);
                const to = inputField(dates, "To date", "date", data.date_to);
                dates.append(control("Apply date filter", () => updateReview({action: "dates", date_from: from.value, date_to: to.value})));
                const dateOptions = node("details", undefined, "preview-dates");
                dateOptions.dataset.section = dateOptions.dataset.draft = "dates";
                dateOptions.append(node("summary", "Date range · " + dateSummary(data.date_from, data.date_to)), dates);
                dateOptions.open = !data.can_confirm && !data.review_required;
                content.append(dateOptions);
                for (const file of data.files) {
                    const card = node("div", undefined, "review-item");
                    const header = node("div", undefined, "line");
                    const remove = control("Remove file", () => updateReview({action: "remove", file: file.index}));
                    remove.classList.add("remove-file");
                    header.append(node("h3", `File ${file.index + 1} · ${file.name}`),
                        node("span", `${file.transaction_count} of ${file.candidate_count} rows`, "sub"), remove);
                    card.append(header);
                    if (file.error) {
                        card.append(node("p", file.error, "preview-warning"));
                        if (file.password_required) {
                            const passwordBox = node("div", undefined, "review-grid");
                            const password = inputField(passwordBox, "PDF password", "password", "");
                            password.autocomplete = "off";
                            const unlock = () => {
                                const value = password.value;
                                password.value = "";
                                updateReview({action: "unlock", file: file.index, password: value});
                            };
                            password.addEventListener("keydown", event => {
                                if (event.key === "Enter") { event.preventDefault(); unlock(); }
                            });
                            passwordBox.append(control("Unlock PDF", unlock));
                            card.append(passwordBox);
                        }
                        const replacement = node("input"); replacement.type = "file"; replacement.accept = ".csv,.xls,.xlsx,.pdf";
                        card.append(replacement, control("Replace file", () => {
                            if (replacement.files.length) replaceFile(file.index, replacement.files[0]);
                        }));
                    }
                    for (const table of file.tables) {
                        const block = node("div", undefined, "review-item");
                        if (table.name !== null) {
                            const label = node("label", undefined, "preview-file");
                            const checkbox = node("input"); checkbox.type = "checkbox"; checkbox.checked = table.selected;
                            checkbox.disabled = table.header_row === null;
                            checkbox.addEventListener("change", () => {
                                const selected = checkbox.checked;
                                checkbox.checked = table.selected;
                                updateReview({action: "select", file: file.index, table: table.table, selected});
                            });
                            label.append(checkbox, document.createTextNode(` ${table.name} · ${table.status} · ${table.transaction_count} rows`));
                            block.append(label);
                        }
                        if (table.selected && table.header_row !== null) {
                            if (data.accounts.length) {
                                const label = node("label", "Account", "review-field");
                                const select = node("select");
                                const none = node("option", "Unassigned"); none.value = ""; select.append(none);
                                for (const account of data.accounts) {
                                    const option = node("option", `${account.nickname} · ${account.bank} · ${account.masked_number}`);
                                    option.value = account.id; select.append(option);
                                }
                                select.value = table.account_id;
                                select.addEventListener("change", () => {
                                    const account_id = select.value;
                                    select.value = table.account_id;
                                    updateReview({action: "account", file: file.index, table: table.table, account_id});
                                });
                                label.append(select); block.append(label);
                            }
                            const fields = Object.entries(table.detected_columns).filter(([, value]) => value);
                            const factList = entries => { const list = node("dl", undefined, "review-facts"); for (const [label, value] of entries) { const fact = node("div", undefined, "review-fact"); fact.append(node("dt", label), node("dd", String(value))); list.append(fact); } return list; };
                            const detected = fields.length ? factList(fields.map(([key, value]) =>
                                [key.charAt(0).toUpperCase() + key.slice(1), value])) : null;
                            renderMapping(block, file, table, detected);
                            const check = table.reconciliation;
                            if (check?.status && check.status !== "unavailable") {
                                const balance = node("details", undefined, "review-item");
                                balance.dataset.section = "balance:" + file.index + ":" + table.table;
                                balance.open = check.status !== "reconciled";
                                balance.append(node("summary", `Full statement balance · ${check.status}`),
                                    node("p", `${check.matching_transitions} of ${check.checked_transitions} balance changes matched`),
                                    factList([["Opening", money(check.opening_balance)], ["Movement", money(check.movement)],
                                        ["Closing", money(check.closing_balance)], ["Difference", money(check.difference)]]));
                                block.append(balance);
                            }
                            if (table.footer?.start_row) block.append(node("p", `Non-transaction footer excluded · ${table.footer.location || `${table.name === null ? "lines" : "rows"} ${table.footer.start_row}–${table.footer.end_row}`} (notes and summaries)`, "preview-file"));
                            for (const row of table.flagged) renderFlagged(block, file, table, row);
                        }
                        card.append(block);
                    }
                    content.append(card);
                }
                for (const group of data.transfers) {
                    const block = node("div", undefined, "review-item");
                    block.dataset.draft = "transfer:" + group.id;
                    block.append(node("h3", group.certain ? "Matched internal transfer" : "Possible internal transfer"),
                        node("p", group.decision === null ? "Select transfers between your accounts. Leave other payments unchecked." : "Saved. Uncheck a payment to undo its transfer status."));
                    const choices = [];
                    for (const row of group.rows) {
                        const label = node("label", undefined, "preview-file"); label.style.display = "block";
                        const checkbox = node("input"); checkbox.type = "checkbox";
                        checkbox.checked = group.decision?.includes(row.id) || false;
                        choices.push([row.id, checkbox]);
                        label.append(checkbox, document.createTextNode(` ${row.date} · ${row.account} · ${row.description} · ${money(row.amount)}${row.reference ? " · Ref " + row.reference : ""}`));
                        block.append(label);
                    }
                    block.append(control("Save transfer decision", () => updateReview({action: "transfer", group: group.id, marked: choices.filter(([, box]) => box.checked).map(([id]) => id)})));
                    content.append(block);
                }
                for (const group of data.overlaps) {
                    const block = node("div", undefined, "review-item");
                    block.dataset.draft = "overlap:" + group.id;
                    block.append(node("h3", group.decision === null ? "Possible overlapping transactions" : "Overlap decision saved"), node("p", "Select copies to exclude. Leave unchecked to keep all payments.", "preview-file"));
                    const choices = [];
                    for (const row of group.rows) {
                        const label = node("label", undefined, "preview-file"); label.style.display = "block";
                        const option = node("input"); option.type = "checkbox"; option.checked = group.decision?.includes(row.id) ?? false;
                        label.append(option, document.createTextNode(` File ${row.file_index + 1} · ${row.source_file}${row.sheet ? ` / ${row.sheet}` : ""} · ${row.location || `row ${row.row}`} · ${row.date} · ${row.description} · ${money(row.amount)}${row.reference ? ` · ref ${row.reference}` : ""}`));
                        choices.push([row.id, option]); block.append(label);
                    }
                    block.append(control("Save overlap decision", () => updateReview({action: "overlap", group: group.id, remove: choices.filter(([, option]) => option.checked).map(([id]) => id)})));
                    content.append(block);
                }
                if (data.duplicate_rows.length) {
                    const block = node("details", undefined, "review-item");
                    block.dataset.section = "excluded";
                    block.append(node("summary", `Excluded copies (${data.duplicate_rows.length})`));
                    for (const row of data.duplicate_rows) block.append(node("p", `File ${row.file_index + 1} · ${row.source_file}${row.sheet ? ` / ${row.sheet}` : ""} · ${row.location || `row ${row.row}`} · ${row.description} · ${money(row.amount)}`, "preview-file"));
                    content.append(block);
                }
                if (data.warnings.length) {
                    const block = node("details", undefined, "review-item");
                    block.dataset.section = "warnings";
                    block.append(node("summary", `Import warnings (${data.warnings.length})`));
                    for (const warning of data.warnings) block.append(node("p", warning, "preview-warning"));
                    content.append(block);
                }
                content.append(node("h3", "Transaction sample"));
                const wrap = node("div", undefined, "preview-table-wrap");
                const table = node("table", undefined, "preview-table");
                const head = table.createTHead().insertRow();
                for (const label of ["Date", "Description", "Amount", "Type", "Source"]) head.append(node("th", label));
                const body = table.createTBody();
                for (const row of data.sample) {
                    const tr = body.insertRow();
                    for (const value of [readableDate(row.date), row.description, money(row.amount), row.type, `File ${row.file_index + 1} · ${row.source_file}${row.sheet ? ` / ${row.sheet}` : ""} · ${row.location || `row ${row.row}`}`]) tr.insertCell().textContent = value;
                }
                wrap.append(table); content.append(wrap);
                finishRender(data, state);
            }
            function appliedDraftKey(edit) {
                if (!edit) return null;
                switch (edit.action) {
                    case "dates": return "dates";
                    case "mapping": return 'mapping:' + edit.file + ':' + edit.table;
                    case "overlap":
                    case "transfer": return edit.action + ':' + edit.group;
                    case "correct":
                    case "skip":
                    case "restore": return ['row', edit.file, edit.table, edit.row].join(':');
                    default: return null;
                }
            }
            async function reviewRequest(url, options, action) {
                if (reviewBusy) return;
                reviewBusy = true;
                const panel = document.getElementById("preview-panel");
                panel.inert = true;
                reportError("");
                const selection = action?.action === "select" || action?.action === "account";
                let applied = false;
                try {
                    let remaining = null;
                    if (options.method === "POST") {
                        clearTimeout(debounce);
                        if (saving && !await saving) return;
                        const key = appliedDraftKey(action);
                        if (key && dirty && draftUsage(draftBody()) > 1) {
                            // Commit only this group. Keep the rest local until they fit again.
                            remaining = {...drafts};
                            delete remaining[key];
                        } else if (!await flushDrafts()) return;
                        if (action) options.body = JSON.stringify({...action, revision: activePreview.revision});
                        else options.body.set("revision", activePreview.revision);
                    }
                    const response = await fetch(url, options);
                    const data = await response.json();
                    if (!response.ok) previewError(response, data);
                    failedSelection = null;
                    if (remaining) data.drafts = remaining;
                    renderPreview(data);
                    applied = true;
                    if (remaining) {
                        dirty = true;
                        await flushDrafts();
                    }
                } catch (error) { reportError(error.message); }
                finally {
                    if (selection && !applied && activePreview) {
                        failedSelection = action;
                        document.getElementById("refresh-preview").hidden = false;
                        showDraftStatus();
                    }
                    reviewBusy = panel.inert = false;
                }
            }
            function updateReview(action) {
                return reviewRequest(`/preview/${activePreview.preview_id}`, {method: "POST", headers: {"Content-Type": "application/json"}}, action);
            }
            function replaceFile(index, file) {
                const form = new FormData(); form.append("file", file);
                return reviewRequest(`/preview/${activePreview.preview_id}/files/${index}`, {method: "POST", body: form});
            }
            function reloadPreview() {
                if (saving) return;
                if (dirty && !confirm("Reload the latest preview and discard unsaved changes?")) return;
                clearTimeout(debounce);
                return reviewRequest(`/preview/${activePreview.preview_id}`, {method: "GET"});
            }
            async function previewFiles() {
                if (!selectedFiles.length || reviewBusy) return;
                if (dateFrom.value && dateTo.value && dateFrom.value > dateTo.value) {
                    dateTo.closest("details").open = true;
                    dateTo.focus();
                    reportError("End date must be on or after the start date");
                    return;
                }
                reviewBusy = true;
                const btn = document.getElementById("analyze-btn");
                const progress = document.getElementById("progress");
                btn.disabled = true; zone.parentElement.inert = true;
                progress.style.display = "block"; reportError("");
                try {
                    const form = new FormData(); selectedFiles.forEach(file => form.append("files", file)); appendDateFilters(form);
                    form.append("mode", document.querySelector('input[name="mode"]:checked').value);
                    const response = await fetch("/preview", {method: "POST", body: form});
                    const data = await response.json();
                    if (!data.preview_id) throw new Error(data.error || "Could not preview statements.");
                    renderPreview(data);
                    selectedFiles = [];
                    renderFileList();
                    document.getElementById("preview-panel").focus({preventScroll:true});
                    window.scrollTo(0,0);
                } catch (error) { reportError(error.message); }
                finally { zone.parentElement.inert = false; btn.disabled = !selectedFiles.length; progress.style.display = "none"; reviewBusy = false; }
            }
            async function submitFiles() {
                if (!activePreview?.can_confirm || reviewBusy || failedSelection || Object.keys(drafts).length) return;
                reviewBusy = true;
                const panel = document.getElementById("preview-panel"); panel.inert = true;
                const progress = document.getElementById("progress"); progress.style.display = "block";
                reportError("");
                try {
                    if (!await flushDrafts()) return;
                    const form = new FormData(); form.append("preview_id", activePreview.preview_id); form.append("revision", activePreview.revision);
                    const response = await fetch("/analyze", {method: "POST", body: form});
                    const data = await response.json();
                    if (!response.ok) previewError(response, data);
                    clearPreview();
                    window.location.href = data.report_url;
                } catch (error) { reportError(error.message); }
                finally { reviewBusy = false; panel.inert = false; progress.style.display = "none"; }
            }
			window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });
            resumePreview();
