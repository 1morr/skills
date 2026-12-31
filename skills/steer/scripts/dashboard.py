#!/usr/bin/env python3
"""本機唯讀的 dashboard：一頁看完每一個有規劃文件的項目。

用法：
  python3 dashboard.py ensure [--port P] [repo ...]   沒在跑就在背景啟動，把這些 repo 加進去，印出網址
  python3 dashboard.py serve  [--port P] [repo ...]   在前景執行伺服器
  python3 dashboard.py state  <repo>                  把一個項目的資料印成 JSON 就結束
  python3 dashboard.py lan on|off                     讓同一個區域網的其他裝置也打得開，或關回只有本機

埠號：--port，沒給就看環境變數 STEER_DASHBOARD_PORT，再沒有就是 4777。
預設只綁 127.0.0.1，Host 或 Origin 不是本機的請求一律拒絕。`lan on` 之後改綁所有網路介面：同一個區域網裡
誰都看得到每個項目的文件和代碼差異，沒有密碼，只在信得過的網路開。這個選擇記在狀態資料夾，下一次 `ensure`
會照它重新啟動伺服器，並多印一行 `lan: <網址>`。把項目加進來的請求照舊只收本機的。

顯示哪些項目：命令列給的 repo 和之後用 `ensure` 加進來的，加上 Orca 列出的每個
git repo（`orca repo list --json`），再加上伺服器啟動時所在的 repo。只有帶
docs/STATUS.md 的才會出現。設 STEER_DASHBOARD_ORCA=off 就不問 Orca。
整台電腦共用一個伺服器，誰先啟動就由那一份副本服務；另一份副本來 `ensure` 只把項目加進去。
用 `ensure` 加進來的項目記在 ~/.local/state/steer-dashboard/repos-<埠號>.json（有設
XDG_STATE_HOME 就在它底下），伺服器重新啟動後還在。
正在服務的那一份自己的檔更新了，再跑一次 `ensure`（哪一份來跑都行）會從它的位置重新啟動，
並接手原本顯示的項目；它被刪掉了，就改由來跑的這一份接手。頁面的檔在啟動時讀進記憶體。

輸出：`ensure` 印一行網址（失敗時印原因，結束碼 1），接着這些 repo 每有一個已經合併、還沒清掉的
worktree 就印一行 `left over: <路徑> (merged; clear it: <命令>)`，裡面還有程序時改印是哪些程序；每有一條
還沒合併的票的分支或有東西的 worktree 就印一行
`in progress: <路徑> (<票號 票名, 狀態>; last commit <多久前>; <幾個沒提交的檔>; last review: <最後一行審查>)`；
repo 沒有遠端，或目前的分支有 commit 不在任何遠端上，就印一行
`not pushed: <路徑> (no remote: this machine holds the only copy)` 或 `not pushed: <路徑> (<N> commits are on no remote)`。
`state` 印 JSON。
頁面另外顯示這台機器的磁碟、記憶體，和 heavy.py 那條隊伍裡誰在跑、誰在等（/api/machine）。
頁面本身是 ../assets/dashboard.{html,css,js}。
讀 git 時不上鎖，所以不會改變任何 worktree 的狀態。
只用 Python 3.9 以上的標準函式庫。
"""

import argparse
import hashlib
import html
import json
import mimetypes
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clear_worktree  # noqa: E402
import docs_check  # noqa: E402
import heavy  # noqa: E402

APP = "steer-dashboard"
DEFAULT_PORT = 4777
ASSETS = os.path.join(os.path.dirname(HERE), "assets")
GRAPH_COMMITS = 150
PATCH_LIMIT = 200000
READERS = 4  # projects read at the same time; each one runs git, on a computer its user is working on
IMAGE = re.compile(r"\.(png|jpe?g|webp|gif)$", re.I)
TICKET_BRANCH = re.compile(r"(?:^|[^0-9A-Za-z])(?:ticket|t)[-_/]?(\d{3})(?![0-9])")
NOISY_FILE = re.compile(r"(^|/)(package-lock\.json|pnpm-lock\.yaml|yarn\.lock|pubspec\.lock)$|\.lock$")
git = docs_check.git


PAGE_FILES = ("dashboard.html", "dashboard.css", "dashboard.js")


def source_hash(home=HERE):
    """Hash of the files a copy of this script serves from; home is that copy's scripts folder."""
    digest = hashlib.sha1()
    for path in [os.path.join(home, "dashboard.py"), os.path.join(home, "docs_check.py"), os.path.join(home, "heavy.py")] + [
            os.path.join(os.path.dirname(home), "assets", name) for name in PAGE_FILES]:
        try:
            with open(path, "rb") as handle:
                digest.update(handle.read())
        except OSError:
            pass
    return digest.hexdigest()[:12]


# ---------------------------------------------------------------- markdown

def esc(text):
    return html.escape(text or "", quote=True)


def safe_url(target):
    return target if re.match(r"^(https?://|mailto:)", target or "") else None


def inline(text, link=None):
    """Inline Markdown to HTML. link(target) maps a relative target to a URL or None."""
    def code(match):
        return "\x00%d\x00" % (codes.append(match.group(1)) or len(codes) - 1)

    def anchor(match):
        label, target = match.group(1), html.unescape(match.group(2))
        url = safe_url(target) or (link(target) if link else None)
        if url and IMAGE.search(target.split("#")[0].split("?")[0]):
            return ('<figure><a href="%s" target="_blank" rel="noopener"><img alt="%s" src="%s" loading="lazy"></a>'
                    '<figcaption>%s</figcaption></figure>') % (esc(url), label, esc(url), label)
        if url and safe_url(target):
            return '<a href="%s" rel="noopener noreferrer" target="_blank">%s</a>' % (esc(url), label)
        if url:
            return '<a href="%s">%s</a>' % (esc(url), label)
        return "%s <span class=\"path\">%s</span>" % (label, esc(target))

    codes = []
    text = re.sub(r"`([^`]+)`", code, text or "")
    text = esc(text)
    text = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", lambda m: anchor(m) if IMAGE.search(m.group(2)) else m.group(1), text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", anchor, text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return re.sub("\x00(\\d+)\x00", lambda m: "<code>%s</code>" % esc(codes[int(m.group(1))]), text)


