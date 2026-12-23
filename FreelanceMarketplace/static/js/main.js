(function () {
  "use strict";

  // سایه‌ی هدر هنگام اسکرول
  var header = document.getElementById("site-header");
  function onScroll() {
    if (header) header.classList.toggle("scrolled", window.scrollY > 8);
  }
  onScroll();
  window.addEventListener("scroll", onScroll, { passive: true });

  // منوی موبایل
  var toggle = document.getElementById("nav-toggle");
  var menu = document.getElementById("nav-menu");
  if (toggle && menu) {
    toggle.addEventListener("click", function () {
      var open = menu.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(open));
    });
  }

  // منوی کاربر (dropdown)
  var userBtn = document.getElementById("user-btn");
  var dropdown = document.getElementById("user-dropdown");
  function closeDropdown() {
    if (!dropdown) return;
    dropdown.hidden = true;
    userBtn.setAttribute("aria-expanded", "false");
  }
  if (userBtn && dropdown) {
    userBtn.addEventListener("click", function (e) {
      e.stopPropagation();
      var willOpen = dropdown.hidden;
      dropdown.hidden = !willOpen;
      userBtn.setAttribute("aria-expanded", String(willOpen));
    });
    document.addEventListener("click", function (e) {
      if (!dropdown.contains(e.target)) closeDropdown();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") closeDropdown();
    });
  }

  // نمایش تدریجی بخش‌ها هنگام اسکرول
  var items = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) {
          en.target.classList.add("visible");
          io.unobserve(en.target);
        }
      });
    }, { threshold: 0.12 });
    items.forEach(function (el) { io.observe(el); });
  } else {
    items.forEach(function (el) { el.classList.add("visible"); });
  }

  // شمارنده‌ی انیمیشنی آمار
  document.querySelectorAll("[data-count]").forEach(function (el) {
    var target = parseInt(el.getAttribute("data-count"), 10) || 0;
    var done = false;
    function run() {
      if (done) return;
      done = true;
      var start = null, dur = 900;
      function step(ts) {
        if (!start) start = ts;
        var p = Math.min((ts - start) / dur, 1);
        el.textContent = Math.floor(p * target).toLocaleString("fa-IR");
        if (p < 1) requestAnimationFrame(step);
      }
      requestAnimationFrame(step);
    }
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (es, ob) {
        if (es[0].isIntersecting) { run(); ob.disconnect(); }
      }).observe(el);
    } else { run(); }
  });

    // ---------- تایپ‌رایتر عنوان ----------
  var typed = document.getElementById("typed");
  if (typed && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    var words = ["طراحی", "برنامه‌نویسی", "تولید محتوا", "ساخت اپلیکیشن", "تحلیل داده"];
    var wi = 0, ci = words[0].length, deleting = true;
    (function tick() {
      var w = words[wi];
      typed.textContent = w.slice(0, ci);
      var delay = deleting ? 55 : 110;
      if (!deleting && ci === w.length) { deleting = true; delay = 1600; }
      else if (deleting && ci === 0) { deleting = false; wi = (wi + 1) % words.length; delay = 300; }
      else { ci += deleting ? -1 : 1; }
      setTimeout(tick, delay);
    })();
  }

  // ---------- پارالکس کارت‌های هیرو ----------
  var para = document.getElementById("parallax");
  if (para && window.matchMedia("(pointer: fine)").matches) {
    var cards = para.querySelectorAll(".fcard");
    var hero = para.closest(".hero-x");
    hero.addEventListener("mousemove", function (e) {
      var r = hero.getBoundingClientRect();
      var x = (e.clientX - r.left) / r.width - 0.5;
      var y = (e.clientY - r.top) / r.height - 0.5;
      cards.forEach(function (c) {
        var d = parseFloat(c.getAttribute("data-depth")) || 20;
        c.style.transform = "translate(" + (-x * d) + "px," + (-y * d) + "px)";
      });
    });
    hero.addEventListener("mouseleave", function () {
      cards.forEach(function (c) { c.style.transform = ""; });
    });
  }

  // ---------- درخشش دنبال‌کننده‌ی ماوس روی کارت دسته‌بندی ----------
  document.querySelectorAll(".glow").forEach(function (el) {
    el.addEventListener("mousemove", function (e) {
      var r = el.getBoundingClientRect();
      el.style.setProperty("--mx", (e.clientX - r.left) + "px");
      el.style.setProperty("--my", (e.clientY - r.top) + "px");
    });
  });

  // ---------- اسلایدر نظرات ----------
  var testi = document.getElementById("testi");
  if (testi) {
    var slides = testi.querySelectorAll(".testi-card");
    var dots = testi.querySelectorAll(".testi-dots button");
    var cur = 0, timer;
    function show(i) {
      cur = (i + slides.length) % slides.length;
      slides.forEach(function (s, k) { s.classList.toggle("active", k === cur); });
      dots.forEach(function (d, k) { d.classList.toggle("active", k === cur); });
    }
    function auto() { clearInterval(timer); timer = setInterval(function () { show(cur + 1); }, 5000); }
    dots.forEach(function (d, k) { d.addEventListener("click", function () { show(k); auto(); }); });
    testi.addEventListener("mouseenter", function () { clearInterval(timer); });
    testi.addEventListener("mouseleave", auto);
    auto();
  }

    // ---------- داشبوردها (پروژه‌های من / پیشنهادهای من) ----------
  var dash = document.getElementById("dash");
  if (dash) {
    var rows = Array.prototype.slice.call(dash.querySelectorAll(".drow"));
    var tabs = dash.querySelectorAll(".dtab");
    var empty = document.getElementById("dash-empty");
    var cards = document.getElementById("stat-cards");

    var counts = { all: rows.length };
    rows.forEach(function (r) {
      var s = r.getAttribute("data-status");
      counts[s] = (counts[s] || 0) + 1;
    });
    tabs.forEach(function (t) {
      var f = t.getAttribute("data-filter");
      t.querySelector(".cnt").textContent = (counts[f] || 0).toLocaleString("fa-IR");
    });

    // کارت‌های آمار بر اساس نوع صفحه
    var isProjects = !!dash.querySelector('.dtab[data-filter="open"]');
    var defs = isProjects
      ? [["📁", "کل پروژه‌ها", "all"], ["🟢", "باز", "open"], ["🛠", "در حال انجام", "in_progress"], ["📝", "پیش‌نویس", "draft"]]
      : [["✉️", "کل پیشنهادها", "all"], ["⏳", "در انتظار", "pending"], ["✅", "پذیرفته‌شده", "accepted"], ["🚫", "ردشده", "rejected"]];
    cards.innerHTML = defs.map(function (d) {
      return '<div class="scard"><span class="scard-ico" aria-hidden="true">' + d[0] + '</span><div><strong>' +
        (counts[d[2]] || 0).toLocaleString("fa-IR") + '</strong><span>' + d[1] + '</span></div></div>';
    }).join("");

    var emptyTitle = document.getElementById("dash-empty-title");
    var emptyText = document.getElementById("dash-empty-text");
    var origTitle = emptyTitle.textContent, origText = emptyText.textContent;

    function applyFilter(f) {
      var shown = 0;
      rows.forEach(function (r) {
        var ok = f === "all" || r.getAttribute("data-status") === f;
        r.hidden = !ok;
        if (ok) shown++;
      });
      tabs.forEach(function (t) {
        var on = t.getAttribute("data-filter") === f;
        t.classList.toggle("active", on);
        t.setAttribute("aria-selected", String(on));
      });
      if (shown === 0) {
        empty.hidden = false;
        if (rows.length && f !== "all") {
          emptyTitle.textContent = "موردی در این وضعیت نیست";
          emptyText.textContent = "برای دیدن بقیه، تب «همه» را انتخاب کنید.";
        } else { emptyTitle.textContent = origTitle; emptyText.textContent = origText; }
      } else { empty.hidden = true; }
    }
    tabs.forEach(function (t) {
      t.addEventListener("click", function () { applyFilter(t.getAttribute("data-filter")); });
    });
  }

  // ---------- منوی «⋯» ----------
  var kebabs = document.querySelectorAll(".kebab");
  function closeKebabs(except) {
    kebabs.forEach(function (k) {
      if (k === except) return;
      k.querySelector(".kebab-menu").hidden = true;
      k.querySelector(".kebab-btn").setAttribute("aria-expanded", "false");
    });
  }
  kebabs.forEach(function (k) {
    var btn = k.querySelector(".kebab-btn"), menu = k.querySelector(".kebab-menu");
    btn.addEventListener("click", function (e) {
      e.stopPropagation();
      closeKebabs(k);
      menu.hidden = !menu.hidden;
      btn.setAttribute("aria-expanded", String(!menu.hidden));
    });
  });
  document.addEventListener("click", function () { closeKebabs(null); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeKebabs(null); });

})();
// "save project" buttons: update in place; without JavaScript the form reloads the page
document.addEventListener("submit", function (event) {
  var form = event.target;
  if (!form.hasAttribute("data-save")) return;
  event.preventDefault();
  var button = form.querySelector("button");
  button.disabled = true;
  fetch(form.action, {
    method: "POST", body: new FormData(form), credentials: "same-origin",
    headers: { "X-Requested-With": "fetch" }
  })
    .then(function (response) {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.json();
    })
    .then(function (data) {
      form.elements.saved.value = data.saved ? "0" : "1";
      button.setAttribute("aria-pressed", String(data.saved));
      button.textContent = data.saved ? "★ ذخیره شد" : "☆ ذخیره";
    })
    .catch(function () { form.submit(); })
    .then(function () { button.disabled = false; });
});
