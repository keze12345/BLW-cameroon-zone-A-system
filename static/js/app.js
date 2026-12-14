(function () {
  var sidebar = document.querySelector("[data-sidebar]");
  var backdrop = document.querySelector("[data-backdrop]");
  var toggle = document.querySelector("[data-menu-toggle]");
  if (!sidebar || !backdrop || !toggle) return;

  function setOpen(open) {
    sidebar.classList.toggle("is-open", open);
    backdrop.classList.toggle("is-visible", open);
    toggle.setAttribute("aria-expanded", String(open));
  }

  toggle.addEventListener("click", function () {
    setOpen(!sidebar.classList.contains("is-open"));
  });
  backdrop.addEventListener("click", function () { setOpen(false); });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") setOpen(false);
  });
})();

(function () {
  var input = document.querySelector("[data-photo-input]");
  var preview = document.querySelector("[data-photo-preview]");
  if (!input || !preview) return;
  input.addEventListener("change", function () {
    var file = input.files && input.files[0];
    if (!file) return;
    preview.style.backgroundImage = "url('" + URL.createObjectURL(file) + "')";
    preview.textContent = "";
  });
})();
