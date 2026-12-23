// Workspace list: filter tabs and a quick search. Without JavaScript every workspace is shown.
(function () {
  "use strict";

  var list = document.getElementById("wl-list");
  if (!list) return;
  var cards = Array.prototype.slice.call(list.querySelectorAll(".wl-card"));
  var tabs = document.querySelectorAll(".wl-tabs button");
  var search = document.getElementById("wl-q");
  var none = document.getElementById("wl-none");
  var filter = "all";

  // Arabic and Persian keyboards type the same letters differently
  var plain = function (text) {
    return text.replace(/ي/g, "ی").replace(/ك/g, "ک").toLowerCase();
  };

  var fits = function (card) {
    var status = card.dataset.status;
    if (filter === "turn" && card.dataset.turn !== "1") return false;
    if (filter === "active" && ["in_progress", "submitted", "requested_revision"].indexOf(status) < 0) return false;
    if (filter === "done" && status !== "completed" && status !== "cancelled") return false;
    var words = plain(search.value).split(/\s+/).filter(Boolean);
    var text = plain(card.dataset.text);
    return words.every(function (word) { return text.indexOf(word) >= 0; });
  };

  var apply = function () {
    var shown = 0;
    cards.forEach(function (card) {
      card.hidden = !fits(card);
      if (!card.hidden) shown++;
    });
    none.hidden = shown > 0;
  };

  tabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      filter = tab.dataset.filter;
      tabs.forEach(function (t) { t.setAttribute("aria-pressed", String(t === tab)); });
      apply();
    });
  });
  search.addEventListener("input", apply);
})();
