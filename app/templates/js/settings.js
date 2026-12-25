			let rules = [];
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
                render();
                await checkRules();
                const rule = location.hash.match(/^#rule-(\d+)$/);
                if (rule && rules[rule[1]]) {
                    openCard(Number(rule[1]));
                    document.querySelector(`#body-${rule[1]} input`)?.focus();
                }
			}

			function render() {
				const list = document.getElementById("cat-list");
				if (!rules.length) {
					list.innerHTML =
						'<div style="color:var(--muted);font-size:.82rem">No rules. Add a category below.</div>';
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
              <option value="both" ${r.txn_type === "both" ? "selected" : ""}>both</option>
              <option value="credit" ${r.txn_type === "credit" ? "selected" : ""}>credit only</option>
              <option value="debit" ${r.txn_type === "debit" ? "selected" : ""}>debit only</option>
            </select>
            <button class="cat-pattern-count" onclick="toggleCard(${ri})">${r.patterns.length} pattern${r.patterns.length !== 1 ? "s" : ""}</button>
          </div>
          <button aria-label="Raise priority" onclick="moveRule(${ri},-1)" ${!ri?'disabled':''}>↑</button>
          <button aria-label="Lower priority" onclick="moveRule(${ri},1)" ${ri===rules.length-1?'disabled':''}>↓</button>
          <button class="cat-del" onclick="event.stopPropagation();delCat(${ri})" title="Delete">✕</button>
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
                  <button aria-label="Remove pattern" class="del-pat" onclick="delPat(${ri},${pi})">✕</button>
                </div>`,
							)
							.join("")
					: '<div class="empty-pat">No patterns yet.</div>'
			}
          </div>
          <button class="add-pat" onclick="addPat(${ri})">+ Add pattern</button>
        </div>
      </div>`,
					)
					.join("");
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
                const target = document.getElementById("matches");
                const description = document.getElementById("example").value;
                const direction = document.getElementById("example-direction").value;
                try {
                    const response = await fetch("/api/rules/check", {
                        method:"POST", headers:{"Content-Type":"application/json"},
                        body: JSON.stringify({rules:draft(),description,direction})
                    });
                    const result = await response.json();
                    if (!response.ok) throw new Error(result.error);
                    const matches = description ? (result.matches.length ?
                        "First match wins. " + result.matches.join(" then ") : "No matching rule.") : "";
                    target.replaceChildren();
                    if (matches) { const p = document.createElement("p"); p.textContent = matches; target.append(p); }
                    if (result.conflicts.length) {
                        const heading = document.createElement("p");
                        heading.textContent = `Rule conflicts (${result.conflicts.length})`;
                        const list = document.createElement("ul");
                        for (const conflict of result.conflicts) { const item = document.createElement("li"); item.textContent = conflict; list.append(item); }
                        target.append(heading, list);
                    } else if (!matches) target.textContent = "No obvious conflicts. Try an example to check overlapping patterns.";
                    target.className = result.conflicts.length ? "notice" : "notice ok";
                } catch (error) {
                    target.className = "notice";
                    target.textContent = error.message;
                }
            }
            function toggleCard(ri) {
				document.getElementById(`body-${ri}`).classList.toggle("open");
				document.getElementById(`tog-${ri}`).setAttribute("aria-expanded",document.getElementById(`body-${ri}`).classList.contains("open"));
			}
			function openCard(ri) {
				document.getElementById(`body-${ri}`)?.classList.add("open");
				document.getElementById(`tog-${ri}`)?.setAttribute("aria-expanded","true");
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
				rules.push({ category: name, patterns: [], txn_type: "both" });
				input.value = "";
				render();
				setTimeout(() => openCard(rules.length - 1), 50);
			}
			async function saveRules() {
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
					rules = cleaned;
					render();
					await checkRules();
				} catch (err) {
					s.className = "err";
					s.textContent = "⚠ " + err.message;
				}
			}
			async function resetRules(button) {
				if (
					!confirm(
						"Reset to defaults? This discards all custom rules.",
					)
				)
					return;
				const s = document.getElementById("status");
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
            loadRules().catch(showError);
		