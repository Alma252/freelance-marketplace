// Project list: live search, suggestions, filters and grid/list view
(function () {
  "use strict";

  const form = document.getElementById("filter-form");
  const input = document.getElementById("q");
  const box = document.getElementById("suggest-box");
  const results = document.getElementById("results");
  const panel = document.getElementById("filter-panel");
  const toggle = document.getElementById("filter-toggle");
  const suggestUrl = form && form.dataset.suggest;

  if (!form || !input || !box || !results || !panel || !toggle) return;

  let resultsController = null;
  let suggestController = null;
  let resultsTimer = null;
  let suggestTimer = null;
  let activeSuggestion = -1;

  function buildQueryString() {
    const params = new URLSearchParams();
    const formData = new FormData(form);

    formData.forEach(function (value, key) {
      const normalized = String(value).trim();
      if (normalized !== "") params.append(key, normalized);
    });

    return params.toString();
  }

  function hideSuggestions() {
    box.hidden = true;
    box.innerHTML = "";
    activeSuggestion = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  function loadResults() {
    if (resultsController) resultsController.abort();

    resultsController = new AbortController();
    const queryString = buildQueryString();
    const url = form.action + (queryString ? "?" + queryString : "");

    results.classList.add("is-loading");

    fetch(url, {
      method: "GET",
      headers: { "X-Requested-With": "fetch" },
      credentials: "same-origin",
      signal: resultsController.signal
    })
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.text();
      })
      .then(function (html) {
        results.innerHTML = html;
        results.classList.remove("is-loading");
        showView();
        history.replaceState(null, "", url);
      })
      .catch(function (error) {
        if (error.name === "AbortError") return;
        results.classList.remove("is-loading");
        results.innerHTML =
          '<div class="mk-empty">' +
          '<h3>دریافت پروژه‌ها با مشکل روبه‌رو شد</h3>' +
          '<p>اتصال را بررسی کنید و دوباره تلاش کنید.</p></div>';
      });
  }

  function loadSuggestions() {
    const query = input.value.trim();

    if (query.length < 2) {
      if (suggestController) suggestController.abort();
      hideSuggestions();
      return;
    }

    if (suggestController) suggestController.abort();
    suggestController = new AbortController();

    fetch(suggestUrl + "?q=" + encodeURIComponent(query), {
      method: "GET",
      credentials: "same-origin",
      signal: suggestController.signal
    })
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then(function (data) {
        box.innerHTML = "";
        activeSuggestion = -1;

        const suggestions = Array.isArray(data.suggestions) ? data.suggestions : [];
        if (!suggestions.length) {
          hideSuggestions();
          return;
        }

        suggestions.forEach(function (text, index) {
          const item = document.createElement("li");
          item.id = "project-suggestion-" + index;
          item.setAttribute("role", "option");
          item.setAttribute("aria-selected", "false");
          item.textContent = text;

          item.addEventListener("mousedown", function (event) {
            // جلوگیری از blur شدن input پیش از انتخاب پیشنهاد
            event.preventDefault();
            input.value = text;
            hideSuggestions();
            loadResults();
          });

          box.appendChild(item);
        });

        box.hidden = false;
        input.setAttribute("aria-expanded", "true");
      })
      .catch(function (error) {
        if (error.name !== "AbortError") hideSuggestions();
      });
  }

  function scheduleResults() {
    window.clearTimeout(resultsTimer);
    resultsTimer = window.setTimeout(loadResults, 350);
  }

  function scheduleSuggestions() {
    window.clearTimeout(suggestTimer);
    suggestTimer = window.setTimeout(loadSuggestions, 250);
  }

  // semantic search asks the AI model, so it waits for Enter or the search button
  const semantic = document.getElementById("semantic");

  input.addEventListener("input", function () {
    if (!semantic || !semantic.checked) scheduleResults();
    scheduleSuggestions();
  });

  if (semantic) semantic.addEventListener("change", loadResults);

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    window.clearTimeout(resultsTimer);
    window.clearTimeout(suggestTimer);
    hideSuggestions();
    loadResults();
  });

  form.addEventListener("change", function (event) {
    if (event.target && event.target.type !== "number") {
      loadResults();
    }
  });

  form.addEventListener("input", function (event) {
    if (event.target && event.target.type === "number") {
      scheduleResults();
    }
  });

  results.addEventListener("change", function (event) {
    if (!event.target || event.target.name !== "sort") return;

    let sortInput = form.querySelector('input[name="sort"]');
    if (!sortInput) {
      sortInput = document.createElement("input");
      sortInput.type = "hidden";
      sortInput.name = "sort";
      form.appendChild(sortInput);
    }

    sortInput.value = event.target.value;
    loadResults();
  });

  toggle.addEventListener("click", function () {
    const isOpen = panel.classList.toggle("open");
    toggle.setAttribute("aria-expanded", String(isOpen));
    toggle.classList.toggle("is-open", isOpen);
  });

  input.addEventListener("keydown", function (event) {
    const items = box.querySelectorAll('[role="option"]');
    if (box.hidden || !items.length) return;

    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      activeSuggestion = event.key === "ArrowDown"
        ? (activeSuggestion + 1) % items.length
        : (activeSuggestion - 1 + items.length) % items.length;

      items.forEach(function (item, index) {
        const selected = index === activeSuggestion;
        item.classList.toggle("active", selected);
        item.setAttribute("aria-selected", String(selected));
      });

      input.setAttribute("aria-activedescendant", items[activeSuggestion].id);
    } else if (event.key === "Enter" && activeSuggestion >= 0) {
      event.preventDefault();
      input.value = items[activeSuggestion].textContent;
      hideSuggestions();
      loadResults();
    } else if (event.key === "Escape") {
      hideSuggestions();
    }
  });

  input.addEventListener("blur", function () {
    // تا انتخاب با mousedown فرصت اجرا داشته باشد.
    window.setTimeout(hideSuggestions, 120);
  });

  // grid or list: only a preference of this browser
  function showView() {
    let view = "grid";
    try { view = localStorage.getItem("projects-view") || view; } catch (e) { /* storage is blocked */ }
    results.classList.toggle("is-list", view === "list");
    results.querySelectorAll("[data-view]").forEach(function (button) {
      button.setAttribute("aria-pressed", String(button.dataset.view === view));
    });
  }

  results.addEventListener("click", function (event) {
    const button = event.target.closest("[data-view]");
    if (!button) return;
    try { localStorage.setItem("projects-view", button.dataset.view); } catch (e) { /* storage is blocked */ }
    showView();
  });
  showView();

  // صفحه‌بندی با لینک معمولی انجام می‌شود و بدون JavaScript هم کار می‌کند.
})();
