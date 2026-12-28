			let rules = [];
            let savedRules = null;
            let checkId = 0;
            const search = document.getElementById("rule-search");
            const list = document.getElementById("cat-list");
            const dirty = document.getElementById("dirty");
            const expanded = new Set();

            function setBusy(value) {
                for (const el of document.querySelectorAll(".toolbar, .add-cat-row, #cat-list"))
                    el.inert = value;
            }
            function updateDraft() {
                const changed = savedRules !== null && JSON.stringify(rules) !== savedRules;
                dirty.hidden = !changed;
                document.getElementById("save-rules").disabled = !changed;
                if (changed) {
                    document.getElementById("status").textContent = "";
                    checkId++;
                    document.getElementById("matches").textContent = document.getElementById("example").value ? "Check rules again to update matches" : "";
                    document.getElementById("matches").className = "sub";
                }
            }
            function filterRules() {
                const q = search.value.trim().toLowerCase();
                let count = 0;
                rules.forEach((rule, i) => {
                    const match = [rule.category, ...rule.patterns].some(v => v.toLowerCase().includes(q));
                    list.children[i].hidden = !match;
                    if (match) count++;
                });
                document.getElementById("rule-count").textContent = `${count} of ${rules.length} rules`;
                document.getElementById("no-rules").hidden = !rules.length || count > 0;
                updateExpand();
            }
            function updateExpand() {
                const button = document.getElementById("expand");
                const visible = list.querySelectorAll(".cat-card:not([hidden])");
                button.disabled = !visible.length;
                button.textContent = [...visible].some(card => !card.querySelector(".open"))
                    ? "Expand all" : "Collapse all";
            }
            function toggleMatches() {
                const open = !!list.querySelector(".cat-card:not([hidden]) .cat-body:not(.open)");
                rules.forEach((rule, i) => {
                    if (!list.children[i].hidden) setOpen(i, open);
                });
                updateExpand();
            }
            search.oninput = filterRules;
            list.addEventListener("input", updateDraft);
            list.addEventListener("change", updateDraft);
            window.addEventListener("beforeunload", event => {
                if (dirty.hidden) return;
                event.preventDefault();
                event.returnValue = true;
            });
            async function reloadRules() {
                if (!dirty.hidden && !confirm("Discard unsaved edits and reload saved rules?")) return;
                setBusy(true);
                try {
                    await loadRules();
                    document.getElementById("status").textContent = "";
                } catch (error) { showError(error); }
                finally { setBusy(false); }
            }
			let savedRetention;
			async function loadRetention() {
				const status = document.getElementById("retention-status");
				try {
					const response = await fetch("/api/settings");
					if (!response.ok) throw new Error();
					savedRetention = (await response.json()).retention_days;
					document.getElementById("retention-days").value = savedRetention;
					document.getElementById("save-retention").disabled = false;
				} catch { status.textContent = "Could not load retention settings."; }
			}
			async function saveRetention() {
				const input = document.getElementById("retention-days");
				if (!input.reportValidity() || !input.value) return;
				const days = input.valueAsNumber;
				if (days < savedRetention && !window.confirm("Shorten report retention and delete any reports and sessions that are now expired?")) return;
				const status = document.getElementById("retention-status");
				try {
					const response = await fetch("/api/settings", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({retention_days: days})});
					const result = await response.json();
					if (!response.ok) throw new Error(result.error);
					savedRetention = result.retention_days;
					status.textContent = "Retention saved.";
				} catch (error) { status.textContent = error.message || "Could not save retention settings."; }
			}
			loadRetention();

			async function loadRules() {
				const res = await fetch("/api/rules");
				if (!res.ok) throw new Error("Could not load rules. Try Reload.");
                rules = await res.json();
                expanded.clear();
                savedRules = JSON.stringify(rules);
                render();
                await checkRules();
                const rule = location.hash.match(/^#rule-(\d+)$/);
                if (rule && rules[rule[1]]) {
                    openCard(Number(rule[1]));
                    requestAnimationFrame(() => document.querySelector(`#body-${rule[1]} input`)?.focus());
                }
			}

			function ruleIcon(path) {
                return `<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"
                    stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
                    <path d="${path}"/></svg>`;
            }
            function render() {
				updateDraft();
				if (!rules.length) {
					list.innerHTML =
						'<div style="color:var(--muted);font-size:.82rem">No rules. Add a category below.</div>';
                    filterRules();
					return;
				}
				list.innerHTML = rules
					.map(
						(r, ri) => `
      <div class="cat-card">
        <div class="cat-header">
          <button class="cat-toggle" aria-expanded="false" aria-controls="body-${ri}" id="tog-${ri}" onclick="toggleCard(${ri})">Rule ${ri+1}</button>
          <div class="cat-name-wrap">
            <input aria-label="Category name" class="cat-name-input" value="${esc(r.category)}" onclick="event.stopPropagation()"
                   oninput="rules[${ri}].category=this.value" placeholder="Category name"/>
            <select aria-label="Rule direction" class="type-select" onchange="rules[${ri}].txn_type=this.value" onclick="event.stopPropagation()">
              <option value="both" ${r.txn_type === "both" ? "selected" : ""}>Both directions</option>
              <option value="credit" ${r.txn_type === "credit" ? "selected" : ""}>Credit only</option>
              <option value="debit" ${r.txn_type === "debit" ? "selected" : ""}>Debit only</option>
            </select>
            <button class="cat-pattern-count" onclick="toggleCard(${ri})">${r.patterns.length} pattern${r.patterns.length !== 1 ? "s" : ""}</button>
          </div>
          <button title="Raise priority" aria-label="Raise priority" onclick="moveRule(${ri},-1)" ${!ri?'disabled':''}>${ruleIcon("M12 20V4m-7 7 7-7 7 7")}</button>
          <button title="Lower priority" aria-label="Lower priority" onclick="moveRule(${ri},1)" ${ri===rules.length-1?'disabled':''}>${ruleIcon("M12 4v16m-7-7 7 7 7-7")}</button>
          <button aria-label="Delete rule ${ri+1}" class="cat-del" onclick="event.stopPropagation();delCat(${ri})" title="Delete">${ruleIcon("M6 6l12 12M6 18 18 6")}</button>
        </div>
        <div class="cat-body" id="body-${ri}">
          <div class="patterns" id="pats-${ri}">
            ${
				r.patterns.length
					? r.patterns
							.map(
								(p, pi) => `
                <div class="pattern-row">
                  <input aria-label="Pattern ${pi+1}" class="pattern-input" value="${esc(p)}"  placeholder="e.g. Zomato"
                         oninput="rules[${ri}].patterns[${pi}]=this.value"/>
                  <button aria-label="Remove pattern" class="del-pat" onclick="delPat(${ri},${pi})">${ruleIcon("M6 6l12 12M6 18 18 6")}</button>
                </div>`,
							)
							.join("")
					: '<div class="empty-pat">No patterns yet.</div>'
			}
          </div>
          <button class="add-pat" onclick="addPat(${ri})">Add pattern</button>
        </div>
      </div>`,
					)
					.join("");
                rules.forEach((rule, i) => { if (expanded.has(rule)) setOpen(i, true); });
                filterRules();
			}

			function moveRule(i, delta) {
                const target = i + delta;
                [rules[i],rules[target]] = [rules[target],rules[i]];
                render();
                document.getElementById("tog-"+target).focus();
                checkRules();
            }
            function draft() {
                return rules.map(r => ({ ...r, patterns:r.patterns.filter(p => p.trim()) }));
            }
            async function checkRules() {
                const id = ++checkId;
                const target = document.getElementById("matches");
                const description = document.getElementById("example").value;
                const direction = document.getElementById("example-direction").value;
                try {
                    const response = await fetch("/api/rules/check", {
                        method:"POST", headers:{"Content-Type":"application/json"},
                        body: JSON.stringify({rules:draft(),description,direction})
                    });
                    const result = await response.json();
                    if (id !== checkId) return;
                    if (!response.ok) throw new Error(result.error);
                    const matches = description ? (result.matches.length ?
                        "First match wins. " + result.matches.join(" then ") : "No matching rule.") : "";
                    target.replaceChildren();
                    if (matches) { const p = document.createElement("p"); p.textContent = matches; target.append(p); }
                    if (result.conflicts.length) {
                        const details = document.createElement("details");
                        const heading = document.createElement("summary");
                        heading.textContent = `Rule conflicts (${result.conflicts.length})`;
                        const list = document.createElement("ul");
                        for (const conflict of result.conflicts) { const item = document.createElement("li"); item.textContent = conflict; list.append(item); }
                        details.append(heading, list);
                        target.append(details);
                    } else if (!matches) target.textContent = "No obvious conflicts";
                    target.className = result.conflicts.length ? "notice" : "notice ok";
                } catch (error) {
                    if (id !== checkId) return;
                    target.className = "notice";
                    target.textContent = error.message;
                }
            }
            function setOpen(i, open) {
                if (open) expanded.add(rules[i]);
                else expanded.delete(rules[i]);
                document.getElementById("body-"+i).classList.toggle("open", open);
                document.getElementById("tog-"+i).setAttribute("aria-expanded", open);
            }
            function toggleCard(i) {
                setOpen(i, !expanded.has(rules[i]));
                updateExpand();
            }
            function openCard(i) {
                setOpen(i, true);
                updateExpand();
            }
			function addPat(ri) {
				rules[ri].patterns.push("");
				render();
				openCard(ri);
				const inputs = document
					.getElementById(`pats-${ri}`)
					?.querySelectorAll(".pattern-input");
				if (inputs?.length) inputs[inputs.length - 1].focus();
			}
			function delPat(ri, pi) {
				rules[ri].patterns.splice(pi, 1);
				render();
				openCard(ri);
			}
			function delCat(ri) {
				if (!confirm(`Delete "${rules[ri].category}"?`)) return;
				expanded.delete(rules[ri]);
				rules.splice(ri, 1);
				render();
			}
			function addCategory() {
				const input = document.getElementById("new-cat-name");
				const name = input.value.trim();
				if (!name) {
					input.focus();
					return;
				}
				search.value = "";
				rules.push({ category: name, patterns: [], txn_type: "both" });
				input.value = "";
				render();
				openCard(rules.length - 1);
                document.querySelector("#body-" + (rules.length - 1) + " .add-pat").focus();
			}
			async function saveRules() {
				setBusy(true);
				const cleaned = draft();
				const s = document.getElementById("status");
				try {
					const res = await fetch("/api/rules", {
						method: "POST",
						headers: { "Content-Type": "application/json" },
						body: JSON.stringify(cleaned),
					});
					if (!res.ok) {
						const e = await res.json();
						throw new Error(e.error);
					}
					const data = await res.json();
					s.className = "ok";
					s.textContent = `Saved ${data.count} rules`;
					const open = rules.map(rule => expanded.has(rule));
                    expanded.clear();
                    rules = cleaned;
                    savedRules = JSON.stringify(rules);
                    rules.forEach((rule, i) => { if (open[i]) expanded.add(rule); });
					render();
					await checkRules();
				} catch (err) {
					s.className = "err";
					s.textContent = err.message;
				} finally { setBusy(false); }
			}
			async function resetRules(button) {
				if (
					!confirm(
						"Reset to defaults? This discards all custom rules.",
					)
				)
					return;
				const s = document.getElementById("status");
				setBusy(true);
				button.disabled = true;
				s.className = "";
				s.textContent = "Resetting rules…";
				let reset = false;
				try {
					const response = await fetch("/api/rules/reset", { method: "POST" });
					if (!response.ok) throw new Error();
					reset = true;
					await loadRules();
					s.className = "ok";
					s.textContent = "Reset to defaults";
				} catch {
					s.className = "err";
					s.textContent = reset
						? "Rules reset, but defaults could not be loaded. Reload before editing."
						: "Could not confirm the reset. Your draft is still here.";
				} finally {
					button.disabled = false;
                    setBusy(false);
				}
			}
			function esc(s) {
				return String(s)
					.replace(/&/g, "&amp;")
					.replace(/</g, "&lt;")
					.replace(/>/g, "&gt;")
					.replace(/"/g, "&quot;");
			}
            function showError(e) { document.getElementById("status").textContent = e.message; }
            reloadRules();
		