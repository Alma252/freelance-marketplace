/* Sends a question without reloading the page. Without this file the form still works. */
(function () {
  "use strict";

  var form = document.getElementById("ai-form");
  if (!form) return;
  var chat = document.getElementById("ai-chat");
  var text = document.getElementById("ai-text");
  var error = document.getElementById("ai-error");
  var project = document.getElementById("ai-project");
  var button = form.querySelector('button[type="submit"]');

  var hints = {
    chat: "پیام خود را بنویسید",
    draft: "ایده‌ی پروژه را در چند جمله بنویسید: چه می‌خواهید، برای چه کسی، با چه بودجه‌ای",
    suggest: "می‌توانید خالی بگذارید یا بنویسید دنبال چه پروژه‌ای هستید",
    analyze: "می‌توانید خالی بگذارید یا سؤال خود درباره‌ی پروژه را بنویسید",
    proposal: "برای متن تازه خالی بگذارید، یا متن خودتان را بنویسید تا بهتر شود"
  };

  function task() {
    return form.querySelector('input[name="task"]:checked').value;
  }

  function updateTask() {
    project.hidden = task() === "draft" || task() === "suggest";
    text.placeholder = hints[task()];
  }

  function showError(message) {
    error.textContent = message;
    error.hidden = !message;
  }

  function pendingMessage() {
    var box = document.createElement("div");
    box.className = "ai-msg ai-msg--pending";
    box.textContent = "دستیار در حال نوشتن است…";
    return box;
  }

  form.addEventListener("change", updateTask);
  updateTask();

  text.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (button.disabled) return;
    showError("");
    var body = new FormData(form); // read before anything is disabled
    var pending = pendingMessage();
    chat.appendChild(pending);
    pending.scrollIntoView({ block: "nearest", behavior: "smooth" });
    button.disabled = true;

    fetch(form.action, {
      method: "POST", body: body, credentials: "same-origin",
      headers: { "X-Requested-With": "fetch" }
    })
      .then(function (response) {
        if (response.status === 429) throw new Error("تعداد درخواست‌ها زیاد شد. چند دقیقه بعد دوباره تلاش کنید.");
        var type = response.headers.get("Content-Type") || "";
        if (type.indexOf("application/json") !== 0) throw new Error("درخواست انجام نشد. صفحه را تازه کنید.");
        return response.json();
      })
      .then(function (data) {
        if (data.error) throw new Error(data.error);
        var empty = document.getElementById("ai-empty");
        if (empty) empty.remove();
        pending.insertAdjacentHTML("beforebegin", data.html); // escaped by the server
        form.elements.conversation.value = data.conversation;
        window.history.replaceState(null, "", data.url);
        text.value = "";
      })
      .catch(function (e) {
        // fetch itself fails with a TypeError (in English) when there is no connection
        showError(e instanceof TypeError ? "ارتباط با سرور برقرار نشد." : e.message);
      })
      .then(function () {
        pending.remove();
        button.disabled = false;
        var last = chat.lastElementChild;
        if (last && last.scrollIntoView) last.scrollIntoView({ block: "nearest", behavior: "smooth" });
        text.focus({ preventScroll: true });
      });
  });
})();
