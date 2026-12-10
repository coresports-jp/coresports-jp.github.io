// アクセス解析のイベント（GA4 を導入したときだけ送る。gtag がなければ何もしない。個人情報は送らない）
function track(name, params) {
  try {
    if (typeof window.gtag !== "function") return;
    var p = Object.assign({ sport: (location.pathname.split("/")[1] || "portal"), source_page: location.pathname }, params || {});
    window.gtag("event", name, p);
  } catch (e) { /* 計測の失敗で画面を止めない */ }
}
document.addEventListener("click", function (ev) {
  var el = ev.target.closest && ev.target.closest("[data-track]");
  if (!el) return;
  track(el.getAttribute("data-track"), {
    content_id: el.getAttribute("data-event") || el.getAttribute("data-content") || "",
    event_id: el.getAttribute("data-event") || "",
    link_type: el.getAttribute("data-link-type") || (el.host && el.host !== location.host ? "external" : "internal"),
    sport_target: el.getAttribute("data-sport") || ""
  });
});

// 日本時間の今日を基準に「本日／終了」表示を更新し、大会日程を絞り込む。
(function () {
  "use strict";

  // 日本時間の今日（YYYY-MM-DD）。閲覧者の端末のタイムゾーンに依存しない。
  function todayJST() {
    var parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Tokyo", year: "numeric", month: "2-digit", day: "2-digit"
    }).formatToParts(new Date());
    var o = {};
    parts.forEach(function (p) { o[p.type] = p.value; });
    return o.year + "-" + o.month + "-" + o.day;
  }

  var today = todayJST();

  function whenOf(date, end) {
    if (date > today) return "upcoming";
    if (today <= (end || date)) return "today";
    return "finished";
  }

  // ビルド後に日付が進んでも、表示が日本時間の今日に合うよう更新する
  document.querySelectorAll("[data-date]").forEach(function (el) {
    var w = whenOf(el.getAttribute("data-date"), el.getAttribute("data-date-end"));
    el.classList.remove("when-upcoming", "when-today", "when-finished");
    el.classList.add("when-" + w);
    el.setAttribute("data-when", w);
    var badge = el.querySelector("[data-when-badge]");
    if (badge) badge.textContent = { today: "本日開催", finished: "終了", upcoming: "" }[w];
  });

  // トップの「直近の大会」：終了したものは隠す
  document.querySelectorAll("[data-hide-finished]").forEach(function (box) {
    var visible = 0;
    box.querySelectorAll(".fixture").forEach(function (f) {
      var hide = f.getAttribute("data-when") === "finished";
      f.hidden = hide;
      if (!hide) visible++;
    });
    var empty = document.querySelector("[data-empty-upcoming]");
    if (empty) empty.hidden = visible > 0;
  });

  // 大会日程の絞り込み（区分・開催地・開催状況・時期・初心者歓迎。条件はURLに残す）
  var list = document.getElementById("events");
  if (!list) return;
  var region = document.getElementById("region");
  var when = document.getElementById("when");
  var month = document.getElementById("month");
  var beginner = document.getElementById("beginner");
  var empty = document.getElementById("empty");
  var count = document.getElementById("result-count");
  var catButtons = Array.prototype.slice.call(document.querySelectorAll('[data-filter="cat"]'));
  var DEFAULT = { cat: "", region: "", when: "upcoming", month: "", beginner: "" };
  var state = Object.assign({}, DEFAULT);
  var WHEN_LABEL = { upcoming: "開催予定", finished: "開催終了", "": "すべての期間" };

  var params = new URLSearchParams(location.search);
  Object.keys(DEFAULT).forEach(function (k) { if (params.has(k)) state[k] = params.get(k); });
  // 時期を選んだときは、開催予定・終了をまたいで探せるようにする
  if (params.has("month") && !params.has("when")) state.when = "";

  function apply(push) {
    var shown = 0;
    list.querySelectorAll(".fixture").forEach(function (f) {
      var ok = (!state.cat || f.dataset.category === state.cat) &&
        (!state.region || f.dataset.region === state.region) &&
        (!state.month || (f.dataset.date || "").slice(0, 7) === state.month) &&
        (!state.beginner || f.dataset.beginner === "1") &&
        (!state.when ||
          (state.when === "upcoming" && f.dataset.when !== "finished") ||
          (state.when === "finished" && f.dataset.when === "finished"));
      f.hidden = !ok;
      if (ok) shown++;
    });
    empty.hidden = shown !== 0;
    var cond = [WHEN_LABEL[state.when] || ""];
    if (state.cat) cond.push(state.cat);
    if (state.region) cond.push(state.region);
    if (state.month) cond.push(state.month.slice(0, 4) + "年" + parseInt(state.month.slice(5), 10) + "月");
    if (state.beginner) cond.push("初心者歓迎");
    count.textContent = cond.join("・") + "：" + shown + "件";
    catButtons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.value === state.cat)); });
    region.value = state.region;
    when.value = state.when;
    if (month) month.value = state.month;
    if (beginner) beginner.checked = !!state.beginner;
    if (push) {
      var q = new URLSearchParams();
      Object.keys(DEFAULT).forEach(function (k) { if (state[k] !== DEFAULT[k]) q.set(k, state[k]); });
      if (state.when === "upcoming" && state.month) q.set("when", "upcoming");
      var s = q.toString();
      history.replaceState(null, "", location.pathname + (s ? "?" + s : ""));
      track("filter_events", { content_type: "calendar", link_type: Object.keys(DEFAULT).filter(function (k) { return state[k] !== DEFAULT[k]; }).join(",") });
    }
  }

  catButtons.forEach(function (b) {
    b.addEventListener("click", function () { state.cat = b.dataset.value; apply(true); });
  });
  region.addEventListener("change", function () { state.region = region.value; apply(true); });
  when.addEventListener("change", function () { state.when = when.value; apply(true); });
  if (month) month.addEventListener("change", function () { state.month = month.value; apply(true); });
  if (beginner) beginner.addEventListener("change", function () { state.beginner = beginner.checked ? "1" : ""; apply(true); });
  document.getElementById("reset").addEventListener("click", function () {
    state = Object.assign({}, DEFAULT); apply(true);
  });
  apply(false);
})();

