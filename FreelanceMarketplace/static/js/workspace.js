(function () {
  "use strict";

  var root = document.querySelector(".ws");
  if (!root) return;

  /* ------------------------------------------------------------- tabs */
  var tabs = [].slice.call(root.querySelectorAll("[data-ws-tab]"));
  var panels = [].slice.call(root.querySelectorAll("[data-ws-panel]"));
  var list = root.querySelector(".ws-chat__list");
  var dividerPlaced = false;

  function scrollChat() {
    if (!list) return;
    var firstNew = list.querySelector(".ws-msg.is-new");
    if (firstNew) {
      if (!dividerPlaced) {
        var d = document.createElement("div");
        d.className = "ws-newdivider";
        d.textContent = "پیام‌های جدید";
        list.insertBefore(d, firstNew);
        dividerPlaced = true;
      }
      list.scrollTop = Math.max(list.querySelector(".ws-newdivider").offsetTop - 12, 0);
    } else {
      list.scrollTop = list.scrollHeight;
    }
  }

  function isTab(name) {
    return tabs.some(function (t) { return t.dataset.wsTab === name; });
  }

  function showTab(name, updateHash) {
    if (!isTab(name)) name = "overview";
    tabs.forEach(function (t) {
      t.setAttribute("aria-selected", String(t.dataset.wsTab === name));
    });
    panels.forEach(function (p) {
      p.hidden = p.dataset.wsPanel !== name;
    });
    if (updateHash && window.history.replaceState) {
      window.history.replaceState(null, "", "#" + name);
    }
    if (name === "messages") scrollChat();
  }

  if (tabs.length) {
    tabs.forEach(function (t) {
      t.addEventListener("click", function () { showTab(t.dataset.wsTab, true); });
    });

    [].forEach.call(root.querySelectorAll("[data-ws-goto]"), function (a) {
      a.addEventListener("click", function (e) {
        e.preventDefault();
        showTab(a.dataset.wsGoto, true);
        var bar = root.querySelector(".ws-tabs");
        if (bar && bar.scrollIntoView) bar.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });

    window.addEventListener("hashchange", function () {
      var h = window.location.hash.slice(1);
      if (isTab(h)) showTab(h, false);
    });

    var hash = window.location.hash.slice(1);
    var initial;
    if (isTab(hash)) {
      initial = hash;
    } else if (new URLSearchParams(window.location.search).has("page")) {
      initial = "messages";
    } else {
      initial = root.dataset.defaultTab || "overview";
    }
    showTab(initial, false);
  } else {
    scrollChat();  // conversation page: the chat is always visible
  }

  /* --------------------------------------------------------- composer */
  var form = root.querySelector(".ws-composer");
  if (form) {
    var ta = form.querySelector("textarea");
    var send = form.querySelector(".ws-send");
    var counter = form.querySelector("[data-count]");
    var draftKey = "ws-draft-" + (form.dataset.project || "");
    var coarse = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;

    function refresh() {
      ta.style.height = "auto";
      ta.style.height = Math.min(ta.scrollHeight, 160) + "px";
      if (counter) counter.textContent = ta.value.length;
      send.disabled = !ta.value.trim();
    }

    try {
      var saved = window.sessionStorage.getItem(draftKey);
      if (saved && !ta.value) ta.value = saved;
    } catch (e) { /* storage unavailable: ignore */ }

    ta.addEventListener("input", function () {
      refresh();
      try { window.sessionStorage.setItem(draftKey, ta.value); } catch (e) { /* ignore */ }
    });

    ta.addEventListener("keydown", function (e) {
      // desktop: Enter sends, Shift+Enter inserts a new line; phones keep Enter = new line
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !coarse) {
        e.preventDefault();
        if (ta.value.trim()) {
          if (form.requestSubmit) form.requestSubmit();
          else form.submit();
        }
      }
    });

    form.addEventListener("submit", function (e) {
      if (!ta.value.trim()) {
        e.preventDefault();
        return;
      }
      send.disabled = true;
      try { window.sessionStorage.removeItem(draftKey); } catch (err) { /* ignore */ }
    });

    refresh();
  }
})();