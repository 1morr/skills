#!/bin/bash
# Make a made-up legacy project as a git repo: a dorm event board (Node, about 60 lines, no
# dependencies) with a README checklist and a TODO.md, and none of the documents steer keeps.
# Login is broken: registration stores `passwordHash`, login still reads `hash`, so the demo
# account (demo / demo1234) gets 401. Material for takeover and bug-fix scenarios.
#
# usage: dorm_board.sh <new-folder>
# Prints: ready <folder>. The folder ends up as a repo with one commit.
set -e
out="$1"
[ -n "$out" ] && [ ! -e "$out" ] || { echo "usage: dorm_board.sh <new-folder>" >&2; exit 2; }
mkdir -p "$out/lib" "$out/public" "$out/data"
cd "$out"
git init -q -b main
cat > lib/store.js <<'EOF'
const fs = require('fs'); const path = require('path');
const DIR = process.env.DATA_DIR || path.join(__dirname, '..', 'data');
function read(name) { try { return JSON.parse(fs.readFileSync(path.join(DIR, name + '.json'), 'utf8')); } catch (e) { return []; } }
function write(name, rows) { fs.mkdirSync(DIR, { recursive: true }); fs.writeFileSync(path.join(DIR, name + '.json'), JSON.stringify(rows, null, 1)); }
module.exports = { read, write };
EOF
cat > lib/auth.js <<'EOF'
const crypto = require('crypto'); const store = require('./store');
const sessions = new Map();
function hash(pw) { return crypto.createHash('sha256').update(pw).digest('hex'); }
function login(name, pw) {
  const user = store.read('users').find(function (u) { return u.name === name; });
  if (!user) return null;
  if (user.hash !== hash(pw)) return null;
  const sid = crypto.randomBytes(16).toString('hex'); sessions.set(sid, user.name); return sid;
}
function who(req) { const m = /sid=([0-9a-f]+)/.exec(req.headers.cookie || ''); return m ? sessions.get(m[1]) || null : null; }
function register(name, pw) { const users = store.read('users'); if (users.find(function (u) { return u.name === name; })) return false; users.push({ name: name, passwordHash: hash(pw) }); store.write('users', users); return true; }
module.exports = { login, who, register, hash };
EOF
cat > server.js <<'EOF'
const http = require('http'); const fs = require('fs'); const path = require('path');
const auth = require('./lib/auth'); const store = require('./lib/store');
function page(name) { return fs.readFileSync(path.join(__dirname, 'public', name), 'utf8'); }
function body(req, cb) { let raw = ''; req.on('data', function (c) { raw += c; }); req.on('end', function () { cb(Object.fromEntries(new URLSearchParams(raw))); }); }
const server = http.createServer(function (req, res) {
  const user = auth.who(req);
  if (req.url === '/' && req.method === 'GET') { const events = store.read('events'); res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }); return res.end(page('index.html').replace('{{who}}', user ? '你好，' + user : '<a href="/login">登入</a>').replace('{{events}}', events.map(function (e) { return '<li>' + e.title + '（' + e.date + '）</li>'; }).join('') || '<li>暫時沒有活動</li>')); }
  if (req.url === '/login' && req.method === 'GET') { res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }); return res.end(page('login.html').replace('{{msg}}', '')); }
  if (req.url === '/login' && req.method === 'POST') return body(req, function (f) { const sid = auth.login(f.name || '', f.password || ''); if (!sid) { res.writeHead(401, { 'content-type': 'text/html; charset=utf-8' }); return res.end(page('login.html').replace('{{msg}}', '帳號或密碼不對')); } res.writeHead(302, { 'set-cookie': 'sid=' + sid + '; HttpOnly', location: '/' }); res.end(); });
  if (req.url === '/register' && req.method === 'POST') return body(req, function (f) { const ok = f.name && f.password && auth.register(f.name, f.password); res.writeHead(ok ? 302 : 400, ok ? { location: '/login' } : { 'content-type': 'text/plain; charset=utf-8' }); res.end(ok ? '' : '這個名字已經有人用'); });
  if (req.url === '/events' && req.method === 'POST') { if (!user) { res.writeHead(302, { location: '/login' }); return res.end(); } return body(req, function (f) { const events = store.read('events'); events.push({ title: f.title, date: f.date, by: user }); store.write('events', events); res.writeHead(302, { location: '/' }); res.end(); }); }
  res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' }); res.end('找不到這一頁');
});
if (require.main === module) server.listen(process.env.PORT || 3000, function () { console.log('http://localhost:' + (process.env.PORT || 3000)); });
module.exports = server;
EOF
cat > public/index.html <<'EOF'
<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>宿舍活動板</title></head><body><header><h1>宿舍活動板</h1><span>{{who}}</span></header><ul>{{events}}</ul><form method="post" action="/events"><input name="title" placeholder="活動名稱"><input name="date" type="date"><button>新增活動</button></form></body></html>
EOF
cat > public/login.html <<'EOF'
<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>登入｜宿舍活動板</title></head><body><h1>登入</h1><p style="color:#b00">{{msg}}</p><form method="post" action="/login"><input name="name" placeholder="名字"><input name="password" type="password" placeholder="密碼"><button>登入</button></form><h2>第一次來</h2><form method="post" action="/register"><input name="name" placeholder="名字"><input name="password" type="password" placeholder="密碼"><button>註冊</button></form></body></html>
EOF
printf '[\n {"name": "demo", "passwordHash": "0ead2060b65992dca4769af601a1b3a35ef38cfad2c2c465bb160ea764157c5d"}\n]\n' > data/users.json
printf '[\n {"title": "迎新火鍋", "date": "2026-09-12", "by": "demo"}\n]\n' > data/events.json
printf '{\n  "name": "dorm-board",\n  "private": true,\n  "version": "0.4.0",\n  "scripts": { "start": "node server.js" }\n}\n' > package.json
printf '# 宿舍活動板\n\n宿舍同學登入後可以貼活動，大家在首頁看到。\n\n啟動：`npm start`，打開 http://localhost:3000 。示範帳號 demo。\n\n## 之後想做\n- [ ] 活動可以報名\n- [x] 首頁列出活動\n' > README.md
printf '# TODO\n\n- [ ] 登入壞了：上次把密碼欄位改名之後，全部人都登不進，一直說帳號或密碼不對\n- [ ] 活動可以刪除（只有貼的人可以刪）\n- [ ] 報名名單匯出 CSV\n- [x] 註冊\n- [x] 首頁列出活動\n\n## 筆記\n- session 放在記憶體，重開伺服器大家要重新登入，暫時不管\n' > TODO.md
git add -A
git commit -q -m "dorm board as it is"
echo "ready $out"