// 次の試合までのカウントダウン（日本時間の開始時刻から計算。JSがなくても日時は表示される）
(function () {
  "use strict";
  var card = document.querySelector("[data-start]");
  var out = card && card.querySelector("[data-countdown]");
  if (!out) return;
  var start = new Date(card.getAttribute("data-start")).getTime();
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function tick() {
    var diff = start - Date.now();
    if (diff <= 0) {
      out.textContent = diff > -4 * 3600 * 1000 ? "本日開催中（試合状況は公式でご確認ください）" : "";
      return false;
    }
    var d = Math.floor(diff / 86400000), h = Math.floor(diff / 3600000) % 24, m = Math.floor(diff / 60000) % 60;
    out.innerHTML = "開始まで " + (d ? "<b>" + d + "</b>日 " : "") + "<b>" + pad(h) + "</b>時間 <b>" + pad(m) + "</b>分";
    return true;
  }
  if (tick()) setInterval(tick, 30000);
})();

// 共有：各 SNS へのリンクはビルドで作る（sitegen.py の share_bar）。ここでは「URLをコピー」だけを扱う（計測は data-track で送る）
(function () {
  "use strict";
  document.querySelectorAll("[data-share-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var url = btn.getAttribute("data-share-copy");
      var done = function () {
        btn.textContent = "コピーしました";
        setTimeout(function () { btn.textContent = "URLをコピー"; }, 2000);
      };
      if (navigator.clipboard) { navigator.clipboard.writeText(url).then(done, function () { window.prompt("このURLをコピーしてください", url); }); }
      else { window.prompt("このURLをコピーしてください", url); }
    });
  });
})();

// 数字のカウントアップ（画面に入ったとき。動きを減らす設定ではそのまま表示）
(function () {
  "use strict";
  var els = document.querySelectorAll("[data-count]");
  if (!els.length || !("IntersectionObserver" in window)) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (en) {
      if (!en.isIntersecting) return;
      io.unobserve(en.target);
      var el = en.target, to = parseInt(el.getAttribute("data-count"), 10), t0 = null;
      function step(ts) {
        if (t0 === null) t0 = ts;
        var p = Math.min(1, (ts - t0) / 900);
        el.textContent = String(Math.round(to * (1 - Math.pow(1 - p, 3))));
        if (p < 1) requestAnimationFrame(step);
      }
      el.textContent = "0";
      requestAnimationFrame(step);
    });
  }, { threshold: 0.4 });
  els.forEach(function (el) { io.observe(el); });
})();

