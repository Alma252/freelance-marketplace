// Profile editor: hide skills that do not match the search box. The checkboxes stay in the form.
(function () {
  "use strict";

  var box = document.getElementById("pe-skill-q");
  var list = document.getElementById("id_skills");
  var none = document.getElementById("pe-skill-none");
  if (!box || !list) return;

  var plain = function (text) {
    return text.replace(/ي/g, "ی").replace(/ك/g, "ک").toLowerCase();
  };

  box.addEventListener("input", function () {
    var q = plain(box.value.trim());
    var shown = 0;
    list.querySelectorAll(":scope > div").forEach(function (item) {
      var ok = !q || plain(item.textContent).indexOf(q) >= 0;
      item.hidden = !ok;
      if (ok) shown++;
    });
    if (none) none.hidden = shown > 0;
  });
})();