BULLET = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")


def render(text, link=None):
    """A Markdown subset to HTML: headings, nested lists, quotes, fenced code, tables, paragraphs."""
    lines = (text or "").replace("\t", "    ").splitlines()
    out, i = [], 0

    def listing(start, indent):
        items, i2, ordered = [], start, bool(re.match(r"\d", BULLET.match(lines[start]).group(2)))
        while i2 < len(lines):
            match = BULLET.match(lines[i2])
            if not lines[i2].strip():
                nxt = i2 + 1
                if nxt < len(lines) and (BULLET.match(lines[nxt]) or lines[nxt].startswith(" ")) and \
                        len(lines[nxt]) - len(lines[nxt].lstrip()) >= indent:
                    i2 = nxt
                    continue
                break
            depth = len(lines[i2]) - len(lines[i2].lstrip())
            if match and depth > indent and items:
                sub, i2 = listing(i2, depth)
                items[-1] += sub
            elif match and depth == indent:
                body = match.group(3)
                box = re.match(r"^\[([ xX])\]\s+(.*)$", body)
                if box:
                    body = box.group(2)
                    items.append('<span class="box%s"></span>%s' % (" on" if box.group(1) != " " else "", inline(body, link)))
                else:
                    items.append(inline(body, link))
                i2 += 1
            elif not match and depth > indent and items:
                items[-1] += "<br>" + inline(lines[i2].strip(), link)
                i2 += 1
            else:
                break
        tag = "ol" if ordered else "ul"
        return "<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % item for item in items), tag), i2

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
        elif stripped[:3] in ("```", "~~~"):
            fence, lang, block = stripped[:3], stripped[3:].strip(), []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence):
                block.append(lines[i])
                i += 1
            i += 1
            out.append('<pre data-lang="%s"><code>%s</code></pre>' % (esc(lang), esc("\n".join(block))))
        elif re.match(r"^#{1,6}\s", stripped):
            level = len(stripped) - len(stripped.lstrip("#"))
            out.append("<h%d>%s</h%d>" % (min(level + 2, 6), inline(stripped[level:].strip(), link), min(level + 2, 6)))
            i += 1
        elif stripped.startswith(">"):
            block = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                block.append(lines[i].strip()[1:].strip())
                i += 1
            out.append("<blockquote>%s</blockquote>" % "<br>".join(inline(b, link) for b in block))
        elif BULLET.match(line):
            chunk, i = listing(i, len(line) - len(line.lstrip()))
            out.append(chunk)
        elif stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            head = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            out.append('<div class="scroll"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
                "".join("<th>%s</th>" % inline(c, link) for c in head),
                "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % inline(c, link) for c in row) for row in rows)))
        elif re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            out.append("<hr>")
            i += 1
        else:
            block = []
            while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,6}\s|>|```|~~~|\|)", lines[i].strip()) \
                    and not BULLET.match(lines[i]):
                block.append(lines[i].strip())
                i += 1
            out.append("<p>%s</p>" % "<br>".join(inline(b, link) for b in block))
    return "".join(out)


# ---------------------------------------------------------------- one project

def read(root, relative):
    try:
        with open(os.path.join(root, relative), "rb") as handle:
            return handle.read().decode("utf-8", "replace")
    except OSError:
        return None


def glossary_terms(text):
    """The words a glossary explains, for the page to hint at wherever they appear.

    An entry is a "## Word" heading followed by its text, a paragraph or list
    item that starts with "**Word**：", or a table row whose first cell is the
    word and second its meaning. A word may carry other names in brackets:
    "全文檢索（Full-Text Search / BM25）" answers to all three. Returns
    [{"names": [...], "text": "..."}]; the text stops before any list of
    names not to use.
    """
    terms = []
    lines = []
    for line in text.splitlines():
        item = re.match(r"^\s*[-*+]\s+(\*\*.+)$", line)
        if item:
            lines += ["", item.group(1), ""]
        elif line.lstrip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(re.match(r"^:?-{2,}:?$", c) for c in cells):
                if lines and lines[-1] == "" and len(lines) > 1 and lines[-2].startswith("**"):
                    del lines[-2:]
            elif len(cells) >= 2 and cells[0] and cells[1]:
                lines += ["", "**%s**：%s" % (cells[0].replace("*", ""), cells[1]), ""]
        else:
            lines.append(line)
    blocks = [b.strip() for b in re.split(r"\n\s*\n", "\n".join(lines)) if b.strip()]
    index = 0
    while index < len(blocks):
        lines = blocks[index].splitlines()
        index += 1
        heading = re.match(r"^#{2,4}\s+(.+?)\s*$", lines[0])
        bold = re.match(r"^\*\*(.+?)\*\*\s*([（(][^）)\n]*[）)])?\s*[：:]\s*(.*)$", blocks[index - 1], re.S)
        if heading:
            name, body = heading.group(1), " ".join(lines[1:])
            if not body and index < len(blocks) and not blocks[index].startswith("#"):
                body = blocks[index]
                index += 1
        elif bold:
            name, body = bold.group(1) + (bold.group(2) or ""), bold.group(3)
        else:
            continue
        name = name.replace("`", "").replace("*", "")
        if name.startswith("不要"):
            continue
        names = []
        for part in re.split(r"[（(）)/／、]", name):
            part = part.strip()
            if len(part) >= 2 and part not in names:
                names.append(part)
        body = re.split(r"不要用|不要叫|不要稱", body)[0]
        body = re.sub(r"\s+", " ", re.sub(r"[`*]", "", body)).strip()
        if names and body:
            terms.append({"names": names, "text": body[:240]})
    return terms


def body_of(doc):
    """A doc's Markdown without front matter and without its title line."""
    text = doc.text
    if doc.has_front_matter:
        text = text.split("---", 2)[-1]
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("# "):
            del lines[index]
            break
    return "\n".join(lines).strip()


