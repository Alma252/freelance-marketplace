// Project page: tabs and the share button. Without JavaScript all tab panels are simply visible.
(function () {
  "use strict";

  // ---------- تب‌ها ----------
  var list = document.getElementById("pd-tabs");
  if (list) {
    var tabs = Array.prototype.slice.call(list.querySelectorAll("a"));
    var panels = tabs.map(function (tab) { return document.querySelector(tab.getAttribute("href")); });

    var show = function (index) {
      tabs.forEach(function (tab, i) {
        tab.setAttribute("aria-selected", String(i === index));
        tab.tabIndex = i === index ? 0 : -1; // Tab key enters the row once, arrows move inside it
        panels[i].hidden = i !== index;
      });
    };

    list.setAttribute("role", "tablist");
    tabs.forEach(function (tab, i) {
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-controls", panels[i].id);
      panels[i].setAttribute("role", "tabpanel");
      panels[i].setAttribute("aria-labelledby", tab.id);
      tab.addEventListener("click", function (event) {
        event.preventDefault();
        show(i);
      });
      tab.addEventListener("keydown", function (event) {
        // the page is right-to-left: the next tab is on the left
        var step = { ArrowLeft: 1, ArrowRight: -1 }[event.key];
        if (!step) return;
        event.preventDefault();
        var next = (i + step + tabs.length) % tabs.length;
        show(next);
        tabs[next].focus();
      });
    });
    list.classList.add("is-ready");

    // a link such as the rating beside the employer opens its tab
    var open = function (hash) {
      var index = panels.findIndex(function (panel) { return "#" + panel.id === hash; });
      if (index >= 0) show(index);
      return index >= 0;
    };
    if (!open(location.hash)) show(0);
    document.querySelectorAll("[data-open-tab]").forEach(function (link) {
      link.addEventListener("click", function (event) {
        event.preventDefault();
        open(link.getAttribute("href"));
        list.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });
  }

  // ---------- اشتراک‌گذاری ----------
  var share = document.getElementById("pd-share");
  if (share) {
    var label = share.querySelector("span");
    var original = label.textContent;
    var address = location.origin + location.pathname;

    share.hidden = false;
    share.addEventListener("click", function () {
      // phones have their own share sheet; elsewhere the address is copied
      if (navigator.share && matchMedia("(pointer: coarse)").matches) {
        navigator.share({ title: share.dataset.title, url: address }).catch(function () {});
        return;
      }
      if (!navigator.clipboard) { // only exists on https and localhost
        window.prompt("نشانی این پروژه:", address);
        return;
      }
      navigator.clipboard.writeText(address).then(function () {
        label.textContent = "لینک کپی شد";
        share.classList.add("is-done");
        setTimeout(function () {
          label.textContent = original;
          share.classList.remove("is-done");
        }, 2200);
      }, function () { window.prompt("نشانی این پروژه:", address); });
    });
  }
})();