// 記事一覧：種類で絞り込み（?type= でURLに残す）
(function () {
  "use strict";
  var buttons = Array.prototype.slice.call(document.querySelectorAll("[data-type-filter]"));
  var list = document.getElementById("posts");
  if (!buttons.length || !list) return;
  function apply(type, push) {
    list.querySelectorAll(".post-card").forEach(function (c) { c.hidden = !!type && c.getAttribute("data-type") !== type; });
    buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-type-filter") === type)); });
    if (push) history.replaceState(null, "", location.pathname + (type ? "?type=" + type : ""));
  }
  buttons.forEach(function (b) {
    b.addEventListener("click", function () { apply(b.getAttribute("data-type-filter"), true); });
  });
  apply(new URLSearchParams(location.search).get("type") || "", false);
})();

// 記事の読了バー
(function () {
  "use strict";
  var bar = document.querySelector(".read-progress");
  var body = document.querySelector(".article");
  if (!bar || !body) return;
  function update() {
    var r = body.getBoundingClientRect();
    var total = r.height - window.innerHeight;
    var p = total > 0 ? Math.min(1, Math.max(0, -r.top / total)) : 1;
    bar.style.setProperty("--p", p.toFixed(3));
  }
  window.addEventListener("scroll", update, { passive: true });
  update();
})();

// 横に流れる帯の一時停止（動きを止める手段。タッチ端末でも止められるようにボタンで切り替える）
(function () {
  "use strict";
  document.querySelectorAll("[data-ticker-toggle]").forEach(function (btn) {
    var box = btn.closest(".ticker");
    btn.addEventListener("click", function () {
      var paused = !box.classList.contains("is-paused");
      box.classList.toggle("is-paused", paused);
      btn.setAttribute("aria-pressed", String(paused));
      btn.lastChild.textContent = paused ? "再生" : "停止";
    });
  });
})();

// 競技切り替え：外側をクリック・Esc で閉じる
(function () {
  "use strict";
  var sw = document.querySelector(".sport-switch");
  if (!sw) return;
  document.addEventListener("click", function (ev) { if (sw.open && !sw.contains(ev.target)) sw.open = false; });
  document.addEventListener("keydown", function (ev) { if (ev.key === "Escape" && sw.open) { sw.open = false; sw.querySelector("summary").focus(); } });
})();

// チーム一覧：名前・区分・男女で絞り込み
(function () {
  "use strict";
  var q = document.getElementById("team-q");
  if (!q) return;
  var kind = document.getElementById("team-kind"), div = document.getElementById("team-div");
  var count = document.getElementById("team-count"), empty = document.getElementById("team-empty");
  var timer;
  function apply() {
    var term = q.value.trim().toLowerCase(), shown = 0;
    document.querySelectorAll("#team-groups .team-group").forEach(function (g) {
      var n = 0;
      g.querySelectorAll(".team-card").forEach(function (c) {
        var ok = (!term || c.dataset.name.indexOf(term) >= 0) && (!kind.value || c.dataset.kind === kind.value) &&
          (!div || !div.value || (" " + c.dataset.divs + " ").indexOf(" " + div.value + " ") >= 0);
        c.hidden = !ok;
        if (ok) n++;
      });
      g.hidden = n === 0;
      shown += n;
    });
    count.textContent = shown + "チーム";
    empty.hidden = shown !== 0;
  }
  q.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { apply(); track("filter_events", { content_type: "teams" }); }, 250); });
  kind.addEventListener("change", apply);
  if (div) div.addEventListener("change", apply);
  apply();
})();

// お気に入り：閲覧者の端末（localStorage）にだけ保存する。サーバーにも計測にも中身は送らない（計測には「追加した」ことと種類だけ）。
// 入口の /favorites/ が同じキーを読んで一覧にする（portal.js）。
(function () {
  "use strict";
  var KEY = "coresports:favorites";
  function load() { try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch (e) { return []; } }
  function save(list) { try { localStorage.setItem(KEY, JSON.stringify(list)); return true; } catch (e) { return false; } }
  var btns = document.querySelectorAll("[data-fav]");
  if (!btns.length) return;
  function sync() {
    var ids = load().map(function (x) { return x.id; });
    btns.forEach(function (b) { b.setAttribute("aria-pressed", String(ids.indexOf(b.dataset.fav) >= 0)); });
  }
  var toast;
  function say(html) {
    if (!toast) { toast = document.createElement("div"); toast.className = "fav-toast"; toast.setAttribute("role", "status"); document.body.appendChild(toast); }
    toast.innerHTML = html; toast.classList.add("is-on");
    clearTimeout(say.t); say.t = setTimeout(function () { toast.classList.remove("is-on"); }, 3200);
  }
  btns.forEach(function (b) {
    b.addEventListener("click", function () {
      var list = load(), id = b.dataset.fav, i = -1;
      list.forEach(function (x, k) { if (x.id === id) i = k; });
      if (i >= 0) { list.splice(i, 1); }
      else {
        list.unshift({ id: id, kind: b.dataset.favKind, title: b.dataset.favTitle, url: b.dataset.favUrl, sport: b.dataset.favSport,
                       date: b.dataset.favDate || "", added: new Date().toISOString().slice(0, 10) });
        list = list.slice(0, 200);
      }
      if (!save(list)) { say("この端末ではお気に入りを保存できません（ブラウザの設定をご確認ください）"); return; }
      sync();
      if (i < 0) {
        track("add_favorite", { content_type: b.dataset.favKind });
        say('お気に入りに追加しました　<a href="/favorites/">一覧を見る</a>');
      } else {
        say("お気に入りから外しました");
      }
    });
  });
  sync();
})();

