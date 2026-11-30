// 入口・共通ページの小さな動き：競技切り替えの開閉、全競技の大会一覧の絞り込み、アクセス解析のイベント（GA4 導入時のみ）。
(function () {
  "use strict";
  function track(name, params) {
    try {
      if (typeof window.gtag !== "function") return;
      window.gtag("event", name, Object.assign({ sport: "portal", source_page: location.pathname }, params || {}));
    } catch (e) { /* 計測の失敗で画面を止めない */ }
  }
  document.addEventListener("click", function (ev) {
    var el = ev.target.closest && ev.target.closest("[data-track]");
    if (el) track(el.getAttribute("data-track"), { sport_target: el.getAttribute("data-sport") || "", link_type: "internal" });
  });

  var sw = document.querySelector(".sport-switch");
  if (sw) {
    document.addEventListener("click", function (ev) { if (sw.open && !sw.contains(ev.target)) sw.open = false; });
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape" && sw.open) { sw.open = false; sw.querySelector("summary").focus(); } });
  }

  var list = document.getElementById("all-events");
  if (!list) return;
  var buttons = Array.prototype.slice.call(document.querySelectorAll("[data-sport-filter]"));
  var beginner = document.getElementById("only-beginner");
  var count = document.getElementById("ev-count");
  var params = new URLSearchParams(location.search);
  var state = { sport: params.get("sport") || "", beginner: params.get("beginner") === "1" };
  function apply(push) {
    var shown = 0, lastMonth = null, monthHas = {};
    list.querySelectorAll(".ev-row").forEach(function (r) {
      var ok = (!state.sport || r.dataset.sport === state.sport) && (!state.beginner || r.dataset.beginner === "1");
      r.hidden = !ok;
      if (ok) shown++;
    });
    list.querySelectorAll("li").forEach(function (li) {
      if (li.classList.contains("ev-month")) { lastMonth = li; monthHas[li.dataset.month] = false; return; }
      if (!li.hidden && lastMonth) monthHas[lastMonth.dataset.month] = true;
    });
    list.querySelectorAll(".ev-month").forEach(function (m) { m.hidden = !monthHas[m.dataset.month]; });
    count.textContent = shown + "件";
    buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.sportFilter === state.sport)); });
    if (beginner) beginner.checked = state.beginner;
    if (push) {
      var q = new URLSearchParams();
      if (state.sport) q.set("sport", state.sport);
      if (state.beginner) q.set("beginner", "1");
      var s = q.toString();
      history.replaceState(null, "", location.pathname + (s ? "?" + s : ""));
      track("filter_events", { content_type: "all_events", sport_target: state.sport });
    }
  }
  buttons.forEach(function (b) { b.addEventListener("click", function () { state.sport = b.dataset.sportFilter; apply(true); }); });
  if (beginner) beginner.addEventListener("change", function () { state.beginner = beginner.checked; apply(true); });
  apply(false);
})();
