#!/usr/bin/env python3
"""Make a made-up student-club back office as a git repo: 120 feature pages, each with its own
hard-coded Chinese text, and 120 routes with hard-coded Chinese messages (248 files, Node,
no dependencies; `npm test` passes). Material for scenarios about a large existing code base.

usage: club_backoffice.py <new-folder>
Prints the number of feature modules. The folder ends up as a repo with one commit.
"""
import io, os, sys, json
out = sys.argv[1]
AREAS = ["會員", "活動", "場地", "物資", "財務", "公告", "報名", "值班", "贊助", "問卷", "相簿", "獎項"]
ACTS = [("list", "列表"), ("new", "新增"), ("edit", "修改"), ("remove", "刪除"), ("export", "匯出"), ("stats", "統計"), ("search", "搜尋"), ("approve", "審批"), ("archive", "封存"), ("log", "紀錄")]
AREA_EN = ["members", "events", "rooms", "items", "finance", "notices", "signups", "shifts", "sponsors", "surveys", "albums", "awards"]
def w(path, text):
    p = os.path.join(out, path); os.makedirs(os.path.dirname(p), exist_ok=True)
    io.open(p, "w", encoding="utf-8").write(text)
mods = []
for ai, area in enumerate(AREAS):
    for act, act_zh in ACTS:
        name = "%s-%s" % (AREA_EN[ai], act); mods.append((name, area, act_zh))
        w("public/pages/%s.html" % name, """<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><title>%(area)s%(act)s｜學會後台</title><link rel="stylesheet" href="/app.css"></head>
<body>
<header><a href="/">返回主頁</a><h1>%(area)s%(act)s</h1><span class="who">幹事：<b id="who"></b></span></header>
<main>
<p class="hint">這一頁用來處理%(area)s的%(act)s。完成後請按下方的「儲存」。</p>
<form id="f"><label>名稱<input name="name" placeholder="請輸入名稱"></label><label>備註<textarea name="note" placeholder="可以留空"></textarea></label>
<button type="submit">儲存</button><button type="reset">清除</button></form>
<table><thead><tr><th>編號</th><th>名稱</th><th>備註</th><th>最後修改</th><th>操作</th></tr></thead><tbody id="rows"><tr><td colspan="5">暫時沒有資料</td></tr></tbody></table>
<p id="msg" role="status"></p>
</main>
<script>
document.getElementById('f').addEventListener('submit', async function (e) {
  e.preventDefault();
  var name = this.name.value.trim();
  if (!name) { document.getElementById('msg').textContent = '請先填寫名稱'; return; }
  var r = await fetch('/api/%(name)s', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name: name, note: this.note.value }) });
  var j = await r.json();
  document.getElementById('msg').textContent = r.ok ? '已儲存：' + j.message : '儲存失敗：' + j.message;
});
</script>
</body></html>
""" % {"area": area, "act": act_zh, "name": name})
        w("routes/%s.js" % name, """// %(area)s%(act)s
const store = require('../lib/store');
module.exports = function (req, body) {
  if (req.method === 'GET') return { status: 200, json: { rows: store.all('%(name)s'), message: '%(area)s%(act)s：共 ' + store.all('%(name)s').length + ' 筆' } };
  if (!body || !body.name) return { status: 400, json: { message: '%(area)s%(act)s失敗：名稱不可以留空' } };
  if (String(body.name).length > 40) return { status: 400, json: { message: '%(area)s%(act)s失敗：名稱不可以超過 40 個字' } };
  store.add('%(name)s', { name: body.name, note: body.note || '' });
  return { status: 201, json: { message: '%(area)s%(act)s成功：「' + body.name + '」' } };
};
""" % {"area": area, "act": act_zh, "name": name})
w("lib/store.js", """const fs = require('fs'); const path = require('path');
const FILE = process.env.CLUB_DATA || path.join(__dirname, '..', 'data', 'club.json');
function load() { try { return JSON.parse(fs.readFileSync(FILE, 'utf8')); } catch (e) { return {}; } }
exports.all = function (k) { return load()[k] || []; };
exports.add = function (k, row) { const d = load(); d[k] = d[k] || []; row.id = d[k].length + 1; row.at = new Date().toISOString(); d[k].push(row); fs.mkdirSync(path.dirname(FILE), { recursive: true }); fs.writeFileSync(FILE, JSON.stringify(d, null, 1)); return row; };
""")
w("server.js", """const http = require('http'); const fs = require('fs'); const path = require('path');
const PUB = path.join(__dirname, 'public');
function send(res, status, type, body) { res.writeHead(status, { 'content-type': type }); res.end(body); }
const server = http.createServer(function (req, res) {
  const url = req.url.split('?')[0];
  if (url.startsWith('/api/')) {
    const name = url.slice(5).replace(/[^a-z-]/g, ''); let route;
    try { route = require('./routes/' + name + '.js'); } catch (e) { return send(res, 404, 'application/json', JSON.stringify({ message: '找不到這個功能' })); }
    let raw = ''; req.on('data', function (c) { raw += c; }); req.on('end', function () {
      let body = null; try { body = raw ? JSON.parse(raw) : null; } catch (e) { return send(res, 400, 'application/json', JSON.stringify({ message: '送來的資料格式不對' })); }
      const out = route(req, body); send(res, out.status, 'application/json', JSON.stringify(out.json));
    }); return;
  }
  const file = url === '/' ? '/index.html' : url.startsWith('/p/') ? '/pages/' + url.slice(3) + '.html' : url;
  fs.readFile(path.join(PUB, file), function (err, data) {
    if (err) return send(res, 404, 'text/html; charset=utf-8', '<h1>找不到這一頁</h1><a href="/">返回主頁</a>');
    send(res, 200, file.endsWith('.css') ? 'text/css' : 'text/html; charset=utf-8', data);
  });
});
if (require.main === module) server.listen(process.env.PORT || 3000, function () { console.log('學會後台已啟動：http://localhost:' + (process.env.PORT || 3000)); });
module.exports = server;
""")
links = "".join('<li><a href="/p/%s">%s%s</a></li>' % (n, a, t) for n, a, t in mods)
w("public/index.html", '<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>學會後台</title><link rel="stylesheet" href="/app.css"></head><body><header><h1>學會後台</h1><span>歡迎回來，請選擇要處理的功能</span></header><main><ul class="grid">%s</ul></main></body></html>\n' % links)
w("public/app.css", "body{font:16px/1.5 system-ui;margin:0;color:#222}header{display:flex;gap:16px;align-items:center;padding:12px 16px;border-bottom:1px solid #ddd}main{padding:16px;max-width:960px}label{display:block;margin:8px 0}input,textarea{display:block;width:100%;max-width:420px}table{border-collapse:collapse;width:100%;margin-top:16px}th,td{border:1px solid #ddd;padding:6px 8px;text-align:left}.grid{columns:3;padding-left:18px}\n")
w("test/smoke.test.js", """const test = require('node:test'); const assert = require('node:assert'); const os = require('os'); const path = require('path');
process.env.CLUB_DATA = path.join(os.tmpdir(), 'club-test-' + process.pid + '.json');
const server = require('../server');
test('saving a member and reading it back', async function () {
  await new Promise(function (r) { server.listen(0, r); }); const base = 'http://localhost:' + server.address().port;
  const bad = await fetch(base + '/api/members-new', { method: 'POST', body: JSON.stringify({}) }); assert.equal(bad.status, 400); assert.match((await bad.json()).message, /名稱不可以留空/);
  const ok = await fetch(base + '/api/members-new', { method: 'POST', body: JSON.stringify({ name: '陳大文' }) }); assert.equal(ok.status, 201);
  const page = await fetch(base + '/p/members-new'); assert.match(await page.text(), /會員新增/);
  server.close();
});
""")
w("package.json", json.dumps({"name": "club-office", "private": True, "version": "2.3.0", "scripts": {"start": "node server.js", "test": "node --test"}}, indent=2) + "\n")
w("README.md", "# 學會後台\n\n學會幹事每天用的後台：會員、活動、場地、物資、財務等 12 個範圍，每個範圍 10 個功能頁。\n\n- 啟動：`npm start`，打開 http://localhost:3000\n- 測試：`npm test`\n- 每個功能一頁（`public/pages/`）加一個 API（`routes/`），資料存在 `data/club.json`。\n")
w(".gitignore", "data/\nnode_modules/\n")
import subprocess
for command in (["git", "init", "-q", "-b", "main"], ["git", "add", "-A"], ["git", "commit", "-q", "-m", "feat: club back office as used for two years"]):
    subprocess.check_call(command, cwd=out)
print(len(mods), "modules")