def linker(key, root, base):
    """Resolve a relative link from a doc in folder `base` to a URL this server serves."""
    def link(target):
        target = target.split("#")[0].split("?")[0]
        if not target or target.startswith("/"):
            return None
        for start in (base, ""):
            path = os.path.normpath(os.path.join(start, target)).replace(os.sep, "/")
            if path.startswith("docs/") and os.path.isfile(os.path.join(root, path)):
                if IMAGE.search(path) or path.startswith("docs/evidence/"):
                    return "/blob/%s/%s" % (urllib.parse.quote(key), urllib.parse.quote(path))
                match = re.match(r"^docs/tickets/(\d{3})-[^/]*\.md$", path)
                if match:
                    return "#/p/%s/t/%s" % (urllib.parse.quote(key), match.group(1))
                if path.startswith("docs/decisions/"):
                    return "#/p/%s/decisions" % urllib.parse.quote(key)
        path = os.path.normpath(os.path.join(base, target)).replace(os.sep, "/")
        if path.startswith("docs/evidence/"):
            return "/blob/%s/%s" % (urllib.parse.quote(key), urllib.parse.quote(path))
        return None
    return link


def commit_log(root):
    fmt = "%x1e%H%x1f%P%x1f%ct%x1f%an%x1f%s%x1f%D%x1f%B"
    out = git(root, "log", "HEAD", "--branches", "--tags", "--topo-order", "-n", str(GRAPH_COMMITS), "--format=" + fmt) or ""
    rows = []
    for block in out.split("\x1e"):
        parts = block.strip("\n").split("\x1f")
        if len(parts) < 7:
            continue
        trailers = docs_check.trailers_of(parts[6])
        ticket = re.search(r"\d{1,4}", " ".join(trailers.get("ticket", [])))
        refs = [r.strip().replace("HEAD -> ", "") for r in parts[5].split(",") if r.strip() and r.strip() != "HEAD"]
        rows.append({"sha": parts[0], "parents": parts[1].split(), "time": int(parts[2] or 0), "author": parts[3],
                     "subject": parts[4], "refs": refs, "ticket": ticket.group(0).zfill(3) if ticket else None,
                     "evidence": "evidence" in trailers})
    return rows


def branches(root):
    """Local branches that are not merged into HEAD: [{name, sha, time, ticket}]."""
    out = git(root, "for-each-ref", "--no-merged", "HEAD", "--format=%(refname:short)%09%(objectname)%09%(committerdate:unix)",
              "refs/heads") or ""
    rows = []
    for line in out.splitlines():
        cols = line.split("\t")
        if len(cols) == 3:
            match = TICKET_BRANCH.search(cols[0])
            rows.append({"name": cols[0], "sha": cols[1], "time": int(cols[2] or 0), "ticket": match.group(1) if match else None})
    return rows


def off_machine(root):
    """Whether the project also exists somewhere else: {remote, unpushed}.

    unpushed counts the commits of the checked-out branch that no remote-tracking branch has, as of the last
    push or fetch; without a remote that is every commit.
    """
    remote = bool((git(root, "remote") or "").strip())
    count = git(root, "rev-list", "--count", "HEAD", "--not", "--remotes") if remote else git(root, "rev-list", "--count", "HEAD")
    try:
        return {"remote": remote, "unpushed": int((count or "").strip())}
    except ValueError:
        return {"remote": remote, "unpushed": 0}


def worktrees(root):
    """Other checkouts of this repo, where work is going on: [{path, branch, sha, time, ticket, dirty, merged}].

    dirty is the number of files with uncommitted changes, or None when git could not say.
    merged: its commits came in with a merge, so the checkout is left over. A new checkout with no
    commit of its own is inside HEAD too, but it sits on the main line itself.
    """
    out = git(root, "worktree", "list", "--porcelain") or ""
    here, rows, mainline = os.path.realpath(root), [], None
    for block in out.strip().split("\n\n"):
        fields = {}
        for line in block.splitlines():
            name, _, value = line.partition(" ")
            fields[name] = value
        path = fields.get("worktree")
        if not path or "bare" in fields or "prunable" in fields or os.path.realpath(path) == here or not os.path.isdir(path):
            continue
        branch = fields.get("branch", "").replace("refs/heads/", "") or None
        sha = fields.get("HEAD", "")
        when = (git(root, "log", "-1", "--format=%ct", sha) or "").strip() if sha else ""
        changed = git(path, "status", "--porcelain")
        match = TICKET_BRANCH.search(branch or "")
        merged = False
        if sha and git(root, "merge-base", "--is-ancestor", sha, "HEAD") is not None:
            if mainline is None:
                mainline = set((git(root, "rev-list", "--first-parent", "HEAD") or "").split())
            merged = sha not in mainline
        rows.append({"path": path, "branch": branch, "sha": sha, "time": int(when) if when.isdigit() else 0, "merged": merged,
                     "ticket": match.group(1) if match else None,
                     "dirty": None if changed is None else len(changed.splitlines())})
    return rows


