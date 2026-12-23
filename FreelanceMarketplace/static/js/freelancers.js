// Freelancer list: grid/list view and the skill chips that do not fit in one row.
(function () {
  "use strict";

  var results = document.getElementById("fl-results");
  var buttons = document.querySelectorAll(".mk-views button");
  function setView(view) {
    results.classList.toggle("is-list", view === "list");
    buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.view === view)); });
  }
  if (results && buttons.length) {
    var saved = "grid";
    try { saved = localStorage.getItem("freelancers-view") || saved; } catch (e) { /* storage is blocked */ }
    setView(saved);
    buttons.forEach(function (b) {
      b.addEventListener("click", function () {
        setView(b.dataset.view);
        try { localStorage.setItem("freelancers-view", b.dataset.view); } catch (e) { /* storage is blocked */ }
      });
    });
  }

  // skill chips: one row, the rest behind "همه‌ی مهارت‌ها". A chosen skill is always visible.
  var list = document.getElementById("fl-skills");
  var more = document.getElementById("fl-more");
  if (list && more) {
    var chips = Array.prototype.slice.call(list.children);
    var fit = function () {
      if (list.classList.contains("is-open")) return;
      chips.forEach(function (chip) { chip.hidden = false; });
      var top = chips.length ? chips[0].offsetTop : 0;
      var cut = chips.findIndex(function (chip) { return chip.offsetTop > top + 4; });
      if (cut < 0) { more.hidden = true; return; }
      chips.forEach(function (chip, i) {
        chip.hidden = i >= cut && !chip.querySelector("input").checked;
      });
      more.hidden = false;
    };
    more.hidden = false;
    fit();
    window.addEventListener("resize", fit);
    more.addEventListener("click", function () {
      list.classList.add("is-open");
      chips.forEach(function (chip) { chip.hidden = false; });
      more.hidden = true;
    });
  }

  // changing the order keeps the other filters: the form holds them in a hidden field
  var sort = document.getElementById("fl-sort");
  var form = document.getElementById("fl-form");
  if (sort && form) {
    sort.addEventListener("change", function () {
      form.elements.sort.value = sort.value;
      form.submit();
    });
  }
})();
