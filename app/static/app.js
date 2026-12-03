// Small UI glue on top of htmx.
document.addEventListener("click", (e) => {
  const row = e.target.closest(".row");
  if (!row) return;
  document.querySelectorAll(".row.selected").forEach((r) => r.classList.remove("selected"));
  row.classList.add("selected", "read");
});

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