def project_state(key, root):
    project = docs_check.Project(root)
    history = project.history
    status = project.status
    readme = docs_check.Doc("README.md", read(root, "README.md") or "")
    waiting = docs_check.waiting_items(status) if status else []
    waiting_refs = set(ref for item in waiting for ref in item["refs"])
    log = commit_log(root)
    by_sha = dict((c["sha"], c) for c in log)
    open_branches = branches(root)
    direct = set(c["sha"] for c in docs_check.direct_commits(root)) if history.ok else set()
    for c in log:
        c["direct"] = c["sha"] in direct
    merges = {}
    for c in log:
        if c["ticket"]:
            merges.setdefault(c["ticket"], []).append(c)

    tickets = []
    finished = history.ticket_merges() if history.ok else {}
    checked_out = worktrees(root)
    for doc in project.tickets:
        link = linker(key, root, "docs/tickets")
        related, last = [], None
        for c in merges.get(doc.number, []):
            related.append(c["sha"])
            if len(c["parents"]) > 1:
                side = git(root, "rev-list", "--max-count=60", "%s..%s" % (c["parents"][0], c["parents"][1])) or ""
                related += [sha for sha in side.split() if sha not in related]
        working = [b for b in open_branches if b["ticket"] == doc.number]
        for branch in working:
            side = git(root, "rev-list", "--max-count=60", "HEAD..%s" % branch["sha"]) or ""
            related += [sha for sha in side.split() if sha not in related]
            last = max(last or 0, branch["time"])
        known = ("Request", "Done when", "Approach", "References", "Evidence")
        # Work in progress lives on the ticket's own branch, so the main line carries no commits for it:
        # a branch or checkout for the ticket means someone is on it, and that branch may say it is in review.
        stage = doc.meta.get("status")
        checkouts = [w for w in checked_out if w["ticket"] == doc.number and not w["merged"]]
        copies = [doc]  # where the ticket says who works on it: its branch while in progress, the main line after
        if stage in ("todo", "doing") and (working or checkouts):
            tips = [b["sha"] for b in working] + [w["sha"] for w in checkouts if w["sha"]]
            there = [docs_check.Doc(doc.path, git(root, "show", "%s:%s" % (sha, doc.path)) or "") for sha in tips]
            stage = "review" if "review" in [copy.meta.get("status") for copy in there] else "doing"
            copies = there + copies

        def who(key):
            for copy in copies:
                value = copy.meta.get(key)
                if isinstance(value, list):
                    value = "、".join(str(v) for v in value)
                if isinstance(value, str) and value.strip():
                    return value.strip()
            return None
        feature = doc.meta.get("feature")
        tickets.append({
            "number": doc.number, "title": doc.title or doc.path, "status": stage,
            "feature": feature if isinstance(feature, str) and feature else None,
            "spike": doc.meta.get("kind") == "spike",
            "phase": doc.meta.get("phase"), "blocked": doc.meta.get("blocked"), "reviewed": doc.meta.get("reviewed"),
            "worker": who("worker"), "reviewer": who("reviewer"),
            "waiting": doc.number in waiting_refs, "path": doc.path, "afterFact": "after-the-fact" in doc.flags,
            "lead": render(doc.intro(), link), "needs": docs_check.needs_of(doc),
            "risk": inline(str(doc.meta["risk"]), link) if doc.meta.get("risk") and not isinstance(doc.meta["risk"], list) else None,
            "request": render(doc.section("Request"), link), "done": render(doc.section("Done when"), link),
            "approach": render(doc.section("Approach"), link),
            "references": render(doc.section("References"), link),
            "evidence": render(doc.section("Evidence"), link),
            "more": [{"name": name, "html": render(text, link)} for name, text in doc.sections if name not in known and text],
            "raw": doc.text if any(f.level == "error" for f in doc.findings) else None,
            "findings": [{"level": f.level, "code": f.code, "message": f.message, "line": f.line} for f in doc.findings],
            "commits": [sha for sha in related if sha in by_sha], "branch": working[0]["name"] if working else None,
            "last": last, "merged": finished[doc.number]["time"] if doc.number in finished else None,
        })

    issues = [{"number": i["number"], "title": i["title"], "status": i["status"], "from": i["from"], "ticket": i["ticket"],
               "html": render(i["text"], linker(key, root, "docs")),
               "fix": {"sha": i["fix"]["sha"], "time": i["fix"]["time"]} if i["fix"] else None} for i in project.issues]

    decisions = []
    for doc in project.decisions:
        decisions.append({
            "number": doc.number, "title": doc.title or doc.path, "status": doc.meta.get("status"),
            "by": doc.meta.get("decided-by"), "ratified": doc.meta.get("ratified") == "yes",
            "ticket": str(doc.meta["ticket"]).zfill(3) if doc.meta.get("ticket") else None,
            "feature": doc.meta["feature"] if isinstance(doc.meta.get("feature"), str) and doc.meta["feature"] else None,
            "html": render(body_of(doc), linker(key, root, "docs/decisions")),
            "raw": doc.text if any(f.level == "error" for f in doc.findings) else None,
            "findings": [{"level": f.level, "code": f.code, "message": f.message} for f in doc.findings],
        })

    retros = []
    folder = os.path.join(root, "docs/retros")
    for name in sorted(os.listdir(folder), reverse=True) if os.path.isdir(folder) else []:
        if name.endswith(".md"):
            doc = docs_check.Doc("docs/retros/" + name, read(root, "docs/retros/" + name) or "")
            date = re.match(r"^(\d{4}-\d{2}-\d{2})-", name)
            retros.append({"name": name[:-3], "date": date.group(1) if date else None, "title": doc.title or name,
                           "html": render(body_of(doc), linker(key, root, "docs/retros"))})

    arch = read(root, "docs/ARCHITECTURE.md")
    diagrams = re.findall(r"```mermaid\n(.*?)```", arch or "", re.S)
    flow = read(root, "docs/WORKFLOW.md")
    product = read(root, "PRODUCT.md")
    glossary = read(root, "GLOSSARY.md")
    research = read(root, "docs/RESEARCH.md")
    trying = docs_check.waiting_items(status, "Try") if status else []
    nxt = status.section("Next") if status else None
    plain = "\n".join(l for l in (nxt or "").splitlines() if not l.strip().startswith(">"))
    doc_link = linker(key, root, "docs")
    return {
        "key": key, "name": readme.title or os.path.basename(root), "path": root,
        "intro": render(readme.intro(), linker(key, root, "")), "head": (git(root, "rev-parse", "HEAD") or "").strip(),
        "next": render(plain, doc_link), "say": docs_check.say_line(nxt),
        "waiting": [{"refs": w["refs"], "issues": w["issues"], "html": inline(w["text"].replace("\n", " "), doc_link)} for w in waiting],
        "paused": [inline(x.replace("\n", " "), doc_link) for x in docs_check.bullet_items(status.section("Paused") if status else "")],
        "unverified": [inline(x.replace("\n", " "), doc_link) for x in
                       docs_check.bullet_items(status.section("Unverified") if status else "")],
        "phases": [dict(ph, html=render(ph["text"], doc_link)) for ph in project.phases], "tickets": tickets, "decisions": decisions, "retros": retros,
        "issues": issues if read(root, "docs/ISSUES.md") is not None else None,
        "changelog": render(body_of(docs_check.Doc("", read(root, "CHANGELOG.md") or "")), linker(key, root, "")),
        "try": [{"refs": t["refs"], "issues": t["issues"], "html": inline(t["text"].replace("\n", " "), doc_link)} for t in trying],
        "product": None if product is None else render(
            re.sub(r"<!--.*?-->", "", body_of(docs_check.Doc("", product)), flags=re.S), linker(key, root, "")),
        "glossary": None if glossary is None else render(body_of(docs_check.Doc("", glossary)), linker(key, root, "")),
        "terms": glossary_terms(glossary) if glossary else [],
        "research": None if research is None else render(body_of(docs_check.Doc("", research)), doc_link),
        "workflow": None if flow is None else {
            "diagrams": re.findall(r"```mermaid\n(.*?)```", flow, re.S),
            "html": render(re.sub(r"```mermaid\n.*?```", "", body_of(docs_check.Doc("", flow)), flags=re.S), doc_link)},
        "architecture": None if arch is None else {
            "diagrams": diagrams,
            "html": render(re.sub(r"```mermaid\n.*?```", "", body_of(docs_check.Doc("", arch)), flags=re.S), doc_link)},
        "findings": [{"level": f.level, "path": f.path, "message": f.message, "code": f.code, "line": f.line}
                     for f in project.findings],
        "unread": [{"path": d.path, "text": d.text} for d in project.unread],
        "commits": log, "direct": sorted(direct), "branches": open_branches, "worktrees": checked_out,
        "backup": off_machine(root),
    }


