// Small UI glue on top of htmx.
document.addEventListener("click", (e) => {
  const row = e.target.closest(".row");
  if (!row) return;
  document.querySelectorAll(".row.selected").forEach((r) => r.classList.remove("selected"));
  row.classList.add("selected", "read");
});

// Rename a feed. htmx's hx-prompt can't pre-fill its dialog, so we ask with
// window.prompt ourselves, using the current name as the default, and send the
// answer in the HX-Prompt header that the server reads.
document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-rename-url]");
  if (!btn) return;
  const name = window.prompt("Rename this feed to:", btn.dataset.renameName ?? "");
  if (name === null) return; // Cancelled
  htmx.ajax("POST", btn.dataset.renameUrl, {
    source: btn,
    swap: "none",
    headers: { "HX-Prompt": name },
  });
});

// Keyboard scrolling for the article pane: ↑/k and ↓/j.
const SCROLL_STEP = 80;
const SCROLL_KEYS = {
  ArrowDown: 1, j: 1,
  ArrowUp: -1, k: -1,
};
const SCROLL_CODES = { KeyJ: 1, KeyK: -1 };
function scrollOnKey(e) {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  // Caps Lock turns "j" into "J", and some layouts report a different key value,
  // so fall back to the physical key code.
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const dir = SCROLL_KEYS[key] ?? SCROLL_CODES[e.code];
  if (!dir || (e.shiftKey && key.startsWith("Arrow"))) return; // Shift+arrow selects text
  const t = e.target;
  if (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
  const reader = document.getElementById("reader");
  if (!reader) return;
  e.preventDefault();
  reader.scrollBy({ top: dir * SCROLL_STEP, behavior: "smooth" });
}
document.addEventListener("keydown", scrollOnKey);

// Newsletters render in a sandboxed iframe (see _reader.html). Grow it to fit its content so the
// reader pane scrolls as one, and keep the scroll keys working after a click inside it.
// "load" doesn't bubble, so listen in the capture phase to catch frames from htmx swaps too.
document.addEventListener("load", (e) => {
  const frame = e.target;
  if (!(frame instanceof HTMLIFrameElement) || !frame.classList.contains("email-frame")) return;
  const doc = frame.contentDocument;
  if (!doc) return;
  const fit = () => (frame.style.height = `${doc.documentElement.scrollHeight}px`);
  fit();
  new ResizeObserver(fit).observe(doc.documentElement); // late-loading images change the height
  doc.addEventListener("keydown", scrollOnKey);
}, true);

let toastTimer;
document.addEventListener("htmx:afterSwap", (e) => {
  const target = e.detail.target;
  if (target.id === "reader") {
    target.scrollTop = 0;
    const title = target.querySelector("h1");
    if (title) document.title = `${title.textContent.trim()} · Reader`;
  }
  if (target.id === "toast") {
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (target.innerHTML = ""), 5000);
  }
});
