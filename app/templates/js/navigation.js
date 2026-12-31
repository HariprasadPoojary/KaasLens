// A cached review must revalidate against the live session before displaying rows.
if (/^\/(review|treatment)\//.test(location.pathname)) {
  window.addEventListener("pagehide", () => (document.documentElement.hidden = true));
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) location.reload();
  });
}
// Only the preview reference and view preferences belong in this tab.
const importSession = (() => {
  const key = "kaaslens.import";
  const marker = document.getElementById("import-progress");
  const warning = document.getElementById("preview-expiry");
  const warnBefore = 2 * 60 * 1000;
  let timer;
  let localState;
  function read() {
    if (localState !== undefined) return localState;
    try {
      const state = JSON.parse(sessionStorage.getItem(key));
      return /^[a-f0-9]{32}$/.test(state?.id) ? state : null;
    } catch {
      return null;
    }
  }
  // Only server-confirmed activity moves the deadline. Never poll to keep it alive.
  function refresh() {
    clearTimeout(timer);
    const remaining = (read()?.expires || 0) - Date.now();
    marker.hidden = remaining <= 0;
    warning.hidden = !(remaining > 0 && remaining <= warnBefore);
    if (remaining > 0) {
      timer = setTimeout(refresh, remaining > warnBefore ? remaining - warnBefore : remaining);
    }
  }
  function write(state) {
    try {
      if (state) sessionStorage.setItem(key, JSON.stringify(state));
      else sessionStorage.removeItem(key);
      localState = undefined;
    } catch {
      // A blocked storage API should not prevent a warning on the open page.
      localState = state;
    }
    refresh();
    return localState === undefined;
  }
  refresh();
  window.addEventListener("pageshow", refresh);
  document.addEventListener("visibilitychange", refresh);
  return { read, write };
})();