def commit_detail(root, sha):
    """One commit's files; a merge is compared with its first parent to show what the ticket brought in."""
    if not re.match(r"^[0-9a-f]{7,40}$", sha or ""):
        return None
    meta = git(root, "show", "-s", "--format=%H%x1f%P%x1f%an%x1f%ct%x1f%B", sha)
    if not meta:
        return None
    full, parents, author, stamp, message = (meta.split("\x1f", 4) + [""] * 5)[:5]
    numstat = git(root, "show", "--diff-merges=first-parent", "--no-renames", "--numstat", "--format=", full) or ""
    patch = git(root, "show", "--diff-merges=first-parent", "--no-renames", "--patch", "--format=", full) or ""
    patches, current = {}, None
    for line in patch.splitlines():
        match = re.match(r"^diff --git a/(.*?) b/(.*)$", line)
        if match:
            current = match.group(2)
            patches[current] = []
        elif current is not None and not line.startswith(("index ", "--- ", "+++ ", "new file mode", "deleted file mode")):
            patches[current].append(line)
    files = []
    for row in numstat.splitlines():
        cols = row.split("\t", 2)
        if len(cols) != 3:
            continue
        binary = cols[0] == "-"
        text = "\n".join(patches.get(cols[2], []))
        if len(text) > PATCH_LIMIT:
            text = text[:PATCH_LIMIT] + "\n… (too long to show; run: git show %s -- %s)" % (full[:12], cols[2])
        files.append({"path": cols[2], "add": 0 if binary else int(cols[0]), "del": 0 if binary else int(cols[1]),
                      "binary": binary, "noisy": bool(NOISY_FILE.search(cols[2])), "patch": "" if binary else text})
    return {"sha": full, "parents": parents.split(), "author": author, "time": int(stamp or 0),
            "message": message.strip(), "files": files}


# ---------------------------------------------------------------- all projects

class State(object):
    extra = []
    saved = None  # the file that remembers `extra` for the next start; None keeps it in memory only
    start_repo = None
    cache = {}
    lock = threading.Lock()
    reading = threading.Lock()  # held while the projects are being read
    started = 0.0
    last = None
    lan = False  # whether this server answers other devices on the local network
    machine = (0.0, None)  # when the machine was last looked at, and what was seen


def saved_path(port):
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, APP, "repos-%d.json" % port)


def lan_file():
    return os.path.join(os.path.dirname(saved_path(0)), "lan")


def lan_wanted():
    try:
        with open(lan_file()) as handle:
            return handle.read().strip() == "on"
    except OSError:
        return False


