// Kis kényelmi funkciók – az app JavaScript nélkül is működik.
document.querySelectorAll("[data-autosubmit]").forEach((el) =>
  el.addEventListener("change", () => el.form.submit())
);

document.querySelectorAll("form[data-confirm]").forEach((form) =>
  form.addEventListener("submit", (e) => {
    if (!confirm(form.dataset.confirm)) e.preventDefault();
  })
);

document.querySelectorAll("select[data-new-occasion]").forEach((sel) => {
  const box = sel.form.querySelector(".new-occasion");
  const sync = () => {
    const on = sel.value === "__new";
    box.hidden = !on;
    if (on) box.querySelector("input").focus();
    else box.querySelector("input").value = "";
  };
  sel.addEventListener("change", sync);
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
