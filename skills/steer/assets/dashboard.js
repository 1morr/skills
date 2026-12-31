// The dashboard page. Reads /api/state every few seconds and redraws; never writes anything.
(function () {
  "use strict";
  var S = { data: null, seen: null, changes: [], fresh: {}, open: {}, error: null, commits: {}, index: {}, find: null };
  var STAGES = ["todo", "doing", "review", "done"];
  var STAGE_NAME = { todo: "待辦", doing: "實作中", review: "審查中", done: "完成", dropped: "不做了" };
  var WHO = { you: "你定的", together: "一起定的", agent: "agent 定的" };
  var FLAG = { "evidence-stale": "驗收改了，證據還沒重做", "evidence-missing": "完成了但沒有證據", "evidence-commit": "證據對不回 commit",
    "review-missing": "沒有審查紀錄", "review-none": "沒有經過獨立審查", "review-stale": "合併的不是審過的那一版", "merge-missing": "找不到合併紀錄",
    "ticket-phase": "沒有對到階段", "ticket-kind": "kind 只能寫 spike", "answer-missing": "探完路了但答案沒有記成決定", "ref": "指到不存在的編號", "next-say": "沒有寫下一句可以說", "next-empty": "沒有寫下一步", "phase-heading": "階段的標題讀不懂", "retro-due": "審查打回過兩次以上，還沒回顧", "next-long": "「下一步」太長，只留接下來要做的",
    "issues-missing": "還沒有問題清單，已知的問題沒有地方列", "workflow-missing": "還沒有流程檔，票怎麼做、誰檢查沒有寫下來", "review-unsaid": "有些不經過票的代碼改動，沒寫有沒有別人審過", "issue-stale": "還開著，但它的票已經完成", "issue-unproven": "寫了修好，找不到是哪個 commit 修的", "issue-quote": "是你提的，但沒有寫下你的原話", "issue-untried": "有些問題修好了，但「現在可以試」沒有寫怎麼試", "try-closed": "「現在可以試」裡有已經結案的問題" };
  var ISSUE_FROM = { you: "你", agent: "agent" };
  var SEEN_KEY = "steer-dashboard-seen", THEME_KEY = "steer-dashboard-theme", OPEN_KEY = "steer-dashboard-open";
  try { S.open = JSON.parse(localStorage.getItem(OPEN_KEY)) || {}; } catch (e) {}

  // ---------- small helpers
  function h(tag, attrs) {
    var el = document.createElement(tag), i, k;
    for (k in (attrs || {})) {
      if (k === "html") el.innerHTML = attrs[k];
      else if (k === "on") for (i in attrs.on) el.addEventListener(i, attrs.on[i]);
      else if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) el.setAttribute(k, attrs[k]);
    }
    for (i = 2; i < arguments.length; i++) add(el, arguments[i]);
    return el;
  }
  function add(el, child) {
    if (child === null || child === undefined || child === false) return;
    if (Array.isArray(child)) child.forEach(function (c) { add(el, c); });
    else el.appendChild(typeof child === "string" || typeof child === "number" ? document.createTextNode(child) : child);
  }
  function svg(w, hh, inner, cls) {
    var s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("viewBox", "0 0 " + w + " " + hh); s.setAttribute("width", w); s.setAttribute("height", hh);
    s.setAttribute("aria-hidden", "true"); if (cls) s.setAttribute("class", cls);
    s.innerHTML = inner; return s;
  }
  function esc(t) { return String(t).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  // One mark per state. Colour comes only from the classes "need" and "bad".
  function mark(kind, size) {
    var s = size || 14, c = s / 2, r = s / 2 - 1.5, inner;
    if (kind === "done") inner = '<circle cx="' + c + '" cy="' + c + '" r="' + r + '" class="fill"/>';
    else if (kind === "doing") inner = '<circle cx="' + c + '" cy="' + c + '" r="' + r + '" class="line"/><path d="M' + c + ' ' + (c - r) + 'A' + r + ' ' + r + ' 0 0 0 ' + c + ' ' + (c + r) + 'Z" class="fill"/>';
    else if (kind === "review") inner = '<circle cx="' + c + '" cy="' + c + '" r="' + r + '" class="line"/><circle cx="' + c + '" cy="' + c + '" r="' + (r - 2.6) + '" class="fill"/>';
    else if (kind === "dropped") inner = '<path d="M2 ' + c + 'H' + (s - 2) + '" class="line"/>';
    else if (kind === "blocked") inner = '<circle cx="' + c + '" cy="' + c + '" r="' + r + '" class="line"/><path d="M' + (c - r * 0.7) + ' ' + (c + r * 0.7) + 'L' + (c + r * 0.7) + ' ' + (c - r * 0.7) + '" class="line"/>';
    else if (kind === "need") inner = '<circle cx="' + c + '" cy="' + c + '" r="' + r + '" class="fill"/><circle cx="' + c + '" cy="' + c + '" r="' + (r - 2.6) + '" class="hole"/>';
    else if (kind === "warn") inner = '<circle cx="' + c + '" cy="' + c + '" r="' + r + '" class="line dash"/>';
    else if (kind === "bad") inner = '<path d="M3 3L' + (s - 3) + ' ' + (s - 3) + 'M' + (s - 3) + ' 3L3 ' + (s - 3) + '" class="line"/>';
    else if (kind === "copy") inner = '<rect x="4.5" y="4.5" width="7" height="8" class="line"/><path d="M2.5 9.5V1.5H9" class="line"/>';
    else if (kind === "chev") inner = '<path d="M' + (c - 2) + ' ' + (c - 4) + 'l4 4-4 4" class="line"/>';
    else if (kind === "new") inner = '<rect x="3" y="3" width="' + (s - 6) + '" height="' + (s - 6) + '" class="fill"/>';
    else inner = '<circle cx="' + c + '" cy="' + c + '" r="' + r + '" class="line"/>';
    return svg(s, s, inner, "mark mark-" + kind);
  }
  function titled(text) {
    var parts = String(text).split("`");
    return parts.map(function (part, i) { return i % 2 ? h("code", {}, part) : part; });
  }
  // A project's name; projects that share a name also show their folder, small, on a second line.
  function pname(p) { return p.folder ? [p.name, h("span", { class: "folder" }, p.folder)] : p.name; }
  function hasError(x) { return (x.findings || []).some(function (f) { return f.level === "error"; }); }
  function ticketKind(t) { return hasError(t) ? "bad" : t.waiting ? "need" : t.blocked ? "blocked" : STAGE_NAME[t.status] ? t.status : "bad"; }
  function stateWord(t) {
    if (hasError(t)) return "格式讀不懂";
    if (t.waiting) return "等你決定";
    if (t.blocked) return "卡住：" + t.blocked;
    return STAGE_NAME[t.status] || "格式讀不懂";
  }
  function project(key) { return S.data.projects.filter(function (p) { return p.key === key; })[0]; }
  function ticket(p, n) { return p.tickets.filter(function (t) { return t.number === n; })[0]; }
  // The tickets this one still waits for. A dropped ticket holds nothing up.
  function unmet(p, t) { return (t.needs || []).map(function (n) { return ticket(p, n); }).filter(function (o) { return o && o !== t && o.status !== "done" && o.status !== "dropped"; }); }
  function ready(p, t) { return t.status === "todo" && !hasError(t) && !t.waiting && !t.blocked && !unmet(p, t).length; }
  // Tickets in the order the work goes: finished, in hand, ready to start, still waiting; inside each, what others need comes first.
  // Numbers only say when a ticket was written, so they just settle ties. Tickets that need each other in a circle fall back to numbers.
  function ordered(p) {
    if (p.ordered) return p.ordered;
    var left = p.tickets.slice(), known = {}, placed = {}, out = [], i;
    left.forEach(function (t) { known[t.number] = true; });
    var free = function (t) { return (t.needs || []).every(function (n) { return !known[n] || placed[n] || n === t.number; }); };
    while (left.length) { i = left.findIndex(free); i = left.splice(Math.max(0, i), 1)[0]; placed[i.number] = true; out.push(i); }
    var step = function (t) { return hasError(t) ? 1 : t.status === "done" ? 0 : t.status !== "todo" ? 1 : ready(p, t) ? 2 : 3; }, at = {};
    out.forEach(function (t, k) { at[t.path] = [step(t), k]; });
    p.ordered = out.sort(function (a, b) { return at[a.path][0] - at[b.path][0] || at[a.path][1] - at[b.path][1]; });
    return p.ordered;
  }
  function commitOf(p, sha) { return p.commits.filter(function (c) { return c.sha.indexOf(sha) === 0; })[0]; }
  function pendingDecisions(p) { return p.decisions.filter(function (d) { return d.by === "agent" && !d.ratified && d.status === "accepted"; }); }
  function ago(sec) {
    var d = Math.max(0, S.data.now - sec);
    if (d < 90) return "剛剛";
    if (d < 3600) return Math.round(d / 60) + " 分鐘前";
    if (d < 86400) return Math.round(d / 3600) + " 小時前";
    return Math.round(d / 86400) + " 天前";
  }
  function day(sec) { var t = new Date(sec * 1000); return (t.getMonth() + 1) + "月" + t.getDate() + "日 " + ("0" + t.getHours()).slice(-2) + ":" + ("0" + t.getMinutes()).slice(-2); }
  function date(sec) { var t = new Date(sec * 1000); return (t.getMonth() + 1) + "月" + t.getDate() + "日"; }
  function link(href, cls) { var a = h("a", { href: "#" + href, class: cls || null }); add(a, Array.prototype.slice.call(arguments, 2)); return a; }
  function freshTag(p, key) { return S.fresh[p.key + ":" + key] ? h("span", { class: "fresh" }, mark("new", 10), "剛更新") : null; }
  // The tickets and known problems an item is about. A problem has no page of its own: its link opens the row it has under 已知問題.
  function refLinks(p, x) {
    return x.refs.map(function (n) { return h("div", {}, ticket(p, n) ? link("/p/" + p.key + "/t/" + n, "ref", n) : n); }).concat(x.issues.map(function (n) {
      var i = (p.issues || []).filter(function (o) { return o.number === n; })[0], to = "#/p/" + p.key;
      return h("div", {}, i ? h("a", { href: to, class: "ref", title: i.title, on: { click: function (event) {
        if (event.metaKey || event.ctrlKey || event.shiftKey) return;
        event.preventDefault();
        S.open[p.key + ":issues-" + i.status] = S.open[p.key + ":issue" + n] = true;
        S.find = { hash: to, words: [], at: "issue " + n, landed: false };
        if (location.hash === to) draw(true); else location.hash = to;
      } } }, "問題 " + n) : "問題 " + n);
    }));
  }
  function tryOf(p, i) { return (p["try"] || []).filter(function (x) { return x.issues.indexOf(i.number) !== -1 || (i.ticket && x.refs.indexOf(i.ticket) !== -1); }); }
  function copyButton(text) {
    var label = h("span", {}, "複製");
    var b = h("button", { class: "copy", type: "button", "aria-label": "複製這一句：" + text, on: { click: function () {
      var done = function () { b.classList.add("copied"); label.textContent = "已複製"; setTimeout(function () { b.classList.remove("copied"); label.textContent = "複製"; }, 1600); };
      var fallback = function () { var ta = h("textarea", {}); ta.value = text; document.body.appendChild(ta); ta.select(); try { document.execCommand("copy"); } catch (e) {} ta.remove(); done(); };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
    } } }, mark("copy", 14), label);
    return b;
  }
  // The sentence the owner can say next: what the project wrote, else a guess from where things stand.
  function sayOf(p) {
    if (p.say) return { text: p.say, guessed: false };
    var todo = ordered(p).filter(function (t) { return t.status === "todo"; })[0];
    if (p.waiting.length) return { text: "/steer", guessed: true };
    if (p.tickets.some(function (t) { return t.status === "doing" || t.status === "review"; })) return { text: "/steer 繼續", guessed: true };
    return { text: todo ? "/steer 做票 " + todo.number : "/steer", guessed: true };
  }
  function findings(list) {
    if (!list || !list.length) return null;
    return h("ul", { class: "flags" }, list.map(function (f) {
      var bad = f.level === "error";
      return h("li", { class: bad ? "bad" : "warn" }, mark(bad ? "bad" : "warn", 12), bad ? "格式讀不懂：" + problem(f) : flagText(f));
    }));
  }
  // What a warning says; one about a known problem says which.
  function flagText(f) { var n = /^issue (\d+)/.exec(f.message); return (n && FLAG[f.code] ? "問題 " + n[1] + "：" : "") + (FLAG[f.code] || f.message) + (f.code === "issue-untried" ? "：問題 " + f.message.split(": ").pop().split(" ").join("、") : ""); }
  function problem(f) {
    var m = f.message, q = (/"([^"]*)"/.exec(m) || [])[1];
    var said = { "front-matter": q ? "檔頭有一行讀不懂：" + q : "檔案開頭少了用 --- 包住的檔頭", "ticket-status": "狀態寫的是「" + (q || "") + "」，要是 todo、doing、review、done、dropped 其中一個",
      "ticket-name": "檔名要是「三位數字-英文短名.md」", "decision-name": "檔名要是「四位數字-英文短名.md」", "ticket-section": "少了「" + (q || "").replace("## ", "") + "」這一段，或是空的",
      "title": "沒有標題（# 開頭的那一行）", "ticket-duplicate": "票號和另一張票重複", "decision-duplicate": "決定的編號重複", "decision-status": "狀態要是 accepted 或 superseded",
      "decision-who": "誰定的（decided-by）要是 you、together、agent 其中一個", "decision-ratified": "追認（ratified）要是 yes 或 no", "review-format": "reviewed 要是一個 commit 編號，或 no", "issue-archive": "封存檔只放已結案的問題",
      "issue-heading": "問題的標題要寫成「## 編號: 哪裡不對」：" + q, "issue-status": "問題的狀態要是 open、fixed、closed 其中一個", "issue-from": "問題是誰提的（from）要是 you 或 agent", "issue-duplicate": "問題的編號重複",
      "status-missing": "找不到現況檔 docs/STATUS.md", "status-section": "現況檔少了固定的標題「" + (q || "").replace("## ", "") + "」" }[f.code];
    return said || m;
  }
  function raw(text) { return h("pre", { class: "raw" }, text); }

  // ---------- what changed since the owner last looked
  function snapshot(data) {
    var out = {};
    data.projects.forEach(function (p) {
      if (p.broken) return;
      var t = {}; p.tickets.forEach(function (x) { t[x.number] = (x.waiting ? "need" : x.status) + "|" + x.title; });
      out[p.key] = { tickets: t, waiting: p.waiting.map(function (w) { return (w.refs[0] || "") + "|" + w.html.replace(/<[^>]+>/g, ""); }),
        ratify: pendingDecisions(p).map(function (d) { return d.number; }), head: p.head, name: p.name, direct: p.direct.length,
        issues: (p.issues || []).reduce(function (all, i) { all[i.number] = i.status + "|" + i.title; return all; }, {}) };
    });
    return out;
  }
  function diff(before, after) {
    var out = [], word = function (v) { var s = v.split("|")[0]; return s === "need" ? "等你決定" : STAGE_NAME[s] || s; };
    Object.keys(after).forEach(function (key) {
      var a = after[key], b = before[key];
      if (!b) { out.push({ p: key, text: "新出現的項目" }); return; }
      Object.keys(a.tickets).forEach(function (n) {
        if (!(n in b.tickets)) out.push({ p: key, ref: n, text: "多了一張票 " + n + "：" + a.tickets[n].split("|")[1] });
        else if (word(a.tickets[n]) !== word(b.tickets[n])) out.push({ p: key, ref: n, text: "票 " + n + " 從「" + word(b.tickets[n]) + "」變成「" + word(a.tickets[n]) + "」" });
      });
      a.waiting.forEach(function (w) { if (b.waiting.indexOf(w) === -1) out.push({ p: key, ref: w.split("|")[0] || null, need: true, text: "多了一件等你決定的事：" + w.split("|")[1].slice(0, 60) }); });
      b.waiting.forEach(function (w) { if (a.waiting.indexOf(w) === -1) out.push({ p: key, text: "一件等你決定的事已經處理：" + w.split("|")[1].slice(0, 40) }); });
      a.ratify.forEach(function (n) { if (b.ratify.indexOf(n) === -1) out.push({ p: key, decision: true, text: "agent 自己定了一件事，等你追認（決定 " + n + "）" }); });
      Object.keys(a.issues).forEach(function (n) {
        var now = a.issues[n].split("|"), was = ((b.issues || a.issues)[n] || "").split("|")[0];
        if (now[0] === was || now[0] === "closed") return;
        out.push({ p: key, text: (now[0] === "fixed" ? "修好了，等你試：" : was ? "又出現的問題：" : "記下一個問題：") + now.slice(1).join("|") });
      });
      if (a.direct > b.direct) out.push({ p: key, graph: true, text: "有 " + (a.direct - b.direct) + " 個新的 commit 沒有經過票" });
    });
    return out;
  }
  function loadSeen() { try { return JSON.parse(localStorage.getItem(SEEN_KEY)); } catch (e) { return null; } }
  function saveSeen(v) { try { localStorage.setItem(SEEN_KEY, JSON.stringify(v)); } catch (e) {} }
  function receive(data) {
    var now = snapshot(data), previous = S.data ? snapshot(S.data) : null;
    if (!S.seen) { S.seen = loadSeen() || now; if (!loadSeen()) saveSeen(now); }
    if (previous) diff(previous, now).forEach(function (c) { if (c.ref) S.fresh[c.p + ":" + c.ref] = true; });
    var count = {};
    data.projects.forEach(function (p) { count[p.name] = (count[p.name] || 0) + 1; });
    data.projects.forEach(function (p) { p.folder = count[p.name] > 1 ? p.path.split("/").pop() : null; });
    S.data = data;
    S.changes = diff(S.seen, now);
    S.changes.forEach(function (c) { if (c.ref) S.fresh[c.p + ":" + c.ref] = true; });
  }
  function acknowledge() { S.seen = snapshot(S.data); saveSeen(S.seen); S.changes = []; S.fresh = {}; draw(); }
  function changesBlock(only) {
    var list = S.changes.filter(function (c) { return !only || c.p === only.key; });
    if (!list.length) return null;
    return h("section", { class: "changes", "aria-live": "polite" }, h("h2", {}, mark("new", 10), "你上次看過之後變了什麼", h("button", { class: "ack", type: "button", on: { click: acknowledge } }, "知道了")),
      h("ul", {}, list.map(function (c) {
        var p = project(c.p), to = c.ref && ticket(p, c.ref) ? "/p/" + p.key + "/t/" + c.ref : c.decision ? "/p/" + p.key + "/decisions" : c.graph ? "/p/" + p.key + "/graph" : "/p/" + p.key;
        return h("li", { class: c.need ? "need" : null }, h("span", { class: "ch-proj" }, p ? pname(p) : c.p), link(to, "ch-text", c.text));
      })));
  }

  // ---------- the board
  function needRows(list) {
    var rows = [];
    list.forEach(function (p) { p.waiting.forEach(function (w) { rows.push(h("tr", { class: "need" }, h("td", { class: "c-mark" }, mark("need", 12)),
      h("td", { class: "c-no" }, refLinks(p, w)), h("td", { class: "c-text", html: w.html }))); }); });
    var pending = [];
    list.forEach(function (p) { var n = pendingDecisions(p).length; if (n) pending.push(link("/p/" + p.key + "/decisions", null, n + " 個決定等你追認")); });
    return h("div", {}, rows.length ? h("table", { class: "board need-board", "data-at": "等你決定" }, h("caption", {}, "等你決定 " + rows.length + " 件", h("span", { class: "hint" }, "這一頁只能看。在這個項目的對話裡回答大腦；都照它的建議時說「照建議」。")), h("tbody", {}, rows))
      : h("p", { class: "calm" }, "沒有事在等你決定。"), pending.length ? h("p", { class: "ratify" }, mark("need", 12), pending) : null);
  }
  // Three short lists read from the tickets, so nobody has to keep them by hand: just finished, in hand, up next.
  function nowLists(p) {
    var line = function (t, note) { return h("li", {}, link("/p/" + p.key + "/t/" + t.number, "now-title", titled(t.title)), h("span", { class: "now-note" }, note)); };
    var part = function (label, items, none) { return [h("h3", {}, label), items.length ? h("ul", {}, items) : h("p", { class: "calm" }, none)]; };
    var done = p.tickets.filter(function (t) { return t.status === "done" && t.merged; }).map(function (t) { return { time: t.merged, el: line(t, date(t.merged)) }; })
      .concat((p.issues || []).filter(function (i) { return i.fix && i.status !== "open" && !i.ticket; }).map(function (i) { return { time: i.fix.time, el: h("li", {}, h("span", { class: "now-title" }, titled(i.title)), h("span", { class: "now-note" }, date(i.fix.time) + " 修好")) }; }))
      .sort(function (a, b) { return b.time - a.time; }).slice(0, 3).map(function (x) { return x.el; });
    var hand = p.tickets.filter(function (t) { return t.status === "doing" || t.status === "review"; }).map(function (t) { return line(t, STAGE_NAME[t.status] + (t.last ? "，最後動靜 " + ago(t.last) : "")); });
    var next = ordered(p).filter(function (t) { return t.status === "todo" && !hasError(t); }).slice(0, 3).map(function (t) {
      var u = unmet(p, t); return line(t, t.waiting ? "等你決定" : t.blocked ? "卡住" : u.length ? "等 " + u.slice(0, 3).map(function (o) { return o.number; }).join("、") : "可以開始"); });
    return h("div", { class: "now" }, part("剛做完", done, "還沒有做完的票。"), part("正在做", hand, "現在沒有票在做。"), part("接下來", next, "沒有排好的票。"));
  }
  // What happens next, with the sentence to say on one line under it.
  function nextBox(p) {
    var s = sayOf(p);
    return h("section", { class: "next-box", "data-at": "下一步" }, h("h2", {}, "下一步"),
      p.next ? h("div", { class: "md", html: p.next }) : h("p", { class: "calm" }, "項目沒有寫下一步。"), nowLists(p),
      h("p", { class: "say" }, h("span", { class: "say-label" }, "下一句可以這樣說"), h("q", {}, s.text), copyButton(s.text)),
      h("p", { class: "hint" }, "這是大腦上次停下時替你寫好的一句。貼到這個項目的對話裡就會接著做；想做別的，照自己的意思說就行。"),
      s.guessed ? h("p", { class: "guess" }, mark("warn", 12), "項目沒有寫這一句，是從現況推算的") : null);
  }
  function pictures(t) { var m = (t.evidence || "").match(/<img\b/g); return m ? m.length : 0; }
  // One ticket's line across the four stops: walked stops are joined by a solid line, the ones ahead by a faint one.
  function track(t) {
    var at = Math.max(0, STAGES.indexOf(t.status));
    return h("div", { class: "track", role: "img", "aria-label": stateWord(t) }, STAGES.map(function (s, i) {
      return h("span", { class: "stop " + (i < at ? "past" : i === at ? "here" : "ahead") }, i === at ? h("span", { class: "at", title: stateWord(t) }, mark(ticketKind(t), 16)) : h("i", {}));
    }));
  }
  function ticketRow(p, t, lead) {
    var note = [], shots = pictures(t);
    if (t.spike) note.push(h("span", { class: "tag" }, "探路票"));
    if (t.waiting) note.push(h("span", { class: "tag need" }, "等你決定"));
    else if (t.blocked) note.push(h("span", {}, "卡住：" + t.blocked));
    if (t.status === "todo") {
      var u = unmet(p, t), more = u.length - 3;
      if (u.length) note.push(h("span", { class: "waits" }, "等 ", u.slice(0, 3).map(function (o, i) { return [i ? "、" : null, link("/p/" + p.key + "/t/" + o.number, "ref", o.number)]; }), more > 0 ? " 和另外 " + more + " 張" : null));
      else if (ready(p, t)) note.push(h("span", { class: "ready" }, "可以開始"));
    }
    if (t.status === "review" && t.reviewer) note.push(h("span", {}, "審：" + t.reviewer));
    else if ((t.status === "doing" || t.status === "review") && t.worker) note.push(h("span", {}, "做：" + t.worker));
    if ((t.status === "doing" || t.status === "review") && t.last) note.push(h("span", {}, "最後動靜 " + ago(t.last)));
    if (t.commits.length) note.push(h("span", {}, t.commits.length + " commit" + (shots ? " · 圖 " + shots : "")));
    if (t.afterFact) note.push(h("span", {}, "事後補記"));
    return h("tr", { class: "t-row s-" + t.status + (t.waiting ? " need" : "") + (S.fresh[p.key + ":" + t.number] ? " fresh-row" : "") }, lead,
      h("th", { scope: "row", class: "c-title" }, link("/p/" + p.key + "/t/" + t.number, null, h("span", { class: "num" }, t.number), " ", titled(t.title))),
      h("td", { class: "c-track" }, track(t)),
      h("td", { class: "c-note" }, note, freshTag(p, t.number), findings(t.findings)));
  }
  // The timetable: one phase per block, one ticket per line, in the order the work goes. A phase folds up only once all of it is finished,
  // so what is finished in a phase still going on stays in sight; what the owner folds or unfolds by hand is remembered.
  function board(p) {
    var all = ordered(p), live = all.filter(function (t) { return t.status !== "dropped"; });
    var groups = p.phases.map(function (ph) { return { id: "ph" + ph.number, name: ph.number + ". " + ph.name, list: live.filter(function (t) { return String(t.phase) === String(ph.number); }) }; });
    var loose = live.filter(function (t) { return !p.phases.some(function (ph) { return String(ph.number) === String(t.phase); }); });
    if (loose.length) groups.push({ id: "phx", name: "沒有對到階段", list: loose });
    var dropped = all.filter(function (t) { return t.status === "dropped"; });
    if (dropped.length) groups.push({ id: "dropped", name: "不做了", list: dropped, quiet: true });
    var fold = function (id, open, usual, label, list) {
      var lacking = open ? 0 : list.filter(function (t) { return t.findings.length; }).length, news = !open && list.some(function (t) { return S.fresh[p.key + ":" + t.number]; });
      return h("td", { colspan: 3, class: "fold" }, h("button", { type: "button", "data-fold": id, "aria-expanded": String(open), on: { click: function () {
        if (open === usual) S.open[id] = !open; else delete S.open[id];
        try { localStorage.setItem(OPEN_KEY, JSON.stringify(S.open)); } catch (e) {}
        draw(true);
        Array.prototype.forEach.call(document.querySelectorAll("[data-fold]"), function (b) { if (b.getAttribute("data-fold") === id) b.focus({ preventScroll: true }); });
      } } }, mark("chev", 12), h("span", { class: "fold-label" }, label), lacking ? [mark("warn", 12), lacking + " 張有要補的地方"] : null, news ? h("span", { class: "fresh" }, mark("new", 10), "剛更新") : null));
    };
    return h("table", { class: "board timetable" }, h("caption", {}, "每張票做到哪", h("span", { class: "hint" }, "每個階段由上到下：做完、進行中、可以開始、還在等別張票。票號只是開票的先後。")),
      h("thead", {}, h("tr", {}, h("th", { class: "c-phase" }, "階段"), h("th", {}, "票"),
        h("th", { class: "c-track" }, h("div", { class: "track-head" }, STAGES.map(function (s) { return h("span", {}, STAGE_NAME[s]); }))), h("th", { class: "c-note" }, "狀況"))),
      groups.map(function (g) {
        var n = g.list.length, id = p.key + ":" + g.id, past = g.quiet ? g.list : g.list.filter(function (t) { return t.status === "done" && !hasError(t); });
        var rest = g.list.filter(function (t) { return past.indexOf(t) < 0; }), usual = !g.quiet && rest.length > 0, open = id in S.open ? S.open[id] : usual;
        var shown = (open ? past : []).concat(rest);
        var cell = h("th", { class: "c-phase", scope: "rowgroup", rowspan: Math.max(1, shown.length + (past.length ? 1 : 0)) }, h("span", { class: "ph-name" }, g.name), n && !g.quiet ? h("span", { class: "ph-count" }, past.length + "/" + n + " 張") : null);
        if (!n) return h("tbody", {}, h("tr", {}, cell, h("td", { colspan: 3, class: "uncut" }, "還沒切票")));
        var rows = shown.map(function (t, i) { return ticketRow(p, t, i || past.length ? null : cell); });
        if (past.length) rows.unshift(h("tr", { class: "fold-row" }, cell, fold(id, open, usual, g.quiet ? "不做了的 " + n + " 張票" : rest.length ? "已完成 " + past.length + " 張票" : "全部完成，" + n + " 張票", past)));
        return h("tbody", {}, rows);
      }));
  }
  // The rest of a long list, behind one row that opens it; what the owner opens is remembered.
  function foldRow(id, label, cols) {
    var open = !!S.open[id];
    return h("tr", { class: "fold-row" }, h("td", { colspan: cols, class: "fold" }, h("button", { type: "button", "data-fold": id, "aria-expanded": String(open), on: { click: function () {
      if (open) delete S.open[id]; else S.open[id] = true;
      try { localStorage.setItem(OPEN_KEY, JSON.stringify(S.open)); } catch (e) {}
      draw(true);
      Array.prototype.forEach.call(document.querySelectorAll("[data-fold]"), function (b) { if (b.getAttribute("data-fold") === id) b.focus({ preventScroll: true }); });
    } } }, mark("chev", 12), h("span", { class: "fold-label" }, label))));
  }
  // Known problems: what still is not the way the owner wants it, where each one stands, and what was fixed when.
  function issueWhere(p, i) {
    var t = i.ticket && ticket(p, i.ticket), ref = t ? link("/p/" + p.key + "/t/" + t.number, "ref", t.number) : null;
    var fixed = i.fix ? link("/p/" + p.key + "/c/" + i.fix.sha.slice(0, 12), "ref", date(i.fix.time)) : null;
    if (i.status !== "open") return i.fix ? [fixed, " 修好", ref ? ["，票 ", ref] : null] : i.status === "closed" ? "不修" : "修好了";
    return [!t ? "還沒排" : t.waiting ? ["等你決定，票 ", ref] : t.blocked ? ["卡住，票 ", ref] : t.status === "doing" || t.status === "review" ? ["正在修，票 ", ref] : ["排在票 ", ref], fixed ? h("span", { class: "again" }, fixed, " 修過，又出現") : null];
  }
  function issueRows(p) {
    if (!p.issues || !p.issues.length) return null;
    var rank = function (i) { return i.from === "you" ? 0 : 1; };
    var pick = function (status) { return p.issues.filter(function (i) { return i.status === status; }).sort(function (a, b) { return rank(a) - rank(b) || b.number - a.number; }); };
    var row = function (i) {
      var id = p.key + ":issue" + i.number, trying = i.status === "fixed" ? tryOf(p, i) : [];
      return h("tr", { class: "issue", "data-at": "issue " + i.number }, h("td", { class: "c-from" }, ISSUE_FROM[i.from] || i.from || ""),
        h("td", { class: "c-text" }, i.html || trying.length ? h("details", { open: S.open[id] ? "" : null, on: { toggle: function () { if (this.open) S.open[id] = true; else delete S.open[id]; } } }, h("summary", {}, mark("chev", 12), h("span", {}, titled(i.title))), h("div", { class: "md", html: i.html }), trying.map(function (x) { return h("p", { class: "md" }, "怎麼試：", h("span", { html: x.html })); })) : titled(i.title)),
        h("td", { class: "c-where" }, issueWhere(p, i)));
    };
    var group = function (list, max, name, label) {
      var id = p.key + ":" + name;
      return [(S.open[id] ? list : list.slice(0, max)).map(row), list.length > max ? foldRow(id, S.open[id] ? "收起" : label + (list.length - max) + " 個", 3) : null];
    };
    var open = pick("open"), fixed = pick("fixed"), closed = pick("closed");
    return h("table", { class: "board issue-board", "data-at": "已知問題" }, h("caption", {}, open.length ? "已知問題：" + open.length + " 個未修" : "已知問題：都修好了", h("span", { class: "hint" }, "知道不對、還沒修好的地方。你發現的直接在對話裡說，大腦會記進來。")),
      h("tbody", {}, group(open, 8, "issues-open", "其餘 ")),
      fixed.length ? h("tbody", {}, h("tr", {}, h("th", { colspan: 3, scope: "rowgroup", class: "sub-head" }, "已修，等你試：" + fixed.length + " 個")), group(fixed, 5, "issues-fixed", "其餘 ")) : null,
      closed.length ? h("tbody", {}, group(closed, 0, "issues-closed", "已結案 ")) : null);
  }
  // Other checkouts of the repo: where a worker is busy right now, and the ones a merge left behind.
  function workRows(p) {
    var all = p.worktrees || [], left = function (w) { var t = w.ticket && ticket(p, w.ticket); return w.merged || (t && t.status === "done"); };
    return [workTable(p, all.filter(function (w) { return !left(w); }), "正在進行的工作"), workTable(p, all.filter(left), "已經合併，還沒清掉的 worktree", "commit 都在主分支了。在對話裡叫大腦清掉就行。")];
  }
  function workTable(p, list, title, note) {
    var heads = ["分支", "票", "最後 commit", "還沒提交", "位置"];
    if (!list.length) return null;
    return h("table", { class: "board plain work" }, h("caption", {}, title, note ? h("span", { class: "hint" }, note) : null),
      h("thead", {}, h("tr", {}, heads.map(function (x) { return h("th", {}, x); }))),
      h("tbody", {}, list.map(function (w) {
        var cells = [h("code", {}, w.branch || "沒有分支"), w.ticket && ticket(p, w.ticket) ? link("/p/" + p.key + "/t/" + w.ticket, "ref", w.ticket) : "—",
          w.time ? ago(w.time) : "—", w.dirty === null ? "—" : w.dirty ? w.dirty + " 個檔" : "沒有", h("span", { class: "path" }, w.path)];
        return h("tr", {}, cells.map(function (c, i) { return h("td", { "data-label": heads[i] }, c); }));
      })));
  }
  // ---------- home: pick one project; everything else is shown one project at a time
  function lastOf(p) { return p.commits && p.commits[0] ? p.commits[0].time : 0; }
  function unfixed(p) { return (p.issues || []).filter(function (i) { return i.status === "open"; }).length; }
  // Whether the project exists anywhere but on this machine: its docs are its whole memory.
  function backupWord(p) { var b = p.backup; return !b ? "" : !b.remote ? "沒有遠端，只有這台機器有一份" : b.unpushed ? b.unpushed + " 個 commit 還沒推上去" : ""; }
  function backupNote(p) {
    var word = backupWord(p);
    return word ? h("p", { class: "guess backup", "data-at": "備份" }, p.backup.remote ? null : mark("warn", 12), word + (p.backup.remote ? "。這一頁只能看：要推上去，在這個項目的對話裡說。" : "。這一頁只能看：要在別處放一份，在這個項目的對話裡說。")) : null;
  }
  function homeList(list) {
    var weight = function (p) { return p.broken ? 2 : p.waiting.length || pendingDecisions(p).length ? 0 : 1; };
    var sorted = list.slice().sort(function (x, y) { return weight(x) - weight(y) || lastOf(y) - lastOf(x); });
    return h("section", { class: "projects" }, h("h1", {}, "所有項目"), h("p", { class: "calm" }, "選一個項目，看它的現況。等你決定的排在前面。"),
      h("ul", { class: "proj-list" }, sorted.map(function (p) {
        if (p.broken) return h("li", {}, h("div", { class: "proj" }, h("span", { class: "proj-name" }, p.name), h("span", { class: "proj-state bad" }, mark("bad", 12), "讀不出來：" + p.broken)));
        var n = p.waiting.length, r = pendingDecisions(p).length, live = p.tickets.filter(function (t) { return t.status !== "dropped"; });
        var done = live.filter(function (t) { return t.status === "done"; }).length, changed = S.changes.filter(function (c) { return c.p === p.key; }).length;
        return h("li", {}, h("a", { href: "#/p/" + p.key, class: "proj" + (n ? " need" : "") }, h("span", { class: "proj-name" }, pname(p)),
          h("span", { class: "proj-state" }, n ? [mark("need", 12), "等你決定 " + n + " 件"] : "沒有事在等你", r ? h("span", { class: "proj-ratify" }, r + " 個決定等你追認") : null),
          h("span", { class: "proj-meta" }, "完成 " + done + " / " + live.length + " 張票" + (unfixed(p) ? " · " + unfixed(p) + " 個問題未修" : "") + (lastOf(p) ? " · 最後變動 " + ago(lastOf(p)) : "") + (backupWord(p) ? " · " + backupWord(p) : ""), changed ? h("span", { class: "fresh" }, mark("new", 10), "變了 " + changed + " 處") : null)));
      })));
  }
  function switcher(current) {
    return h("details", { class: "switch" }, h("summary", {}, "換項目", mark("chev", 12)),
      h("ul", {}, S.data.projects.map(function (p) {
        return h("li", {}, h("a", { href: "#/p/" + p.key, "aria-current": p === current ? "page" : null }, p.waiting && p.waiting.length ? mark("need", 10) : h("span", { class: "no-mark" }), h("span", {}, pname(p))));
      })));
  }
  function problems(p) {
    var general = p.findings.filter(function (f) { return !p.tickets.some(function (t) { return t.path === f.path; }) && !p.decisions.some(function (d) { return f.path.indexOf("/" + d.number + "-") !== -1; }) && !p.unread.some(function (u) { return u.path === f.path; }); });
    if (!general.length && !p.unread.length) return null;
    return h("section", { class: "problems" }, h("h2", {}, "要補或讀不懂的地方"),
      general.length ? h("ul", { class: "flags" }, general.map(function (f) { var bad = f.level === "error"; return h("li", { class: bad ? "bad" : "warn" }, mark(bad ? "bad" : "warn", 12), f.code === "review-unsaid" ? null : h("span", { class: "path" }, f.path), bad ? "格式讀不懂：" + problem(f) : flagText(f)); })) : null,
      p.unread.map(function (u) { return h("details", { class: "unread" }, h("summary", {}, mark("chev", 12), mark("bad", 12), h("span", { class: "path" }, u.path), "檔名不合格式，讀不懂；點開看原文"), raw(u.text)); }));
  }

  // ---------- commit graph: one drawing for the whole list, each branch its own line
  function graphView(p) {
    var rows = p.commits, RH = 30, LW = 16, X0 = 12, lanes = [], prev = [], segs = [], nodes = [];
    if (!rows.length) return h("p", { class: "missing" }, "還沒有 commit");
    rows.forEach(function (c, r) {
      var hit = [], n, i;
      lanes.forEach(function (s, k) { if (s === c.sha) hit.push(k); });
      if (hit.length) n = hit[0]; else { n = lanes.indexOf(null); if (n === -1) { n = lanes.length; lanes.push(null); } }
      prev.forEach(function (pair, k) { if (pair[0] !== null) segs.push([pair[1], r - 1, pair[0] === c.sha ? n : k, r, pair[0] === c.sha ? n : k]); });
      hit.slice(1).forEach(function (k) { lanes[k] = null; });
      var origin = lanes.map(function (_s, k) { return k; });
      lanes[n] = c.parents.length ? c.parents[0] : null;
      c.parents.slice(1).forEach(function (parent) {
        var j = lanes.indexOf(parent);
        if (j !== -1) { segs.push([n, r, j, r + 1, j]); return; }
        j = lanes.indexOf(null); if (j === -1) { j = lanes.length; lanes.push(null); origin.push(j); }
        lanes[j] = parent; origin[j] = n;
      });
      while (lanes.length && lanes[lanes.length - 1] === null) lanes.pop();
      prev = lanes.map(function (s, k) { return [s, k < origin.length ? origin[k] : k]; });
      nodes.push([n, r, c]);
    });
    prev.forEach(function (pair, k) { if (pair[0] !== null) segs.push([pair[1], rows.length - 1, k, rows.length - 0.5, k]); });
    var cols = 1; nodes.forEach(function (x) { cols = Math.max(cols, x[0] + 1); }); segs.forEach(function (s) { cols = Math.max(cols, s[0] + 1, s[2] + 1); });
    var width = X0 + LW * cols, X = function (i) { return X0 + i * LW; }, Y = function (r) { return r * RH + RH / 2; }, out = "";
    segs.forEach(function (s) {
      var cls = "gl lane" + (s[4] % 7) + (s[4] === 0 ? " main" : ""), mid = (Y(s[1]) + Y(s[3])) / 2;
      out += s[0] === s[2] ? '<path d="M' + X(s[0]) + " " + Y(s[1]) + "L" + X(s[2]) + " " + Y(s[3]) + '" class="' + cls + '"/>'
        : '<path d="M' + X(s[0]) + " " + Y(s[1]) + "C" + X(s[0]) + " " + mid + " " + X(s[2]) + " " + mid + " " + X(s[2]) + " " + Y(s[3]) + '" class="' + cls + '"/>';
    });
    nodes.forEach(function (x) { var merge = x[2].parents.length > 1; out += '<circle cx="' + X(x[0]) + '" cy="' + Y(x[1]) + '" r="' + (merge ? 4.5 : 3.5) + '" class="gn lane' + (x[0] % 7) + (merge ? " merge" : "") + (x[2].direct ? " direct" : "") + '"/>'; });
    var list = h("div", { class: "graph", style: "--gw:" + width + "px" }, h("div", { class: "g-row g-head" }, h("span", {}, "改了什麼"), h("span", {}, "屬於"), h("span", {}, "編號"), h("span", {}, "時間")),
      h("div", { class: "g-body" }, svg(width, RH * rows.length, out, "g-lines"), rows.map(function (c) {
        return link("/p/" + p.key + "/c/" + c.sha.slice(0, 12), "g-row", h("span", { class: "g-subject" }, c.subject, c.refs.map(function (r) { return h("span", { class: "g-ref" }, r); })),
          h("span", { class: "g-note" }, commitNote(p, c, true)), h("span", { class: "g-sha" }, c.sha.slice(0, 7)), h("time", {}, day(c.time)));
      })));
    return [p.direct.length ? h("p", { class: "ratify" }, mark("need", 12), "有 " + p.direct.length + " 個 commit 沒有經過票；下次叫大腦時它會問你怎麼處理。") : null, list,
      rows.length >= 150 ? h("p", { class: "more" }, "只顯示最近 150 個 commit。") : null];
  }
  function commitNote(p, c, plain) {
    if (c.ticket) return plain ? h("span", { class: "tag" }, "票 " + c.ticket) : link("/p/" + p.key + "/t/" + c.ticket, "tag", "票 " + c.ticket);
    if (c.direct) return h("span", { class: "tag need" }, mark("need", 10), "沒有經過票");
    if (c.evidence) return h("span", { class: "tag" }, "小改動，有證據，未獨立審查");
    return null;
  }

  // ---------- detail pages
  function row(label, body, cls) { return h("section", { class: "row " + (cls || ""), "data-at": typeof label === "string" ? label : null }, h("h3", {}, label), h("div", { class: "row-body" }, body)); }
  function ratio(addN, delN, total) {
    var w = total ? Math.max(4, Math.round(100 * (addN + delN) / total)) : 100;
    return h("span", { class: "ratio", title: "加 " + addN + " 行，減 " + delN + " 行", style: "width:" + w + "%" }, h("i", { class: "plus", style: "flex:" + (addN || 0.0001) }), h("i", { class: "minus", style: "flex:" + (delN || 0.0001) }));
  }
  function decisionItem(d, quiet) {
    var pending = d.by === "agent" && !d.ratified && d.status === "accepted";
    return h("details", { class: "decision" + (pending ? " pending" : ""), "data-at": "decision " + d.number }, h("summary", {}, mark("chev", 12), h("span", { class: "num" }, d.number), h("span", { class: "d-title" }, titled(d.title)),
      h("span", { class: "who" }, hasError(d) ? [mark("bad", 10), "格式讀不懂"] : pending ? [mark("need", 10), quiet === true ? "" : "agent 定的，等你追認"] : (WHO[d.by] || "") + (d.by === "agent" && d.ratified ? "，你追認了" : ""))),
      findings(d.findings), d.raw ? raw(d.raw) : h("div", { class: "md", html: d.html }));
  }
  function folded(items, label) {
    if (items.length <= 10) return items;
    return [items.slice(0, 10), h("details", { class: "fold-list" }, h("summary", {}, mark("chev", 12), "其餘 " + (items.length - 10) + " 個" + label), items.slice(10))];
  }
  function ticketPage(p, t) {
    if (!t) return h("p", { class: "missing" }, "找不到這張票");
    var commits = t.commits.map(function (s) { return commitOf(p, s); }).filter(Boolean);
    var decisions = p.decisions.filter(function (d) { return d.ticket === t.number && d.status !== "superseded"; });
    var waiting = p.waiting.filter(function (w) { return w.refs.indexOf(t.number) !== -1; });
    var trying = (p["try"] || []).filter(function (x) { return x.refs.indexOf(t.number) !== -1; });
    var solves = (p.issues || []).filter(function (i) { return i.ticket === t.number; });
    var before = (t.needs || []).map(function (n) { return ticket(p, n); }).filter(Boolean);
    var after = p.tickets.filter(function (o) { return (o.needs || []).indexOf(t.number) !== -1 && o.status !== "dropped"; });
    function chain(label, list) {
      return list.length ? h("div", { class: "chain" }, h("span", { class: "chain-label" }, label), h("div", { class: "chain-items" }, list.map(function (o) {
        return link("/p/" + p.key + "/t/" + o.number, "chain-item", mark(ticketKind(o), 12), h("span", { class: "num" }, o.number), h("span", {}, titled(o.title)));
      }))) : null;
    }
    return h("article", { class: "detail ticket" },
      h("header", { class: "detail-head" }, h("p", { class: "crumb" }, link("/p/" + p.key, null, p.name), " / 票 " + t.number),
        h("h1", {}, titled(t.title)), t.lead ? h("div", { class: "md lead", html: t.lead }) : null, h("p", { class: "state" + (t.waiting ? " need" : "") }, mark(ticketKind(t), 14), stateWord(t), t.spike ? h("span", { class: "tag" }, "探路票：做完得到的是答案，不是功能") : null, t.branch ? h("span", { class: "tag" }, "分支 " + t.branch) : null, freshTag(p, t.number)), findings(t.findings)),
      t.raw ? row("原文", raw(t.raw), "bad") : null,
      waiting.length ? row("等你決定", waiting.map(function (w) { return h("p", { html: w.html }); }), "need") : null,
      row("你的原話", t.request ? h("div", { class: "md quote", html: t.request }) : h("p", { class: "missing" }, mark("warn", 12), "沒有寫")),
      row(t.spike ? "怎樣算有答案" : "做完的樣子", t.done ? h("div", { class: "md", html: t.done }) : h("p", { class: "missing" }, mark("warn", 12), "沒有寫")),
      t.approach ? row("怎麼做", h("div", { class: "md", html: t.approach })) : null,
      t.references ? row("參考", h("div", { class: "md", html: t.references })) : null,
      t.spike && decisions.length ? row("答案", decisions.map(function (d) { return decisionItem(d); })) : null,
      t.risk ? row("要小心", h("p", { html: t.risk }), "care") : null,
      before.length || after.length ? row("前後的票", [chain("要先做完", before), chain("做完才能開始", after)]) : null,
      solves.length ? row("要修的問題", h("ul", { class: "solves" }, solves.map(function (i) { return h("li", {}, titled(i.title), h("span", { class: "now-note" }, i.status === "open" ? "未修" : i.status === "fixed" ? "已修，等你試" : "已結案")); }))) : null,
      trying.length ? row("現在可以試", trying.map(function (x) { return h("p", { html: x.html }); })) : null,
      row("相關的 commit", commits.length ? h("ul", { class: "commit-list" }, commits.map(function (c) {
        return h("li", {}, link("/p/" + p.key + "/c/" + c.sha.slice(0, 12), "sha", c.sha.slice(0, 7)), h("span", { class: "subject" }, c.subject), h("time", {}, day(c.time)));
      })) : h("p", { class: "missing" }, "還沒有 commit")),
      commits.length ? row("實際改了什麼", changedFiles(p, commits)) : null,
      row(t.spike ? "答案的依據" : "驗收的證據", t.evidence ? [t.evidence.indexOf("<figure>") !== -1 ? h("p", { class: "more" }, "點圖看原尺寸。") : null, h("div", { class: "md evidence", html: t.evidence })] : h("p", { class: "missing" }, mark("warn", 12), t.status === "done" ? "完成了但沒有留證據" : "做完才會有")),
      t.worker || t.reviewer ? row("誰做、誰審", h("p", {}, [t.worker ? "做：" + t.worker : null, t.worker && t.reviewer ? "；" : null, t.reviewer ? "審：" + t.reviewer : null])) : null,
      t.reviewed ? row("獨立審查", h("p", {}, t.reviewed === "no" ? [mark("warn", 12), " 沒有經過獨立審查"] : ["核准的版本：", commitOf(p, t.reviewed) ? link("/p/" + p.key + "/c/" + t.reviewed.slice(0, 12), "sha", t.reviewed.slice(0, 7)) : t.reviewed.slice(0, 7)])) : null,
      t.more.map(function (m) { return row(m.name, h("div", { class: "md", html: m.html })); }),
      decisions.length && !t.spike ? row("相關的決定", decisions.map(function (d) { return decisionItem(d); })) : null);
  }
  // What a ticket really changed: its merge compared with the main line, else its branch commits added up.
  function changedFiles(p, commits) {
    var merge = commits.filter(function (c) { return c.parents.length > 1; })[0], wanted = merge ? [merge] : commits, box = h("div", { class: "files static" }, h("p", { class: "missing" }, "正在讀取…"));
    Promise.all(wanted.map(function (c) { return loadCommit(p, c.sha); })).then(function (details) {
      var files = {}, names, total = 1, noisy = 0;
      details.forEach(function (d) { ((d && d.files) || []).forEach(function (f) { if (f.noisy || f.path.indexOf("docs/") === 0) { noisy++; return; } files[f.path] = files[f.path] || { add: 0, del: 0 }; files[f.path].add += f.add; files[f.path].del += f.del; }); });
      names = Object.keys(files).sort(function (a, b) { return (files[b].add + files[b].del) - (files[a].add + files[a].del); });
      names.forEach(function (n) { total = Math.max(total, files[n].add + files[n].del); });
      box.textContent = "";
      add(box, names.slice(0, 10).map(function (n) { return h("div", { class: "file" }, h("span", { class: "file-path" }, n), h("span", { class: "file-count" }, h("b", { class: "plus" }, "+" + files[n].add), " ", h("b", { class: "minus" }, "−" + files[n].del)), h("span", { class: "ratio-box" }, ratio(files[n].add, files[n].del, total))); }));
      if (!names.length) add(box, h("p", { class: "missing" }, "只改了文件或工具自動產生的檔"));
      if (names.length > 10 || noisy) add(box, h("p", { class: "more" }, "另外 " + (Math.max(0, names.length - 10) + noisy) + " 個檔（文件和工具自動產生的），點上面的 commit 看"));
    });
    return box;
  }
  function loadCommit(p, sha) {
    var id = p.key + "/" + sha;
    if (!S.commits[id]) S.commits[id] = fetch("/api/commit/" + encodeURIComponent(p.key) + "/" + sha).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
    return S.commits[id];
  }
  // Inside a changed line, the words that actually changed get a stronger tint, the way editors show it.
  function pieces(text) { return text.match(/\s+|[A-Za-z0-9_]+|[^\sA-Za-z0-9_]/g) || []; }
  function wordDiff(before, after) {
    var x = pieces(before), y = pieces(after), n = x.length, m = y.length, pre = 0, suf = 0, i, j;
    while (pre < n && pre < m && x[pre] === y[pre]) pre++;
    while (suf < n - pre && suf < m - pre && x[n - 1 - suf] === y[m - 1 - suf]) suf++;
    var A = x.slice(pre, n - suf), B = y.slice(pre, m - suf), fa = [], fb = [], t = [];
    if (A.length * B.length > 60000) return null;
    for (i = 0; i <= A.length; i++) { t[i] = [0]; for (j = 1; j <= B.length; j++) t[i][j] = !i ? 0 : A[i - 1] === B[j - 1] ? t[i - 1][j - 1] + 1 : Math.max(t[i - 1][j], t[i][j - 1]); }
    for (i = A.length, j = B.length; i > 0 || j > 0;) {
      if (i > 0 && j > 0 && A[i - 1] === B[j - 1]) { i--; j--; }
      else if (j > 0 && (!i || t[i][j - 1] >= t[i - 1][j])) fb[--j] = true;
      else fa[--i] = true;
    }
    var kept = function (list, flags) { return list.filter(function (w, k) { return !flags[k] && /\S/.test(w); }).length; }, solid = function (list) { return list.filter(function (w) { return /\S/.test(w); }).length; };
    var same = solid(x.slice(0, pre)) + solid(x.slice(n - suf)) + kept(A, fa);
    if (same < 0.3 * Math.max(solid(x), solid(y))) return null;   // nearly everything changed: the tint on the whole line already says so
    var flags = function (list, mid, total) { return list.map(function (_w, k) { return k >= pre && k < total - suf && !!mid[k - pre]; }); };
    return [{ words: x, changed: flags(x, fa, n) }, { words: y, changed: flags(y, fb, m) }, same / Math.max(1, solid(x), solid(y))];
  }
  function diffLine(cls, line, marks) {
    var el = h("span", { class: cls });
    if (!marks) { el.textContent = line + "\n"; return el; }
    el.appendChild(document.createTextNode(line[0]));
    var run = "", on = false, flush = function () { if (run) el.appendChild(on ? h("b", { class: "chg" }, run) : document.createTextNode(run)); run = ""; };
    marks.words.forEach(function (w, k) { var c = marks.changed[k] && /\S/.test(w) || (on && marks.changed[k]); if (c !== on) { flush(); on = c; } run += w; });
    flush(); el.appendChild(document.createTextNode("\n"));
    return el;
  }
  function diffView(file) {
    var pre = h("pre", { class: "diff" }), lines = (file.patch || "").split("\n"), kind = function (line) {
      return line.indexOf("@@") === 0 ? "hunk" : /^(\+\+\+ |--- |diff |index )/.test(line) ? "meta" : line[0] === "+" ? "plus" : line[0] === "-" ? "minus" : "";
    };
    for (var i = 0; i < lines.length;) {
      if (kind(lines[i]) !== "minus") { pre.appendChild(diffLine(kind(lines[i]), lines[i])); i++; continue; }
      var gone = [], came = [];
      while (i < lines.length && kind(lines[i]) === "minus") gone.push(lines[i++]);
      while (i < lines.length && kind(lines[i]) === "plus") came.push(lines[i++]);
      // Same number of lines out and in: pair them in order. Otherwise pair each line with the one it resembles most.
      var left = [], right = [], found = [];
      if (gone.length === came.length) gone.forEach(function (g, k) { var d = wordDiff(g.slice(1), came[k].slice(1)); if (d) { left[k] = d[0]; right[k] = d[1]; } });
      else if (gone.length * came.length <= 400) {
        gone.forEach(function (g, a) { came.forEach(function (c, b) { var d = wordDiff(g.slice(1), c.slice(1)); if (d && d[2] >= 0.4) found.push([d[2], a, b, d]); }); });
        found.sort(function (p, q) { return q[0] - p[0]; }).forEach(function (f) { if (!left[f[1]] && !right[f[2]]) { left[f[1]] = f[3][0]; right[f[2]] = f[3][1]; } });
      }
      gone.forEach(function (g, k) { pre.appendChild(diffLine("minus", g, left[k])); });
      came.forEach(function (c, k) { pre.appendChild(diffLine("plus", c, right[k])); });
    }
    return pre;
  }
  function commitPage(p, c, sha) {
    var box = h("article", { class: "detail commit" }, h("p", { class: "missing" }, "正在讀取…"));
    loadCommit(p, c ? c.sha : sha).then(function (d) {
      box.textContent = "";
      if (!d) { add(box, h("p", { class: "missing" }, mark("bad", 12), "找不到這個 commit")); return; }
      var lines = d.message.split("\n"), addN = 0, delN = 0, total = 1, files = d.files.slice().sort(function (a, b) { return (a.noisy - b.noisy) || ((b.add + b.del) - (a.add + a.del)); });
      files.forEach(function (f) { addN += f.add; delN += f.del; if (!f.noisy) total = Math.max(total, f.add + f.del); });
      add(box, [h("header", { class: "detail-head" }, h("p", { class: "crumb" }, link("/p/" + p.key + "/graph", null, p.name + " 的 commit 圖"), " / " + d.sha.slice(0, 7)),
        h("h1", {}, lines[0]), h("p", { class: "state" }, d.author + " · " + day(d.time) + " · " + files.length + " 個檔，加 " + addN + " 行、減 " + delN + " 行" + (d.parents.length > 1 ? "（合併，和主線比）" : ""), c ? commitNote(p, c) : null),
        lines.slice(1).join("\n").trim() ? h("pre", { class: "message" }, lines.slice(1).join("\n").trim()) : null),
        files.length ? h("div", { class: "files" }, files.map(function (f) {
          var body = h("div", { class: "file-diff", hidden: "" });
          var head = h("button", { class: "file", type: "button", "aria-expanded": "false", on: { click: function () {
            var open = body.hasAttribute("hidden");
            if (open) { body.removeAttribute("hidden"); if (!body.firstChild) body.appendChild(f.binary ? h("p", { class: "missing" }, "這個檔不是文字，沒有可以逐行比較的差異") : diffView(f)); } else body.setAttribute("hidden", "");
            head.setAttribute("aria-expanded", String(open));
          } } }, h("span", { class: "file-path" }, mark("chev", 12), f.path), h("span", { class: "file-count" }, f.binary ? (/\.(png|jpe?g|webp|gif|svg)$/i.test(f.path) ? "圖片" : "不是文字檔") : [h("b", { class: "plus" }, "+" + f.add), " ", h("b", { class: "minus" }, "−" + f.del)]), h("span", { class: "ratio-box" }, f.binary ? null : ratio(f.add, f.del, Math.max(total, f.add + f.del))));
          return [head, body];
        })) : h("p", { class: "missing" }, "這個 commit 沒有改任何檔")]);
    });
    return box;
  }
  // A feature is a label tickets and decisions share; a decision tied to a ticket belongs to that ticket's feature.
  function featureOf(p, d) { var t = d.ticket && ticket(p, d.ticket); return d.feature || (t && t.feature) || null; }
  function features(p) {
    var order = [], by = {}, slot = function (k) { if (!by[k]) { by[k] = { name: k, tickets: [], decisions: [] }; order.push(k); } return by[k]; };
    p.tickets.forEach(function (t) { slot(t.feature || "").tickets.push(t); });
    p.decisions.forEach(function (d) { var k = featureOf(p, d); if (k && d.status !== "superseded") slot(k).decisions.push(d); });
    return order.filter(function (k) { return k; }).concat(by[""] ? [""] : []).map(function (k) { return by[k]; });
  }
  function featureState(f) {
    var live = f.tickets.filter(function (t) { return t.status !== "dropped"; }), done = live.filter(function (t) { return t.status === "done"; }).length;
    if (!live.length) return ["dropped", "不做了"];
    if (live.some(function (t) { return t.status === "doing" || t.status === "review"; })) return ["doing", done ? "能用，正在改" : "正在做"];
    if (!done) return ["todo", "還沒做"];
    return ["done", done === live.length ? "能用" : "能用，還有 " + (live.length - done) + " 張票沒做"];
  }
  function featuresPage(p) {
    var list = features(p);
    if (!list.some(function (f) { return f.name; })) return h("p", { class: "missing" }, "這個項目的票還沒有標出屬於哪個功能。");
    return h("article", { class: "detail" }, list.map(function (f) {
      var state = f.name ? featureState(f) : null, nums = f.tickets.map(function (t) { return t.number; });
      var trying = (p["try"] || []).filter(function (x) { return x.refs.some(function (n) { return nums.indexOf(n) !== -1; }); });
      return h("section", { class: "feature" }, h("h2", {}, state ? mark(state[0], 14) : null, f.name || "還沒歸到功能的票", state ? h("span", { class: "f-state" }, state[1]) : null),
        row("改過它的票", f.tickets.map(function (t) {
          return h("div", { class: "f-ticket" }, link("/p/" + p.key + "/t/" + t.number, "chain-item", mark(ticketKind(t), 12), h("span", { class: "num" }, t.number), h("span", {}, titled(t.title))),
            t.lead ? h("div", { class: "md f-lead", html: t.lead }) : null);
        })),
        trying.length ? row("現在可以試", trying.map(function (x) { return h("p", { html: x.html }); })) : null,
        f.decisions.length ? row("決定", folded(f.decisions.map(function (d) { return decisionItem(d); }), "決定")) : null);
    }));
  }
  function decisionsPage(p) {
    var live = p.decisions.filter(function (d) { return d.status !== "superseded"; }), pending = pendingDecisions(p);
    var rest = live.filter(function (d) { return pending.indexOf(d) === -1; }), groups = {};
    rest.forEach(function (d) { var f = featureOf(p, d), k = f ? "1" + f : d.ticket ? "2" + d.ticket : "0"; (groups[k] = groups[k] || []).push(d); });
    if (!p.decisions.length) return h("p", { class: "missing" }, "還沒有記下任何決定。");
    var ask = pending.length > 6 ? "這 " + pending.length + " 個決定都追認" : "追認 " + pending.map(function (d) { return d.number; }).join("、");
    return h("article", { class: "detail" }, pending.length ? row([mark("need", 12), " 等你追認：agent 自己定的 " + pending.length + " 個決定"], [
        h("p", { class: "hint" }, "這些是大腦為了不打斷你，自己先定下來的事，不擋工作。看過同意的話在對話裡說一句，它就會記成已追認；想改哪一個也直接說。"),
        h("p", { class: "say" }, h("span", { class: "say-label" }, "可以這樣說"), h("q", {}, ask), copyButton(ask)),
        folded(pending.map(function (d) { return decisionItem(d, true); }), "等你追認的決定")], "ratify-row") : null,
      Object.keys(groups).sort().map(function (k) {
        var name = k.slice(1), t = k[0] === "2" && ticket(p, name), list = groups[k], body = list.map(decisionItem);
        return row(k[0] === "1" ? name : k[0] === "2" ? "票 " + name + (t ? "　" + t.title : "") : "整個項目", folded(body, "決定"));
      }), p.decisions.length !== live.length ? h("p", { class: "more" }, "被取代的 " + (p.decisions.length - live.length) + " 個決定已隱藏。") : null);
  }
  function docPage(htmlText, empty) { return h("article", { class: "detail" }, htmlText ? h("div", { class: "md", html: htmlText }) : h("p", { class: "missing" }, empty)); }
  function retrosPage(p) {
    if (!p.retros.length) return h("p", { class: "missing" }, "還沒有做過回顧。");
    return h("article", { class: "detail" }, p.retros.map(function (r, i) { return h("details", { class: "decision", "data-at": "retro " + r.name, open: i === 0 ? "" : null }, h("summary", {}, mark("chev", 12), h("span", { class: "num" }, r.date || "日期讀不懂"), h("span", { class: "d-title" }, titled(r.title))), h("div", { class: "md", html: r.html })); }));
  }
  function drawnPage(doc, missing, noDiagram) {
    if (!doc) return h("p", { class: "missing" }, mark("warn", 12), missing);
    return h("article", { class: "detail" }, doc.diagrams.length ? doc.diagrams.map(flowchart) : h("p", { class: "missing" }, mark("warn", 12), noDiagram),
      h("div", { class: "md", html: doc.html }));
  }
  // One page for "what is this project": how it is put together, how far along it is, what was decided, what is still unchecked.
  function overviewPage(p) {
    var live = p.decisions.filter(function (d) { return d.status !== "superseded"; }), a = p.architecture;
    var phases = p.phases.map(function (ph) {
      var list = p.tickets.filter(function (t) { return String(t.phase) === String(ph.number) && t.status !== "dropped"; });
      var done = list.filter(function (t) { return t.status === "done"; }).length;
      return h("li", {}, h("p", {}, h("span", { class: "num" }, ph.number + ". "), h("strong", {}, ph.name), h("span", { class: "more" }, list.length ? "　" + done + " / " + list.length + " 張票完成" : "　還沒有切票")),
        ph.html ? h("div", { class: "md", html: ph.html }) : null);
    });
    return h("article", { class: "detail overview" },
      row("怎麼組成", a ? [a.diagrams.slice(0, 1).map(flowchart), h("div", { class: "md", html: a.html })] : h("p", { class: "missing" }, mark("warn", 12), "這個項目沒有架構檔（docs/ARCHITECTURE.md）。")),
      row("做到哪裡", [phases.length ? h("ol", { class: "phase-list" }, phases) : h("p", { class: "missing" }, "路線圖裡沒有階段。"), p.next ? h("div", { class: "md", html: p.next }) : null]),
      row("定了什麼", live.length ? folded(live.map(function (d) { return decisionItem(d); }), "決定") : h("p", { class: "missing" }, "還沒有記下任何決定。")),
      p.unverified.length ? row("還沒驗證", h("div", { class: "md" }, h("ul", {}, p.unverified.map(function (u) { return h("li", { html: u }); })))) : null,
      h("p", { class: "more" }, p.product ? [link("/p/" + p.key + "/product", "ref", "產品說明"), "　"] : null, p.glossary ? [link("/p/" + p.key + "/glossary", "ref", "詞彙"), "　"] : null, p.research ? link("/p/" + p.key + "/research", "ref", "動手前的調查") : null));
  }
  // Words the glossary explains get a dotted underline, once per block of text; pointing at one or tapping it shows the explanation.
  function hints(root, r) {
    var terms = r.p && r.p.terms, names = [], owner = {};
    S.terms = terms || [];
    if (!terms || !terms.length || r.view === "glossary") return;
    terms.forEach(function (t, i) { t.names.forEach(function (n) { var k = n.toLowerCase(); if (owner[k] === undefined) { owner[k] = i; names.push(n); } }); });
    names.sort(function (x, y) { return y.length - x.length; });
    var re = new RegExp(names.map(function (n) { return n.replace(/[.*+?^${}()|[\]\\\/]/g, "\\$&"); }).join("|"), "gi");
    Array.prototype.forEach.call(root.querySelectorAll(".md"), function (box) {
      if (box.parentNode.closest(".md")) return;
      var seen = {}, walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT, null), nodes = [], n;
      while ((n = walker.nextNode())) if (!n.parentNode.closest("a, code, pre, h1, h2, h3, h4, abbr, svg, summary")) nodes.push(n);
      nodes.forEach(function (node) {
        var text = node.nodeValue, out = [], last = 0, m, id, word;
        re.lastIndex = 0;
        while ((m = re.exec(text))) {
          word = m[0]; id = owner[word.toLowerCase()];
          if (seen[id] || (/^[\x20-\x7e]+$/.test(word) && (/[A-Za-z0-9]/.test(text.charAt(m.index - 1)) || /[A-Za-z0-9]/.test(text.charAt(m.index + word.length))))) continue;
          seen[id] = true; out.push(text.slice(last, m.index), h("abbr", { class: "term", tabindex: "0", "data-term": id }, word)); last = m.index + word.length;
        }
        if (!out.length) return;
        out.push(text.slice(last));
        var frag = document.createDocumentFragment(); add(frag, out); node.parentNode.replaceChild(frag, node);
      });
    });
  }
  function tip() { return document.getElementById("term-tip"); }
  function hideTip() { var t = tip(); if (t) { t.hidden = true; t.removeAttribute("data-for"); } }
  function showTip(el, pinned) {
    var term = (S.terms || [])[Number(el.getAttribute("data-term"))], t = tip(), box, left;
    if (!term) return;
    if (!t) { t = h("div", { id: "term-tip", class: "term-tip", role: "tooltip" }); document.body.appendChild(t); }
    t.textContent = ""; add(t, [h("strong", {}, term.names.join(" / ")), h("p", {}, term.text)]);
    t.hidden = false; t.setAttribute("data-for", el.getAttribute("data-term")); if (pinned) t.setAttribute("data-pinned", "1"); else t.removeAttribute("data-pinned");
    box = el.getBoundingClientRect(); left = Math.max(8, Math.min(box.left, document.documentElement.clientWidth - t.offsetWidth - 8));
    t.style.left = (left + window.scrollX) + "px"; t.style.top = (box.bottom + window.scrollY + 6) + "px";
  }
  function architecturePage(p) { return drawnPage(p.architecture, "這個項目沒有架構檔（docs/ARCHITECTURE.md）。", "架構檔裡沒有圖。"); }
  function workflowPage(p) { return drawnPage(p.workflow, "這個項目沒有寫流程（docs/WORKFLOW.md）。", "流程檔裡沒有圖。"); }
  // What can be tried right now. It never holds work up, so it sits apart from the things waiting on the owner.
  function tryRows(p) {
    var list = p["try"] || [], id = p.key + ":try", shown = S.open[id] ? list : list.slice(0, 5);
    if (!list.length) return null;
    return h("table", { class: "board try-board", "data-at": "現在可以試" }, h("caption", {}, "現在可以試"), h("tbody", {}, shown.map(function (t) {
      return h("tr", {}, h("td", { class: "c-no" }, refLinks(p, t)), h("td", { class: "c-text", html: t.html }));
    }), list.length > 5 ? foldRow(id, S.open[id] ? "收起" : "其餘 " + (list.length - 5) + " 樣", 2) : null));
  }

  // ---------- a small flowchart drawer for the subset of Mermaid these docs use
  function flowchart(source, forced) {
    var fail = function () { return h("figure", { class: "chart" }, h("p", { class: "missing bad" }, mark("bad", 12), "這張圖的寫法畫不出來，照原文顯示"), raw(source)); };
    try {
      var text = "", open = false, k, first, dir, nodes = {}, order = [], edges = [];
      for (k = 0; k < source.length; k++) { var ch = source[k]; if (ch === '"') open = !open; text += (ch === "\n" && open) ? "\\n" : ch; }
      var lines = text.split("\n").map(function (l) { return l.replace(/%%.*$/, "").trim(); }).filter(Boolean);
      first = /^(flowchart|graph)\s*(LR|RL|TD|TB|BT)?/i.exec(lines[0] || "");
      if (!first) return fail();
      dir = forced || (first[2] || "TD").toUpperCase();
      var NODE = /^([A-Za-z0-9_\u4e00-\u9fff-]+)\s*(\[\[|\[\(|\(\[|\(\(|\[|\(|\{|>)?/;
      var CLOSE = { "[[": "]]", "[(": ")]", "([": "])", "((": "))", "[": "]", "(": ")", "{": "}", ">": "]" };
      var readNode = function (str) {
        var m = NODE.exec(str); if (!m) return null;
        var id = m[1], rest = str.slice(m[0].length), shape = m[2] || "", label = null;
        if (shape) { var end = rest.indexOf(CLOSE[shape]); if (end === -1) return null; label = rest.slice(0, end).trim().replace(/^"|"$/g, ""); rest = rest.slice(end + CLOSE[shape].length); }
        if (!nodes[id]) { nodes[id] = { id: id, label: id, shape: "" }; order.push(id); }
        if (label !== null) { nodes[id].label = label; nodes[id].shape = shape; }
        return { id: id, rest: rest.trim() };
      };
      var EDGE = /^(?:(--|==|-\.)\s*"?([^">|]*?)"?\s*(-->|==>|\.->|---|-\.-)|(-->|---|==>|-\.->|-\.-|--o|--x|<-->))\s*(?:\|\s*"?([^|"]*)"?\s*\|)?\s*/;
      lines.slice(1).forEach(function (line) {
        if (/^(subgraph|end$|classDef|class |style |linkStyle|direction|click )/.test(line)) return;
        var left = readNode(line); if (!left) return;
        var from = [left.id], rest = left.rest, guard = 0;
        while (rest && guard++ < 20) {
          if (rest[0] === "&") { var more = readNode(rest.slice(1).trim()); if (!more) break; from.push(more.id); rest = more.rest; continue; }
          var e = EDGE.exec(rest); if (!e) break;
          var label = (e[2] || e[5] || "").trim(), style = /\./.test(e[0]) ? "dot" : "", to = [], right = readNode(rest.slice(e[0].length)); if (!right) break;
          to.push(right.id); rest = right.rest;
          while (rest[0] === "&") { var again = readNode(rest.slice(1).trim()); if (!again) break; to.push(again.id); rest = again.rest; }
          from.forEach(function (a) { to.forEach(function (b) { edges.push({ a: a, b: b, label: label, style: style, arrow: !/---|-\.-$/.test(e[3] || e[4]) }); }); });
          from = to;
        }
      });
      if (!order.length) return fail();
      // layers: longest path from the sources, ignoring edges that would close a cycle
      var rank = {}, state = {}, incoming = {}, walk = function (id) {
        state[id] = 1;
        edges.forEach(function (e) { if (e.a !== id || e.a === e.b) return; if (state[e.b] === 1) e.back = true; else if (!state[e.b]) walk(e.b); });
        state[id] = 2;
      }, depth = function (id) {
        if (rank[id] !== undefined) return rank[id];
        var best = 0; rank[id] = 0;
        edges.forEach(function (e) { if (e.b === id && !e.back && e.a !== id) best = Math.max(best, depth(e.a) + 1); });
        rank[id] = best; return best;
      };
      edges.forEach(function (e) { if (e.a !== e.b) incoming[e.b] = true; });
      order.filter(function (id) { return !incoming[id]; }).concat(order).forEach(function (id) { if (!state[id]) walk(id); });
      order.forEach(depth);
      var layers = []; order.forEach(function (id) { (layers[rank[id]] = layers[rank[id]] || []).push(id); });
      var horizontal = dir === "LR" || dir === "RL", px = function (s) { var w = 0; for (var i = 0; i < s.length; i++) w += s.charCodeAt(i) > 255 ? 14 : 7.6; return w; };
      order.forEach(function (id) { var n = nodes[id]; n.lines = n.label.split(/\\n|<br\s*\/?>/).map(function (s) { return s.trim(); }); n.w = Math.max.apply(null, n.lines.map(px)) + 28; n.h = n.lines.length * 19 + 20; });
      var widest = 0, tallest = 0;
      edges.forEach(function (e) { if (!e.label) return; var parts = e.label.split(/\\n|<br\s*\/?>/); widest = Math.max(widest, Math.max.apply(null, parts.map(px))); tallest = Math.max(tallest, parts.length * 16); });
      var gapMain = horizontal ? Math.max(64, widest + 56) : Math.max(56, tallest + 48), gapCross = 22, pos = 0, extent = 0;
      layers.forEach(function (layer) {
        var size = Math.max.apply(null, layer.map(function (id) { return horizontal ? nodes[id].w : nodes[id].h; })), cross = 0;
        layer.forEach(function (id) { var n = nodes[id]; if (horizontal) { n.x = pos + (size - n.w) / 2; n.y = cross; cross += n.h + gapCross; } else { n.y = pos + (size - n.h) / 2; n.x = cross; cross += n.w + gapCross; } });
        layer.cross = cross - gapCross; extent = Math.max(extent, layer.cross); pos += size + gapMain;
      });
      layers.forEach(function (layer) { var shift = (extent - layer.cross) / 2; layer.forEach(function (id) { if (horizontal) nodes[id].y += shift; else nodes[id].x += shift; }); });
      if (dir === "RL" || dir === "BT") order.forEach(function (id) { var n = nodes[id]; if (horizontal) n.x = pos - gapMain - n.x - n.w; else n.y = pos - gapMain - n.y - n.h; });
      var W = (horizontal ? pos - gapMain : extent) + 2, H = (horizontal ? extent : pos - gapMain) + 2, out = '<defs><marker id="fc-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" class="fc-head"/></marker></defs>';
      var backs = 0, skips = 0, before = 0, after = 0;
      var labels = "", edge = function (n, tx, ty) { var cx = n.x + n.w / 2, cy = n.y + n.h / 2, dx = tx - cx, dy = ty - cy, s = Math.min(dx ? (n.w / 2) / Math.abs(dx) : 1e9, dy ? (n.h / 2) / Math.abs(dy) : 1e9); return [cx + dx * s, cy + dy * s]; };
      edges.forEach(function (e, i) {
        var a = nodes[e.a], b = nodes[e.b]; if (a === b) return;
        var twin = edges.some(function (o) { return o !== e && o.a === e.b && o.b === e.a; }), words = e.label ? e.label.split(/\\n|<br\s*\/?>/) : [];
        var span = !words.length ? 28 : horizontal ? words.length * 16 + 16 : Math.max.apply(null, words.map(px)) + 22, bend = e.back ? span : twin ? -span : 0;
        // an edge that jumps over whole layers swings wide of the boxes in between: back edges on one side, forward ones on the other
        var lo = Math.min(rank[e.a], rank[e.b]), hi = Math.max(rank[e.a], rank[e.b]), clear = 0;
        if (hi - lo > 1) {
          order.forEach(function (id) { if (rank[id] > lo && rank[id] < hi) clear = Math.max(clear, (horizontal ? nodes[id].h : nodes[id].w) / 2); });
          bend = (e.back ? 1 : -1) * (2 * (clear + 22) + 30 * (e.back ? backs++ : skips++));
        }
        var centre = horizontal ? (a.y + a.h / 2 + b.y + b.h / 2) / 2 : (a.x + a.w / 2 + b.x + b.w / 2) / 2, reach = (words.length ? (horizontal ? words.length * 8 + 4 : Math.max.apply(null, words.map(px)) / 2 + 6) : 0) + 8;
        after = Math.max(after, centre + bend / 2 + reach - extent); before = Math.max(before, reach - (centre + bend / 2));
        var mx = (a.x + a.w / 2 + b.x + b.w / 2) / 2 + (horizontal ? 0 : bend), my = (a.y + a.h / 2 + b.y + b.h / 2) / 2 + (horizontal ? bend : 0);
        var p1 = edge(a, mx, my), p2 = edge(b, mx, my);
        out += '<path d="M' + p1[0] + " " + p1[1] + "Q" + mx + " " + my + " " + p2[0] + " " + p2[1] + '" class="fc-line ' + e.style + '"' + (e.arrow ? ' marker-end="url(#fc-arrow)"' : "") + "/>";
        if (e.label) { var parts = e.label.split(/\\n|<br\s*\/?>/), lw = Math.max.apply(null, parts.map(px)) + 10, lh = parts.length * 16 + 4;
          var fan = edges.filter(function (o) { return o.a === e.a && o.b !== e.a; }).length, into = edges.filter(function (o) { return o.b === e.b && o.a !== e.b; }).length;
          var t = fan > 1 ? 0.7 : into > 1 ? 0.3 : 0.5, u = 1 - t;
          var lx = u * u * p1[0] + 2 * u * t * mx + t * t * p2[0], ly = u * u * p1[1] + 2 * u * t * my + t * t * p2[1];
          labels += '<rect x="' + (lx - lw / 2) + '" y="' + (ly - lh / 2) + '" width="' + lw + '" height="' + lh + '" class="fc-label-bg"/>';
          parts.forEach(function (t, j) { labels += '<text x="' + lx + '" y="' + (ly - lh / 2 + 15 + j * 16) + '" class="fc-label">' + esc(t) + "</text>"; }); }
      });
      order.forEach(function (id) {
        var n = nodes[id], round = n.shape === "(" || n.shape === "([" ? 14 : n.shape === "((" ? n.h / 2 : 2;
        if (n.shape === "{") out += '<path d="M' + (n.x + n.w / 2) + " " + (n.y - 6) + "L" + (n.x + n.w + 10) + " " + (n.y + n.h / 2) + "L" + (n.x + n.w / 2) + " " + (n.y + n.h + 6) + "L" + (n.x - 10) + " " + (n.y + n.h / 2) + 'Z" class="fc-node"/>';
        else out += '<rect x="' + n.x + '" y="' + n.y + '" width="' + n.w + '" height="' + n.h + '" rx="' + round + '" class="fc-node' + (n.shape === "[(" ? " store" : "") + '"/>';
        if (n.shape === "[(") out += '<path d="M' + n.x + " " + (n.y + 7) + "H" + (n.x + n.w) + '" class="fc-line"/>';
        n.lines.forEach(function (t, j) { out += '<text x="' + (n.x + n.w / 2) + '" y="' + (n.y + 23 + j * 19) + '" class="fc-text">' + esc(t) + "</text>"; });
      });
      var pad = 14, room = Math.max(280, document.documentElement.clientWidth - 44);
      if (horizontal) H += before + after; else W += before + after;
      if (horizontal && !forced && W + pad * 2 > room) return flowchart(source, dir === "RL" ? "BT" : "TD");
      var drawing = svg(W + pad * 2, H + pad * 2, '<g transform="translate(' + (pad + (horizontal ? 0 : before)) + " " + (pad + (horizontal ? before : 0)) + ')">' + out + labels + "</g>", "fc");
      drawing.removeAttribute("aria-hidden"); drawing.setAttribute("role", "img"); drawing.setAttribute("aria-label", "圖：" + order.map(function (id) { return nodes[id].lines.join(" "); }).join("、"));
      return h("figure", { class: "chart" }, W + pad * 2 > room ? h("p", { class: "more" }, "這張圖比畫面寬，可以左右捲動。") : null, h("div", { class: "scroll", tabindex: W + pad * 2 > room ? "0" : null }, drawing));
    } catch (error) { return fail(); }
  }

  // ---------- search: everything the page already holds, not only what is on screen
  var KINDS = ["票", "問題", "決定", "文件", "現況", "回顧", "commit"], BLOCK = "p, li, td, th, h1, h2, h3, h4, h5, h6, blockquote, pre, figcaption, summary, section, tr, div";
  function plain(htmlText) {
    var t = document.createElement("template");
    t.innerHTML = String(htmlText || "").replace(/<br>|<\/(?:p|li|td|th|tr|h\d|blockquote|pre|figcaption|div)>/g, " $&");
    return t.content.textContent.replace(/\s+/g, " ").trim();
  }
  // One entry per thing that can be opened: parts are [label, text], and the label is also where on the page to land.
  function entries(p) {
    if (p.broken) return [];
    if (S.index[p.key] && S.index[p.key].mark === p.mark) return S.index[p.key].list;
    var out = [], base = "/p/" + p.key, put = function (kind, to, title, parts, more) {
      var e = { kind: kind, to: base + to, title: title, parts: parts.filter(function (x) { return x[1]; }) }, k;
      for (k in more) e[k] = more[k];
      e.all = [e.number || "", title].concat(e.parts.map(function (x) { return x[1]; })).join("\n").toLowerCase(); out.push(e);
    };
    ordered(p).forEach(function (t) {
      put("票", "/t/" + t.number, t.title.replace(/`/g, ""), [["", plain(t.lead)], ["你的原話", plain(t.request)], [t.spike ? "怎樣算有答案" : "做完的樣子", plain(t.done)], ["怎麼做", plain(t.approach)],
        ["參考", plain(t.references)], ["要小心", plain(t.risk)], ["卡住", t.blocked ? String(t.blocked) : ""], [t.spike ? "答案的依據" : "驗收的證據", plain(t.evidence)]]
        .concat(t.more.map(function (m) { return [m.name, plain(m.html)]; }), [["原文", t.raw || ""]]), { number: t.number, mark: ticketKind(t), state: stateWord(t) });
    });
    p.decisions.forEach(function (d) {
      if (d.status === "superseded") return;
      var asks = d.by === "agent" && !d.ratified;
      put("決定", "/decisions", d.title.replace(/`/g, ""), [["", d.raw || plain(d.html)]], { number: d.number, at: "decision " + d.number, mark: asks ? "need" : null, state: asks ? "等你追認" : WHO[d.by] || "" });
    });
    [["產品", "/product", p.product], ["架構", "/architecture", p.architecture && p.architecture.html], ["詞彙", "/glossary", p.glossary], ["調查", "/research", p.research],
      ["流程", "/workflow", p.workflow && p.workflow.html], ["變更紀錄", "/changelog", p.changelog]].forEach(function (doc) {
      if (!doc[2]) return;
      var t = document.createElement("template"), part = null, flush = function () { if (part && (part.text || part.head)) put("文件", doc[1], doc[0] + (part.head ? "：" + part.head : ""), [["", part.text]], { child: part.child }); };
      t.innerHTML = doc[2];
      Array.prototype.forEach.call(t.content.children, function (el, i) {
        var head = /^H\d$/.test(el.tagName);
        if (head || !part) { flush(); part = { head: head ? plain(el.innerHTML) : "", text: "", child: i }; }
        if (!head) part.text += (part.text ? " " : "") + plain(el.outerHTML);
      });
      flush();
    });
    if (p.next) put("現況", "", "下一步", [["", plain(p.next)]], { at: "下一步" });
    [["等你決定", p.waiting.map(function (w) { return w.html; })], ["現在可以試", (p["try"] || []).map(function (x) { return x.html; })], ["暫停中", p.paused], ["還沒驗證", p.unverified]].forEach(function (g) {
      g[1].forEach(function (x) { put("現況", "", g[0], [["", plain(x)]], { at: g[0], open: g[0] === "現在可以試" ? p.key + ":try" : null, mark: g[0] === "等你決定" ? "need" : null }); });
    });
    (p.issues || []).forEach(function (i) { put("問題", "", i.title.replace(/`/g, ""), [["", plain(i.html)]], { at: "已知問題", open: p.key + ":issues-" + i.status, state: { open: "未修", fixed: "已修，等你試", closed: "已結案" }[i.status] || "" }); });
    p.phases.forEach(function (ph) { put("現況", "/overview", "階段 " + ph.number + ". " + ph.name, [["", plain(ph.html)]], { at: "做到哪裡" }); });
    p.retros.forEach(function (r) { put("回顧", "/retros", (r.date ? r.date + " " : "") + r.title.replace(/`/g, ""), [["", plain(r.html)]], { at: "retro " + r.name }); });
    p.commits.forEach(function (c) { put("commit", "/c/" + c.sha.slice(0, 12), c.subject, [], { sha: c.sha, state: day(c.time) }); });
    S.index[p.key] = { mark: p.mark, list: out };
    return out;
  }
  function wordsOf(query) { return query.toLowerCase().split(/\s+/).filter(Boolean); }
  // Every word has to appear. A ticket or commit number goes first, then titles, then the text.
  function lookup(projects, query) {
    var words = wordsOf(query), found = [];
    if (!words.length) return found;
    var number = words.length === 1 && /^\d{1,4}$/.test(words[0]) ? Number(words[0]) : null, sha = words.length === 1 && /^[0-9a-f]{7,40}$/.test(words[0]) ? words[0] : null;
    projects.forEach(function (p) {
      entries(p).forEach(function (e) {
        var exact = (number !== null && e.number && Number(e.number) === number) || (sha && e.sha && e.sha.indexOf(sha) === 0), title = e.title.toLowerCase();
        if (!exact && !words.every(function (w) { return e.all.indexOf(w) !== -1; })) return;
        found.push({ p: p, e: e, rank: exact ? 0 : words.every(function (w) { return title.indexOf(w) !== -1; }) ? 1 : 2, i: found.length });
      });
    });
    return found.sort(function (a, b) { return a.rank - b.rank || a.i - b.i; });
  }
  function spans(text, words) {
    var low = text.toLowerCase(), hits = [], out = [];
    words.forEach(function (w) { for (var i = low.indexOf(w); i !== -1; i = low.indexOf(w, i + w.length)) hits.push([i, i + w.length]); });
    hits.sort(function (a, b) { return a[0] - b[0] || b[1] - a[1]; }).forEach(function (x) { var last = out[out.length - 1]; if (last && x[0] <= last[1]) last[1] = Math.max(last[1], x[1]); else out.push(x); });
    return out;
  }
  function lit(text, words) {
    var out = [], last = 0;
    spans(text, words).forEach(function (x) { out.push(text.slice(last, x[0]), h("mark", {}, text.slice(x[0], x[1]))); last = x[1]; });
    return out.concat(text.slice(last));
  }
  // The part of an entry that holds most of the words: what to quote, and where to land.
  function bestPart(e, words) {
    var best = null, most = 0;
    e.parts.forEach(function (x) { var low = x[1].toLowerCase(), n = words.filter(function (w) { return low.indexOf(w) !== -1; }).length; if (n > most) { most = n; best = x; } });
    return best;
  }
  function hitRow(hit, words, everywhere) {
    var e = hit.e, part = bestPart(e, words), quote = null, from;
    if (part) { from = Math.max(0, spans(part[1], words)[0][0] - 24); quote = (from ? "…" : "") + part[1].slice(from, from + 130) + (part[1].length > from + 130 ? "…" : ""); }
    else if (e.parts[0]) quote = e.parts[0][1].slice(0, 130) + (e.parts[0][1].length > 130 ? "…" : "");
    return h("li", {}, h("a", { href: "#" + e.to, class: "hit", on: { click: function (event) {
      if (event.metaKey || event.ctrlKey || event.shiftKey) return;
      event.preventDefault();
      if (e.open) S.open[e.open] = true;
      S.find = { hash: "#" + e.to, words: words, at: e.at || (part && part[0]) || null, child: e.child, landed: false };
      finder.close();
      if (location.hash === S.find.hash) draw(true); else location.hash = S.find.hash;
    } } }, h("span", { class: "hit-head" }, e.mark ? mark(e.mark, 12) : null, e.number ? h("span", { class: "num" }, lit(e.number, words)) : null, h("span", { class: "hit-title" }, lit(e.title, words)),
        h("span", { class: "hit-state" + (e.mark === "need" ? " need" : "") }, [everywhere ? hit.p.name : null, e.state].filter(Boolean).join(" · "))),
      quote ? h("span", { class: "hit-text" }, part && part[0] ? h("span", { class: "hit-part" }, part[0] + "：") : null, lit(quote, words)) : null));
  }
  // The search window lives outside the page: the page is redrawn whenever a project changes, which would cut off typing.
  var finder = (function () {
    var box, input, count, list, scope = [], all = {}, shown = null;
    function results() {
      var query = input.value, words = wordsOf(query);
      if (shown === query) return;
      shown = query; list.textContent = ""; list.scrollTop = 0;
      if (!words.length) { count.textContent = "搜得到票的全部內文、已知問題、決定、各份文件、回顧和最近 150 個 commit 的標題；搜不到代碼和證據檔的內容。幾個詞用空格分開，要全部出現才算。"; return; }
      var found = lookup(scope, query), everywhere = scope.length > 1;
      count.textContent = found.length ? found.length + " 筆" : "沒有找到「" + query.trim() + "」。";
      KINDS.forEach(function (kind) {
        var hits = found.filter(function (x) { return x.e.kind === kind; }), keep = all[kind] ? hits.length : 8;
        if (!hits.length) return;
        add(list, h("section", {}, h("h2", {}, kind, h("span", {}, String(hits.length))), h("ul", {}, hits.slice(0, keep).map(function (x) { return hitRow(x, words, everywhere); })),
          hits.length > keep ? h("button", { type: "button", class: "hit-more", on: { click: function () { var y = list.scrollTop; all[kind] = true; shown = null; results(); list.scrollTop = y; input.focus(); } } }, "其餘 " + (hits.length - keep) + " 筆") : null));
      });
    }
    function build() {
      input = h("input", { type: "search", autocomplete: "off", spellcheck: "false", enterkeyhint: "search", on: {
        input: function (e) { if (!e.isComposing) { all = {}; results(); } }, compositionend: function () { all = {}; results(); } } });
      count = h("p", { class: "find-count", "aria-live": "polite" }); list = h("div", { class: "find-list" });
      box = h("dialog", { class: "find", "aria-label": "搜尋", on: { click: function (e) { if (e.target === box) box.close(); }, keydown: function (e) {
        if (e.isComposing || e.keyCode === 229) return;
        var hits = Array.prototype.slice.call(list.querySelectorAll("a.hit")), at = hits.indexOf(document.activeElement);
        if (e.key === "Enter" && e.target === input && hits[0]) { e.preventDefault(); hits[0].click(); }
        else if (e.key === "ArrowDown" && hits[at + 1]) { e.preventDefault(); hits[at + 1].focus(); }
        else if (e.key === "ArrowUp" && at !== -1) { e.preventDefault(); (hits[at - 1] || input).focus(); }
      } } }, h("div", { class: "find-top" }, input, h("button", { type: "button", class: "find-close", on: { click: function () { box.close(); } } }, "關閉")), count, list);
      document.body.appendChild(box);
    }
    return { open: function () {
      if (!S.data) return;
      if (!box) build();
      var p = route().p, name = p ? "搜尋 " + p.name : "搜尋全部項目";
      scope = p ? [p] : S.data.projects; shown = null; all = {};
      input.setAttribute("placeholder", name); input.setAttribute("aria-label", name);
      if (!box.open) box.showModal();
      results(); input.focus(); input.select();
    }, close: function () { if (box && box.open) box.close(); } };
  })();
  // After a result is opened: tint the words on the page and, the first time, scroll to the part that matched.
  function land(app) {
    var f = S.find, tints = window.CSS && CSS.highlights;
    if (tints) CSS.highlights.delete("found");
    if (!f) return;
    if (f.hash !== location.hash) { S.find = null; return; }
    var content = app.querySelector(".content"), root = content, start = null, ranges = [];
    if (!content) return;
    if (f.at) Array.prototype.forEach.call(content.querySelectorAll("[data-at]"), function (el) { if (root === content && el.getAttribute("data-at") === f.at) root = el; });
    if (f.child !== undefined) start = (content.querySelector(".detail > .md") || content).children[f.child] || null;
    if (!f.landed) for (var el = root; el && el !== app; el = el.parentElement) if (el.tagName === "DETAILS") el.open = true;
    var nodes = [], text = "", last = null, walker = document.createTreeWalker(content, NodeFilter.SHOW_TEXT, null), n;
    while ((n = walker.nextNode())) {
      if (n.parentNode.closest("svg")) continue;
      var block = n.parentNode.closest(BLOCK); if (block !== last) text += "\n"; last = block;
      nodes.push([text.length, n]); text += n.nodeValue;
    }
    var place = function (at, end) { for (var i = nodes.length - 1; i >= 0; i--) if (end ? nodes[i][0] < at : nodes[i][0] <= at) return [nodes[i][1], at - nodes[i][0]]; };
    spans(text, f.words).forEach(function (x) { var a = place(x[0]), b = place(x[1], true), r = document.createRange(); r.setStart(a[0], a[1]); r.setEnd(b[0], b[1]); ranges.push(r); });
    if (tints) { var tint = new Highlight(); ranges.forEach(function (r) { tint.add(r); }); CSS.highlights.set("found", tint); }
    if (f.landed) return;
    f.landed = true;
    var after = function (r) { return !start || start.contains(r.startContainer) || (start.compareDocumentPosition(r.startContainer) & Node.DOCUMENT_POSITION_FOLLOWING); };
    var goal = ranges.filter(function (r) { return root.contains(r.startContainer) && after(r); })[0] || (root !== content || start ? null : ranges[0]) || start || root;
    if (goal !== content) window.scrollTo(0, goal.getBoundingClientRect().top + window.scrollY - 120);
  }

  // ---------- shell
  function themeButton() {
    return h("button", { class: "theme", type: "button", on: { click: function () {
      var root = document.documentElement, next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next); try { localStorage.setItem(THEME_KEY, next); } catch (e) {}
    } } }, "深色 / 淺色");
  }
  function legend() {
    var item = function (k, text) { return h("span", { class: "legend-item" + (k === "need" ? " need" : k === "bad" ? " bad" : "") }, mark(k, 12), text); };
    return h("footer", { class: "legend" }, h("span", { class: "legend-title" }, "圖例"), item("todo", "待辦"), item("doing", "實作中"), item("review", "審查中"), item("done", "完成"),
      item("blocked", "卡住"), item("need", "等你決定"), item("warn", "缺資料或過期"), item("bad", "格式讀不懂"), item("new", "剛更新"));
  }
  function route() {
    var parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
    if (parts[0] !== "p") return { view: "home" };
    var r = { view: parts[2] || "progress", p: project(parts[1]), arg: parts[3] };
    if (parts[2] === "t") r.view = "ticket"; if (parts[2] === "c") r.view = "commit";
    return r.p ? r : { view: "missing" };
  }
  function tabs(r) {
    var p = r.p, on = function (v) { return r.view === v || (v === "progress" && r.view === "ticket") || (v === "graph" && r.view === "commit") ? "page" : null; };
    var tab = function (view, label) { return h("a", { href: "#/p/" + p.key + (view === "progress" ? "" : "/" + view), "aria-current": on(view) }, label); };
    return h("div", { class: "sub" }, h("h1", {}, pname(p)), h("div", { class: "sub-intro", html: p.intro }), h("nav", { class: "tabs", "aria-label": p.name }, tab("progress", "進度"), tab("overview", "總覽"), p.tickets.some(function (t) { return t.feature; }) ? tab("features", "功能") : null, p.product ? tab("product", "產品") : null, tab("architecture", "架構"), p.glossary ? tab("glossary", "詞彙") : null, p.research ? tab("research", "調查") : null, tab("workflow", "流程"),
      tab("decisions", "決定" + (pendingDecisions(p).length ? "（" + pendingDecisions(p).length + "）" : "")), tab("changelog", "變更紀錄"), tab("retros", "回顧"), tab("graph", "commit 圖")));
  }
  // This machine: what is left of it, and the one line every heavy job waits in. All projects share it, so it is not
  // part of any project's data: it is asked for on its own and redrawn in place, without touching the rest of the page.
  function lasted(since) {
    var d = Math.max(0, Date.now() / 1000 - since);
    return d < 90 ? Math.round(d) + " 秒" : d < 5400 ? Math.round(d / 60) + " 分鐘" : (d / 3600).toFixed(1) + " 小時";
  }
  function folderOf(path) { return String(path || "").split("/").filter(Boolean).pop() || ""; }
  function machineBox(home) {
    var m = S.machine, box = h("section", { class: "machine", id: "machine", "aria-label": "這台機器" });
    if (!m) return box;
    var box0 = m.machine || {}, lowDisk = box0.disk_free_gb !== null && box0.disk_free_gb < 10, lowMem = box0.memory_free_percent !== null && box0.memory_free_percent < 15;
    var busy = m.running.length || m.waiting.length;
    if (!home && !busy && !lowDisk && !lowMem) return box;
    var left = [box0.disk_free_gb !== null ? h("span", { class: lowDisk ? "low" : null }, lowDisk ? mark("warn", 12) : null, "磁碟剩 " + Math.round(box0.disk_free_gb) + " GB") : null,
      box0.memory_free_percent !== null ? h("span", { class: lowMem ? "low" : null }, lowMem ? mark("warn", 12) : null, "記憶體可用 " + box0.memory_free_percent + "%") : null];
    var job = function (row, word) { return h("li", {}, h("span", { class: "job-label" }, row.label), h("span", { class: "job-meta" }, (row.cwd ? folderOf(row.cwd) + " · " : "") + word + " " + lasted(row.since))); };
    add(box, [h("h2", {}, "這台機器", h("span", { class: "machine-left" }, left)),
      busy ? null : h("p", { class: "calm" }, "沒有吃資源的工作在跑。"),
      m.running.length ? [h("h3", {}, "正在跑" + (m.slots > 1 ? "（一次放行 " + m.slots + " 個）" : "")), h("ul", { class: "jobs" }, m.running.map(function (row) { return job(row, "跑了"); }))] : null,
      m.waiting.length ? [h("h3", {}, "排隊中，照先後"), h("ol", { class: "jobs" }, m.waiting.map(function (row) { return job(row, "等了"); }))] : null]);
    return box;
  }
  function lookAtMachine() {
    fetch("/api/machine").then(function (r) { return r.ok ? r.json() : null; }).then(function (m) {
      if (!m) return;
      S.machine = m;
      var old = document.getElementById("machine");
      if (old && S.data) old.parentNode.replaceChild(machineBox(route().view === "home"), old);
    }).catch(function () {});
  }
  function page(r) {
    var D = S.data, body, latest = 0;
    D.projects.forEach(function (p) { if (p.commits && p.commits[0]) latest = Math.max(latest, p.commits[0].time); });
    var top = h("header", { class: "board-top" }, link("/", "brand", "項目現況"),
      r.p ? h("span", { class: "top-name" }, r.p.name) : h("span", { class: "top-meta" }, D.projects.length + " 個項目" + (latest ? " · 最後變動 " + ago(latest) : "")),
      D.projects.length ? h("button", { class: "find-open", type: "button", on: { click: function () { finder.open(); } } }, "搜尋", h("kbd", {}, "/")) : null, r.p && D.projects.length > 1 ? switcher(r.p) : null, themeButton());
    if (!D.projects.length) body = h("div", { class: "empty" }, h("h1", {}, "還沒有項目"), h("p", {}, "這裡會列出每一個有 docs/STATUS.md 的 repo。在一個項目裡叫大腦開工，它就會出現在這裡。"));
    else if (r.view === "home") body = [homeList(D.projects), machineBox(true)];
    else if (r.view === "missing") body = h("p", { class: "missing" }, mark("bad", 12), "找不到這個項目，它可能已經不在清單上。");
    else if (r.p.broken) body = h("p", { class: "missing bad" }, mark("bad", 12), "這個項目讀不出來：" + r.p.broken);
    else if (r.view === "ticket") body = ticketPage(r.p, ticket(r.p, r.arg));
    else if (r.view === "commit") body = commitPage(r.p, commitOf(r.p, r.arg), r.arg);
    else if (r.view === "graph") body = graphView(r.p);
    else if (r.view === "decisions") body = decisionsPage(r.p);
    else if (r.view === "changelog") body = docPage(r.p.changelog, "還沒有變更紀錄。");
    else if (r.view === "features") body = featuresPage(r.p);
    else if (r.view === "product") body = docPage(r.p.product, "這個項目沒有產品說明（PRODUCT.md）。");
    else if (r.view === "overview") body = overviewPage(r.p);
    else if (r.view === "glossary") body = docPage(r.p.glossary, "這個項目沒有詞彙表（GLOSSARY.md）。");
    else if (r.view === "research") body = docPage(r.p.research, "這個項目沒有調查紀錄（docs/RESEARCH.md）。");
    else if (r.view === "workflow") body = workflowPage(r.p);
    else if (r.view === "retros") body = retrosPage(r.p);
    else if (r.view === "architecture") body = architecturePage(r.p);
    else body = [h("div", { class: "now-grid" }, h("div", {}, needRows([r.p]), issueRows(r.p), tryRows(r.p)), nextBox(r.p)), changesBlock(r.p), board(r.p), workRows(r.p), backupNote(r.p), machineBox(false),
      r.p.paused.length ? h("table", { class: "board plain", "data-at": "暫停中" }, h("caption", {}, "暫停中的事"), h("tbody", {}, r.p.paused.map(function (u) { return h("tr", {}, h("td", { html: u })); }))) : null,
      r.p.unverified.length ? h("table", { class: "board plain", "data-at": "還沒驗證" }, h("caption", {}, "還沒驗證的事"), h("tbody", {}, r.p.unverified.map(function (u) { return h("tr", {}, h("td", { class: "c-mark" }, mark("warn", 12)), h("td", { html: u })); }))) : null, problems(r.p)];
    return [top, S.error ? h("p", { class: "offline", role: "alert" }, mark("bad", 12), S.error) : null,
      h("main", {}, r.p && !r.p.broken && r.view !== "missing" ? tabs(r) : null, h("div", { class: "content view-" + r.view }, body), r.p ? legend() : null)];
  }
  var lastRoute = null;
  function draw(keepScroll) {
    if (!S.data) return;
    var app = document.getElementById("app"), y = window.scrollY, same = lastRoute === location.hash;
    var openDetails = same ? Array.prototype.map.call(app.querySelectorAll("details"), function (d) { return d.open; }) : null;
    var openFiles = same ? Array.prototype.map.call(app.querySelectorAll(".file-diff"), function (d) { return !d.hasAttribute("hidden"); }) : null;
    app.textContent = ""; add(app, page(route())); hideTip(); hints(app, route());
    var p = route().p;
    // The project comes first: with several tabs open the browser cuts the end off.
    document.title = p ? p.name + (p.folder ? "（" + p.folder + "）" : "") + " · 項目現況" : "項目現況";
    if (openDetails) Array.prototype.forEach.call(app.querySelectorAll("details"), function (d, i) { if (openDetails[i]) d.open = true; });
    if (openFiles && openFiles.some(Boolean)) setTimeout(function () { Array.prototype.forEach.call(app.querySelectorAll("button.file"), function (b, i) { if (openFiles[i]) b.click(); }); }, 60);
    window.scrollTo(0, same || keepScroll ? y : 0); lastRoute = location.hash;
    land(app);
  }
  var etag = null;
  // The first request takes what the server read last, so the page has something to show at once; the next one, right after, brings it up to date.
  // Each request waits for the one before it: reading many projects can take longer than the pause between two.
  function poll() {
    var first = !S.data;
    fetch(first ? "/api/state?last=1" : "/api/state", { headers: etag ? { "If-None-Match": etag } : {} }).then(function (r) {
      var wasDown = !!S.error; S.error = null;
      if (r.status === 304) { if (wasDown) draw(true); return null; }
      if (!r.ok) throw new Error("bad status");
      etag = r.headers.get("ETag"); return r.json();
    }).then(function (data) { if (data) { receive(data); S.commits = {}; draw(true); } }).catch(function () {
      var news = !S.error; S.error = "連不上 dashboard 的伺服器，畫面停在上一次讀到的內容。請大腦重新啟動它。";
      if (news && S.data) draw(true); else if (!S.data) document.getElementById("app").textContent = S.error;
    }).finally(function () { setTimeout(poll, first && S.data ? 0 : 4000); });
    lookAtMachine();
  }
  try { var saved = localStorage.getItem(THEME_KEY); if (saved) document.documentElement.setAttribute("data-theme", saved); } catch (e) {}
  window.addEventListener("hashchange", function () { draw(false); });
  document.addEventListener("click", function (e) {
    var open = document.querySelector("details.switch[open]");
    if (open && !open.contains(e.target)) open.removeAttribute("open");
    var term = e.target.closest ? e.target.closest(".term") : null, t = tip();
    if (term) { if (t && !t.hidden && t.getAttribute("data-pinned") && t.getAttribute("data-for") === term.getAttribute("data-term")) hideTip(); else showTip(term, true); }
    else if (t && !t.contains(e.target)) hideTip();
  });
  document.addEventListener("mouseover", function (e) { var term = e.target.closest ? e.target.closest(".term") : null, t = tip(); if (term && !(t && !t.hidden && t.getAttribute("data-pinned"))) showTip(term, false); });
  document.addEventListener("mouseout", function (e) { var t = tip(); if (e.target.closest && e.target.closest(".term") && t && !t.getAttribute("data-pinned")) hideTip(); });
  document.addEventListener("focusin", function (e) { if (e.target.classList && e.target.classList.contains("term")) showTip(e.target, false); });
  document.addEventListener("focusout", function (e) { var t = tip(); if (e.target.classList && e.target.classList.contains("term") && t && !t.getAttribute("data-pinned")) hideTip(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") hideTip();
    if (e.key === "/" && !e.metaKey && !e.ctrlKey && !e.altKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) { e.preventDefault(); finder.open(); } });
  var resizing = null;
  window.addEventListener("resize", function () { clearTimeout(resizing); resizing = setTimeout(function () { if (route().view === "architecture" || route().view === "workflow" || route().view === "overview") draw(true); }, 200); });
  poll();
})();