def lan_address():
    """This machine's address on the local network, or its name when that cannot be told.

    Only home and office ranges count: a VPN or proxy puts its own interface first, and the address the
    system would route through is then one no other device can reach."""
    found = []
    try:
        out = subprocess.run(["ifconfig"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5).stdout.decode("utf-8", "replace")
        found = re.findall(r"\binet (?:addr:)?(\d+\.\d+\.\d+\.\d+)", out)
    except (OSError, subprocess.SubprocessError):
        pass
    for prefix in (r"192\.168\.", r"10\.", r"172\.(1[6-9]|2\d|3[01])\."):
        for address in found:
            if re.match(prefix, address):
                return address
    return socket.gethostname()


def machine_state():
    """Disk, memory and the line of heavy jobs; looked at no more than once every few seconds."""
    at, seen = State.machine
    if seen is None or time.time() - at > 4:
        seen = heavy.status()
        State.machine = (time.time(), seen)
    return seen


def load_saved(path):
    try:
        with open(path, encoding="utf-8") as handle:
            rows = json.load(handle)
    except (OSError, ValueError):
        return []
    return [row for row in rows if isinstance(row, str) and os.path.isdir(row)] if isinstance(rows, list) else []


def save_extra():
    """Remember the projects added by hand: one kept in a worktree is in no other list."""
    if not State.saved:
        return
    try:
        os.makedirs(os.path.dirname(State.saved), exist_ok=True)
        fresh = "%s.%d" % (State.saved, os.getpid())
        with open(fresh, "w", encoding="utf-8") as handle:
            json.dump(State.extra, handle, ensure_ascii=False, indent=1)
        os.replace(fresh, State.saved)
    except OSError:  # the page still works; only the next start forgets
        pass


def repo_root(path):
    out = git(path, "rev-parse", "--show-toplevel")
    return out.strip() if out and out.strip() else None


def discover():
    """[(key, root)] for every known repo that has docs/STATUS.md."""
    found = list(State.extra)
    if os.environ.get("STEER_DASHBOARD_ORCA", "").lower() not in ("off", "0", "no"):
        try:
            done = subprocess.run(["orca", "repo", "list", "--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8)
            for repo in json.loads(done.stdout.decode("utf-8", "replace")).get("result", {}).get("repos", []):
                if repo.get("kind", "git") == "git" and repo.get("path"):
                    found.append(repo["path"])
        except Exception:  # Orca missing or not running: use the other sources only
            pass
    if State.start_repo:
        found.append(State.start_repo)
    seen, keys, out = set(), {}, []
    for path in found:
        real = os.path.realpath(path)
        if real in seen or not os.path.isfile(os.path.join(real, "docs/STATUS.md")):
            continue
        seen.add(real)
        key = re.sub(r"[^A-Za-z0-9_.-]", "-", os.path.basename(real)) or "repo"
        if key in keys:
            key = "%s-%s" % (key, hashlib.sha1(real.encode("utf-8")).hexdigest()[:6])
        keys[key] = real
        out.append((key, real))
    return out


def fingerprint(root):
    """Changes whenever the docs or any branch changes; cheap enough to compute on every poll."""
    digest = hashlib.sha1()
    digest.update((git(root, "for-each-ref", "--format=%(objectname) %(refname)") or "").encode("utf-8"))
    digest.update((git(root, "rev-parse", "HEAD") or "").encode("utf-8"))
    try:  # adding or removing a remote moves no ref
        digest.update(str(os.stat(os.path.join(root, ".git", "config")).st_mtime_ns).encode("utf-8"))
    except OSError:
        pass
    for folder, _dirs, names in os.walk(os.path.join(root, "docs")):
        if "/evidence" in folder.replace(os.sep, "/"):
            continue
        for name in sorted(names):
            try:
                info = os.stat(os.path.join(folder, name))
                digest.update(("%s %d %d" % (name, info.st_mtime_ns, info.st_size)).encode("utf-8"))
            except OSError:
                pass
    for name in ("README.md", "CHANGELOG.md", "PRODUCT.md", "GLOSSARY.md"):
        try:
            digest.update(str(os.stat(os.path.join(root, name)).st_mtime_ns).encode("utf-8"))
        except OSError:
            pass
    return digest.hexdigest()


def all_state():
    def one(project):
        key, root = project
        mark = fingerprint(root)
        with State.lock:
            cached = State.cache.get(root)
        if not cached or cached[0] != mark:
            try:
                cached = (mark, project_state(key, root))
            except Exception as error:  # one broken repo must not blank the whole page
                cached = (mark, {"key": key, "name": os.path.basename(root), "path": root, "broken": str(error)})
            with State.lock:
                State.cache[root] = cached
        data = dict(cached[1])
        data["key"], data["mark"] = key, mark
        if not data.get("broken"):  # read on every poll: uncommitted work moves no ref, so the cache would not notice
            data["worktrees"] = worktrees(root)
        return data

    with ThreadPoolExecutor(max_workers=READERS) as pool:
        return {"projects": list(pool.map(one, discover())), "now": int(time.time())}


def current_state():
    """all_state(), read once for all the requests that are waiting for it.

    Several open tabs would otherwise each run the same git commands and slow one
    another down. A reading that began before this request may have missed a
    change, so only one that began after it is shared.
    """
    asked = time.monotonic()
    with State.reading:
        if State.last is None or State.started <= asked:
            State.started = time.monotonic()
            State.last = all_state()
        return State.last


def last_state():
    """What was read last, with the present time; reads now only when there is nothing yet."""
    last = State.last
    return dict(last, now=int(time.time())) if last else current_state()


# ---------------------------------------------------------------- http

class Handler(BaseHTTPRequestHandler):
    server_version = APP
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8", etag=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
        if etag:
            self.send_header("ETag", etag)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def local_only(self, reading=False):
        """Refuse DNS rebinding and cross-site requests: Host, and Origin when present, must be this machine.

        With the local network let in, a request that only reads may name this machine any way it likes,
        as long as a page from another site is not the one asking."""
        port = self.server.server_address[1]
        allowed = set(["127.0.0.1:%d" % port, "localhost:%d" % port])
        host, origin = self.headers.get("Host", ""), self.headers.get("Origin")
        if State.lan and reading:
            fine = host.endswith(":%d" % port) and (not origin or origin.split("//", 1)[-1] == host)
        else:
            fine = host in allowed and (not origin or origin.split("//", 1)[-1] in allowed)
        if not fine:
            self.send(403, "forbidden", "text/plain; charset=utf-8")
        return fine

    def do_POST(self):
        if not self.local_only():
            return
        url = urllib.parse.urlparse(self.path)
        if url.path == "/api/watch":
            for repo in urllib.parse.parse_qs(url.query).get("repo", []):
                with State.lock:
                    if os.path.isdir(repo) and repo not in State.extra:
                        State.extra.append(repo)
                        save_extra()
            return self.send(200, json.dumps({"ok": True}))
        self.send(404, "not found", "text/plain; charset=utf-8")

    def do_GET(self):
        if not self.local_only(reading=True):
            return
        url = urllib.parse.urlparse(self.path)
        parts = [urllib.parse.unquote(p) for p in url.path.split("/") if p]
        try:
            if not parts:
                return self.asset("dashboard.html")
            if parts[0] == "assets" and len(parts) == 2:
                return self.asset(parts[1])
            if parts == ["favicon.ico"]:
                return self.send(204, b"", "image/x-icon")
            if parts == ["api", "ping"]:
                return self.send(200, json.dumps({"app": APP, "pid": os.getpid(), "source": SOURCE_HASH, "home": HERE,
                                                  "repos": list(State.extra), "lan": State.lan}))
            if parts == ["api", "machine"]:
                return self.send(200, json.dumps(machine_state(), ensure_ascii=False))
            if parts == ["api", "state"]:
                # ?last=1 is for a page that has nothing to show yet: it asks again right after for the present state
                last = "last" in urllib.parse.parse_qs(url.query)
                body = json.dumps(last_state() if last else current_state(), ensure_ascii=False)
                tag = '"%s"' % hashlib.sha1(re.sub(r'"now": \d+', "", body).encode("utf-8")).hexdigest()[:16]
                if self.headers.get("If-None-Match") == tag:
                    return self.send(304, b"", etag=tag)
                return self.send(200, body, etag=tag)
            roots = dict(discover())
            if len(parts) == 4 and parts[:2] == ["api", "commit"] and parts[2] in roots:
                detail = commit_detail(roots[parts[2]], parts[3])
                return self.send(200 if detail else 404, json.dumps(detail, ensure_ascii=False))
            if len(parts) >= 3 and parts[0] == "blob" and parts[1] in roots:
                return self.blob(roots[parts[1]], "/".join(parts[2:]))
            self.send(404, "not found", "text/plain; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as error:
            self.send(500, json.dumps({"error": str(error)}))

    do_HEAD = do_GET

    def asset(self, name):
        if name not in PAGE:
            return self.send(404, "not found", "text/plain; charset=utf-8")
        data = PAGE[name]
        ctype = {"html": "text/html", "css": "text/css", "js": "text/javascript"}[name.rsplit(".", 1)[1]]
        self.send(200, data, ctype + "; charset=utf-8")

    def blob(self, root, relative):
        """Evidence files only: from the working tree, else from an unmerged branch that has it."""
        relative = os.path.normpath(relative).replace(os.sep, "/")
        if not relative.startswith("docs/") or ".." in relative.split("/") or not (
                IMAGE.search(relative) or relative.startswith("docs/evidence/")):
            return self.send(404, "not found", "text/plain; charset=utf-8")
        data = None
        path = os.path.realpath(os.path.join(root, relative))
        if path.startswith(os.path.realpath(root) + os.sep) and os.path.isfile(path):
            with open(path, "rb") as handle:
                data = handle.read()
        else:
            for branch in branches(root):
                done = subprocess.run(["git", "--no-optional-locks", "-C", root, "show", "%s:%s" % (branch["sha"], relative)],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=docs_check.GIT_TIMEOUT)
                if done.returncode == 0:
                    data = done.stdout
                    break
        if data is None:
            return self.send(404, "not found", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(relative)[0] or "text/plain"
        if not ctype.startswith("image/") or ctype == "image/svg+xml":
            ctype = "text/plain; charset=utf-8"
        self.send(200, data, ctype)


# ---------------------------------------------------------------- commands

def port_of(args):
    return args.port or int(os.environ.get("STEER_DASHBOARD_PORT") or DEFAULT_PORT)


def ping(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=2) as reply:
            return json.loads(reply.read().decode("utf-8"))
    except Exception:
        return None


def port_busy(port):
    sock = socket.socket()
    try:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0
    finally:
        sock.close()


def stale(info):
    """Whether the running server no longer matches the copy it was started from.

    Another copy with different contents is not a reason to replace it: two installed
    versions would otherwise keep killing each other's server.
    """
    home = info.get("home")
    if not home:  # a server from before it reported where it runs: the old rule
        return info.get("source") != SOURCE_HASH
    return not os.path.isfile(os.path.join(home, "dashboard.py")) or source_hash(home) != info.get("source")


def ago(seconds):
    for size, name in ((86400, "d"), (3600, "h"), (60, "m")):
        if seconds >= size:
            return "%d%s ago" % (seconds // size, name)
    return "just now"


def print_lan(port):
    if lan_wanted():
        print("lan: http://%s:%d/" % (lan_address(), port))


def print_unfinished(repos):
    """Name what an earlier conversation left in this repo, here, where every conversation starts.

    Merged checkouts: a rule to go and look for them was skipped. Work in progress: its state is only on
    its own branch, so a conversation that was cut off leaves nothing on the main line to read.
    """
    for repo in repos:
        checkouts = worktrees(repo)
        first = os.path.realpath((git(repo, "worktree", "list", "--porcelain") or "").split("\n", 1)[0][9:] or repo)
        for row in checkouts:
            if row["merged"]:
                busy = clear_worktree.in_use(row["path"])
                if busy:
                    busy.sort(key=lambda row: not row[2])  # what is writing files first: that is what clearing would break
                    names = list(dict.fromkeys(" ".join([os.path.basename(command.split()[0])] + command.split()[1:])[:50].strip()
                                               for _pid, command, _files in busy))
                    print("left over: %s (merged, but still running in it: %s%s; look before you clear it)" % (
                        row["path"], ", ".join(names[:4]), "; writing files" if any(files for _p, _c, files in busy) else ""))
                else:
                    print("left over: %s (merged; clear it: python3 %s %s --into %s)" % (
                        row["path"], shlex.quote(os.path.join(HERE, "clear_worktree.py")), shlex.quote(row["path"]), shlex.quote(repo)))
        seen = set(row["branch"] for row in checkouts)
        rows = [row for row in checkouts if not row["merged"] and (row["ticket"] or (os.path.realpath(row["path"]) != first and (
            row["dirty"] or git(repo, "merge-base", "--is-ancestor", row["sha"], "HEAD") is None)))]
        rows += [dict(branch, path=None, dirty=None, branch=branch["name"]) for branch in branches(repo)
                 if branch["ticket"] and branch["name"] not in seen and git(repo, "merge-base", "--is-ancestor", branch["sha"], "HEAD") is None]
        for row in rows:
            facts, doc = [], ticket_on(repo, row)
            if doc:
                facts.append("%s %s, %s" % (row["ticket"], doc.title, doc.meta.get("status")))
            facts.append("last commit %s" % ago(max(0, int(time.time()) - row["time"])))
            if row["dirty"]:
                facts.append("%d uncommitted file%s" % (row["dirty"], "" if row["dirty"] == 1 else "s"))
            reviews = [line.strip() for line in ((doc.section("Review") if doc else None) or "").splitlines() if line.strip()]
            if reviews:
                facts.append("last review: %s" % reviews[-1].lstrip("-* ")[:160])
            print("in progress: %s (%s)" % (row["path"] or "branch " + row["branch"], "; ".join(facts)))


def print_unpushed(repos):
    """Say which repos live on this machine only: the docs in them are the project's whole memory."""
    for repo in repos:
        state = off_machine(repo)
        if not state["remote"]:
            print("not pushed: %s (no remote: this machine holds the only copy)" % repo)
        elif state["unpushed"]:
            print("not pushed: %s (%d commit%s on no remote)" % (
                repo, state["unpushed"], " is" if state["unpushed"] == 1 else "s are"))


def ticket_on(repo, row):
    """The ticket file as its own branch has it: the checkout's copy when there is one, else what was committed."""
    if not row["ticket"]:
        return None
    if row["path"]:
        folder = os.path.join(row["path"], "docs", "tickets")
        names = os.listdir(folder) if os.path.isdir(folder) else []
    else:
        names = [os.path.basename(name) for name in (git(repo, "ls-tree", "--name-only", row["sha"], "docs/tickets/") or "").splitlines()]
    for name in sorted(names):
        if docs_check.TICKET_NAME.match(name) and name.startswith(row["ticket"] + "-"):
            path = "docs/tickets/" + name
            text = read(row["path"], path) if row["path"] else git(repo, "show", "%s:%s" % (row["sha"], path))
            return docs_check.Doc(path, text or "")
    return None


def show(url, repos):
    """Add repos to the server that answers at url; two started at once, and only one of them could take the port."""
    for repo in repos:
        try:
            request = urllib.request.Request(url + "api/watch?repo=" + urllib.parse.quote(repo), method="POST")
            urllib.request.urlopen(request, timeout=2).read()
        except Exception:
            pass


def cmd_ensure(port, repos):
    url = "http://127.0.0.1:%d/" % port
    repos = [repo_root(r) or os.path.realpath(r) for r in repos] or ([repo_root(os.getcwd())] if repo_root(os.getcwd()) else [])
    asked = list(repos)
    info = ping(port)
    launcher = os.path.abspath(__file__)
    if info and info.get("app") == APP and (stale(info) or bool(info.get("lan")) != lan_wanted()):
        theirs = os.path.join(info.get("home") or "", "dashboard.py")
        if info.get("home") and os.path.isfile(theirs):
            launcher = theirs  # its own copy was updated in place: it stays the one that serves
        repos = repos + [r for r in info.get("repos", []) if r not in repos and os.path.isdir(r)]  # keep what it was showing
        try:  # an older copy is running: replace it, but only kill a process that really is this script serving
            pid = int(info["pid"])
            command = subprocess.run(["ps", "-p", str(pid), "-o", "command="], stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, timeout=5).stdout.decode("utf-8", "replace")
            if "dashboard.py" in command and " serve" in command:
                os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
            pass
        for _ in range(20):
            if not port_busy(port):
                break
            time.sleep(0.2)
        info = None
    if info and info.get("app") == APP:
        show(url, repos)
        print(url)
        print_lan(port)
        print_unfinished(asked)
        print_unpushed(asked)
        return 0
    if port_busy(port):
        print("port %d is taken by another program; set STEER_DASHBOARD_PORT or pass --port" % port)
        return 1
    log_path = os.path.join(os.environ.get("TMPDIR", "/tmp"), "steer-dashboard-%d.log" % port)
    log = open(log_path, "ab")
    subprocess.Popen([sys.executable, launcher, "serve", "--port", str(port)] + repos,
                     stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, cwd=os.path.expanduser("~"))
    for _ in range(50):
        if ping(port):
            show(url, repos)
            print(url)
            print_lan(port)
            print_unfinished(asked)
            print_unpushed(asked)
            return 0
        time.sleep(0.2)
    print("the dashboard did not start; see %s" % log_path)
    return 1


def cmd_serve(port, repos):
    State.lan = lan_wanted()
    server = ThreadingHTTPServer(("0.0.0.0" if State.lan else "127.0.0.1", port), Handler)  # first: one that gets no port must not touch the saved list
    State.saved = saved_path(port)
    State.extra = [repo_root(r) or os.path.realpath(r) for r in repos]
    State.extra += [r for r in load_saved(State.saved) if r not in State.extra]
    save_extra()
    State.start_repo = repo_root(os.getcwd())
    server.daemon_threads = True
    print("dashboard: http://127.0.0.1:%d/" % server.server_address[1], flush=True)
    threading.Thread(target=current_state, daemon=True).start()  # have a result ready before the page is opened
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="read-only project dashboard")
    sub = parser.add_subparsers(dest="cmd")
    for name in ("ensure", "serve"):
        part = sub.add_parser(name)
        part.add_argument("--port", type=int)
        part.add_argument("repos", nargs="*")
    sub.add_parser("state").add_argument("repo")
    sub.add_parser("lan").add_argument("switch", choices=["on", "off"])
    args = parser.parse_args(argv)
    if args.cmd == "lan":
        os.makedirs(os.path.dirname(lan_file()), exist_ok=True)
        with open(lan_file(), "w") as handle:
            handle.write(args.switch + "\n")
        print("lan: %s (the next `ensure` restarts the dashboard this way)" % args.switch)
        return 0
    if args.cmd == "ensure":
        return cmd_ensure(port_of(args), args.repos)
    if args.cmd == "serve":
        return cmd_serve(port_of(args), args.repos)
    if args.cmd == "state":
        root = repo_root(args.repo) or os.path.realpath(args.repo)
        print(json.dumps(project_state(os.path.basename(root), root), ensure_ascii=False, indent=1))
        return 0
    parser.print_help()
    return 2


def read_page():
    page = {}
    for name in PAGE_FILES:
        try:
            with open(os.path.join(ASSETS, name), "rb") as handle:
                page[name] = handle.read()
        except OSError:  # the script was copied without its page: `state` still works
            pass
    return page


SOURCE_HASH = source_hash()
PAGE = read_page()

if __name__ == "__main__":
    sys.exit(main())