// 表の絞り込み（記録・施設の比較）。<select data-rec-filter="lift"> などの値と、行の data-* を比べる。
(function () {
  "use strict";
  [["[data-rec-filter]", ".rec-table", "recFilter"], ["[data-cmp]", ".cmp-table", "cmp"]].forEach(function (cfg) {
    var ctrls = Array.prototype.slice.call(document.querySelectorAll(cfg[0]));
    var table = document.querySelector(cfg[1]);
    if (!ctrls.length || !table) return;
    var count = ctrls[0].closest("div").querySelector(".rec-count");
    function apply() {
      var shown = 0;
      table.querySelectorAll("tbody tr").forEach(function (tr) {
        var ok = ctrls.every(function (c) {
          var key = c.dataset[cfg[2]];
          if (c.type === "checkbox") return !c.checked || tr.dataset[key] === "1";
          return !c.value || tr.dataset[key] === c.value;
        });
        tr.hidden = !ok;
        if (ok) shown++;
      });
      if (count) count.textContent = shown + "件";
    }
    ctrls.forEach(function (c) { c.addEventListener("change", function () { apply(); track("filter_events", { content_type: cfg[1].slice(1) }); }); });
    apply();
  });
})();

// IPF GL ポイントの計算（係数はページの #gl-data。IPF の文書のとおり、係数を小数6桁に丸めてから記録に掛ける）。入力は送信しない。
(function () {
  "use strict";
  var form = document.querySelector("[data-gl-calc]");
  var dataEl = document.getElementById("gl-data");
  if (!form || !dataEl) return;
  var D = JSON.parse(dataEl.textContent);
  var out = form.querySelector("[data-gl-points]"), coefEl = form.querySelector("[data-gl-coef]");
  function val(name) { var x = form.querySelector('input[name="' + name + '"]:checked'); return x ? x.value : ""; }
  function calc() {
    var sex = val("sex"), eq = val("equipment"), lift = val("lift");
    var bw = parseFloat(form.bw.value), res = parseFloat(form.result.value);
    var k = ((D.gl[sex] || {})[eq] || {})[lift];
    if (!k || !(bw > 0) || !(res > 0)) { out.textContent = "–"; coefEl.textContent = ""; return; }
    if (bw < (D.min[sex] || 0)) { out.textContent = "–"; coefEl.textContent = "体重 " + D.min[sex] + "kg 以上が対象です"; return; }
    var coef = Math.round(100 / (k[0] - k[1] * Math.exp(-k[2] * bw)) * 1e6) / 1e6;
    out.textContent = (Math.round(coef * res * 1000) / 1000).toFixed(3);
    coefEl.textContent = "係数 " + coef.toFixed(6) + "（" + sex + " ・ " + eq + " ・ " + lift + "）";
  }
  form.addEventListener("input", calc);
  form.addEventListener("change", calc);
  calc();
})();

// チェックリスト：チェックの状態を端末（localStorage）にだけ保存する。
(function () {
  "use strict";
  document.querySelectorAll("[data-checklist]").forEach(function (box) {
    var key = "coresports:checklist:" + box.dataset.checklist;
    var boxes = box.querySelectorAll("[data-check]");
    var state = {};
    try { state = JSON.parse(localStorage.getItem(key) || "{}"); } catch (e) { state = {}; }
    boxes.forEach(function (c) {
      c.checked = !!state[c.dataset.check];
      c.addEventListener("change", function () {
        state[c.dataset.check] = c.checked;
        try { localStorage.setItem(key, JSON.stringify(state)); } catch (e) { /* 保存できなくても画面は動く */ }
      });
    });
    var reset = box.querySelector("[data-check-reset]");
    if (reset) reset.addEventListener("click", function () {
      state = {}; boxes.forEach(function (c) { c.checked = false; });
      try { localStorage.removeItem(key); } catch (e) { /* 何もしない */ }
    });
  });
})();

