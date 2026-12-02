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

// お気に入りの一覧（/favorites/）。各競技のページで site.js が保存したもの（localStorage）を表示する。どこにも送らない。
(function () {
  "use strict";
  var box = document.getElementById("fav-list");
  if (!box) return;
  var KEY = "coresports:favorites";
  var KINDS = [["team", "チーム"], ["event", "大会・イベント"], ["venue", "施設・会場"]];
  function load() { try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch (e) { return []; } }
  function esc(s) { return String(s || "").replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function safeUrl(u) { return /^\/[\w\-\/]*$/.test(u || "") ? u : "/"; }   // サイト内のパスだけ
  function render() {
    var list = load();
    if (!list.length) { box.innerHTML = '<p class="empty">まだお気に入りはありません。</p>'; return; }
    var html = "";
    KINDS.forEach(function (k) {
      var items = list.filter(function (x) { return x.kind === k[0]; });
      if (k[0] === "event") items.sort(function (a, b) { return (a.date || "").localeCompare(b.date || ""); });
      if (!items.length) return;
      html += "<h2>" + k[1] + "</h2><ul class=\"fav-items\">" + items.map(function (x) {
        return '<li><a href="' + esc(safeUrl(x.url)) + '">' + esc(x.title) + "</a><small>" + esc(x.sport) + (x.date ? " ・ " + esc(x.date.replace(/-/g, "/")) : "") +
          '</small><button type="button" class="fav-remove" data-id="' + esc(x.id) + '">外す</button></li>';
      }).join("") + "</ul>";
    });
    box.innerHTML = html;
  }
  box.addEventListener("click", function (ev) {
    var b = ev.target.closest(".fav-remove");
    if (!b) return;
    var list = load().filter(function (x) { return x.id !== b.dataset.id; });
    try { localStorage.setItem(KEY, JSON.stringify(list)); } catch (e) { /* 何もしない */ }
    render();
  });
  render();
})();
