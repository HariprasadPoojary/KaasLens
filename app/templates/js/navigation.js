// Only the preview reference and view preferences belong in this tab.
const importSession = (() => {
    const key = "kaaslens.import";
    const marker = document.getElementById("import-progress");
    let timer;
    function read() {
        try {
            const state = JSON.parse(sessionStorage.getItem(key));
            return /^[a-f0-9]{32}$/.test(state?.id) ? state : null;
        } catch { return null; }
    }
    function refresh() {
        clearTimeout(timer);
        const remaining = (read()?.expires || 0) - Date.now();
        marker.hidden = remaining <= 0;
        if (remaining > 0) timer = setTimeout(refresh, remaining);
    }
    function write(state) {
        try {
            if (state) sessionStorage.setItem(key, JSON.stringify(state));
            else sessionStorage.removeItem(key);
            refresh();
            return true;
        } catch { return false; }
    }
    refresh();
    window.addEventListener("pageshow", refresh);
    return {read, write};
})();
