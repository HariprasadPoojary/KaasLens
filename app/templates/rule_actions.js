async function request(url, body, method = "POST") {
    const response = await fetch(url, body ? {method, headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)} : {});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Reopen this report in the local app.");
    return data;
}

function showRules(rules, feedback) {
    rules.forEach((rule, index) => {
        const line = document.createElement("div");
        line.textContent = `Future ${rule.txn_type} payments matching “${rule.patterns[0]}” will use ${rule.category}. `;
        for (const label of ["Undo rule","Edit rule","Delete rule"]) {
            const button = document.createElement("button");
            button.textContent = label;
            button.onclick = async () => {
                if (label === "Edit rule") {
                    window.open("/settings#rule-" + index, "_blank", "noopener");
                    return;
                }
                if (label === "Delete rule" && !confirm("Delete this merchant rule? Your current correction will stay.")) return;
                try {
                    await request("/api/rules/merchant", rule, "DELETE");
                    line.textContent = "Rule removed. This report keeps your correction.";
                } catch (error) { alert(error.message); }
            };
            line.append(button);
        }
        feedback.append(line);
    });
}