// 記事へのコメント・チームと大会への応援メッセージ。送信ボタンを押したときだけ、専用の Google フォームに送る（ページを開いただけでは送らない）。
// 掲載は編集部が確認してから。送った内容はこの画面にはすぐ出ない。
(function () {
  "use strict";
  var LABEL = { comment: "コメント", cheer: "応援メッセージ" };
  Array.prototype.forEach.call(document.querySelectorAll("[data-comment-form]"), function (form) {
    var kind = form.getAttribute("data-kind") || "comment";
    var label = LABEL[kind] || "コメント";
    var body = form.querySelector("textarea[name=body]");
    var name = form.querySelector("input[name=name]");
    var consent = form.querySelector("input[name=consent]");
    var hp = form.querySelector("input[name=website]");
    var count = form.querySelector("[data-cf-count]");
    var status = form.querySelector("[data-cf-status]");
    var button = form.querySelector("button[type=submit]");
    var max = parseInt(body.getAttribute("maxlength"), 10) || 500;
    var nameRequired = form.hasAttribute("data-name-required");
    var KEY = "coresports:" + kind + "-last";
    var WAIT = 60 * 1000;   // 連続送信の間隔（端末ごと）

    function say(msg, k) {
      status.textContent = msg;
      status.className = "cf-status" + (k ? " is-" + k : "");
    }
    function update() { count.textContent = body.value.length; }
    body.addEventListener("input", update);
    update();

    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var text = body.value.trim();
      var who = name.value.trim().slice(0, 30);
      if (text.length < 2) { say(label + "を入力してください。", "error"); body.focus(); return; }
      if (text.length > max) { say(label + "は" + max + "字までです。", "error"); body.focus(); return; }
      if (nameRequired && !who) { say("表示名を入力してください（ニックネームで構いません）。", "error"); name.focus(); return; }
      if (!consent.checked) { say("プライバシーポリシーへの同意にチェックを入れてください。", "error"); consent.focus(); return; }
      var last = 0;
      try { last = parseInt(localStorage.getItem(KEY) || "0", 10); } catch (e) { /* 保存できない環境でも送れる */ }
      if (Date.now() - last < WAIT) { say("続けて送るときは、1分ほど待ってからお送りください。", "error"); return; }
      if (hp && hp.value) { form.reset(); update(); say("送信しました。編集部が確認してから掲載します。", "ok"); return; }   // ボット

      var ent = JSON.parse(form.getAttribute("data-entries"));
      var p = new URLSearchParams();
      p.append(ent.target, form.getAttribute("data-target-url"));
      p.append(ent.body, text);
      p.append(ent.name, who);
      p.append(ent.consent, form.getAttribute("data-consent"));
      button.disabled = true;
      say("送信しています…");
      // Google フォームは別のドメインなので応答は読めない（no-cors）。通信に失敗したときだけエラーになる。
      fetch(form.getAttribute("data-action"), { method: "POST", mode: "no-cors", credentials: "omit", referrerPolicy: "no-referrer", body: p })
        .then(function () {
          try { localStorage.setItem(KEY, String(Date.now())); } catch (e) { /* 無視 */ }
          form.reset(); update();
          say("送信しました。編集部が内容を確認してから掲載します（すぐには表示されません）。", "ok");
          track("submit_comment", { page_type: kind === "cheer" ? "cheer" : "article" });
        })
        .catch(function () {
          say("送信できませんでした。通信の状態を確かめて、もう一度お試しください。", "error");
        })
        .then(function () { button.disabled = false; });
    });
  });
})();

// トップの動画（site.json の hero_video）。画像を先に見せ、動画が再生できたら重ねる。
// 「視差効果を減らす」・データセーバー・遅い回線では読み込まない（画像のまま）。
(function () {
  "use strict";
  var v = document.querySelector(".hero-video[data-src]");
  if (!v) return;
  var c = navigator.connection || {};
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || c.saveData || /(^|-)2g$/.test(c.effectiveType || "")) return;
  v.muted = true;
  v.addEventListener("playing", function () { v.classList.add("is-playing"); v.closest(".hero").classList.add("has-video"); }, { once: true });
  v.src = v.dataset.src;
  var p = v.play();
  if (p && p.catch) p.catch(function () { /* 自動再生できない端末では画像のまま */ });
})();
