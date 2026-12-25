#!/usr/bin/env python3
"""算出前後兩邊的改動，填進 assets/page.html，寫出一頁離線 HTML。

用法（兩邊有 PDF 時把 python3 換成 uv run --no-project --with pymupdf）：
  python3 scripts/diffpage.py new SLUG
      在目前資料夾的 .scratch/before-after/ 開這一次的資料夾 <YYYYMMDD-HHMM>-SLUG/，裡面有
      before/、after/ 和一份 spec.json 骨架。印出資料夾路徑、頁面會寫到哪裡、上一頁和它的「後」在哪裡。
  python3 scripts/diffpage.py DIR
      讀 DIR/spec.json，印出編號的改動清單；spec 有 "lead" 時同時寫出 DIR.html 並印出它的完整路徑。

DIR/spec.json（路徑相對 DIR，而且要落在 DIR 裡面：兩邊都先複製進來，原檔不動，下一次才接得上）：
  {"title": "頁面標題",
   "scope": {"before": "前是哪個狀態：哪個 commit、哪個檔、哪個時間點",
             "after": "後是哪個狀態",
             "note": "選填：沒列入什麼、哪一段拿不到而用什麼代替"},
   "lead": "最該看哪幾處；#4 會變成跳到第 4 處的連結（issue #4、PR #4、repo#4 不會；其他字面的寫 \\#4），前面自動加各類改動的數目",
   "parts": [  # 依這個順序出現在頁面上；沒有的那一邊給 null
     {"kind": "doc", "label": "小標", "before": "before/a.docx", "after": "after/a.docx"},
     {"kind": "code", "label": "src/x.js", "before": "before/x.js", "after": "after/x.js", "only": [2]},
     {"kind": "visual", "label": "首頁", "before": "before/a.png", "after": "after/a.png", "how": "怎麼取得的"},
     {"kind": "sketch", "label": "兩條規則各怎麼走", "file": "walk.html"}],
   "reasons": [{"text": "原因，可寫 #4", "source": "出處"}, {"text": "…", "guess": true}],
   "judgement": ["合不合理、要不要學；可寫 #4"]}

doc    讀 .docx .md .pdf 與純文字。段落逐字比；整段搬到別處算一處「移位」；表格逐格比，插欄或刪欄時
       照表頭對齊，整欄算一處。兩份 PDF 另比每頁畫面：文字沒變時，畫面不同的頁排在最前面並各算一處。
code   逐行比，一段連續改動算一處。"only" 只留這個檔的第幾段（清單裡的「第 N 段」）。
visual 放圖片或影片，各算一處；"how" 必填，寫明兩邊是怎麼取得的。doc 和 code 也可以加 "how"。
sketch 沒有實物可比時，把手寫的靜態 HTML 片段放進同一個閱讀器，頁面上會標成「示意」。
reasons 每條要有 source，否則標 guess（頁面上顯示「推測」）。judgement 另成一區，標成判斷。
"""
import base64
import difflib
import html
import json
import mimetypes
import re
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SKIP = {W + "delText", W + "pPr", W + "rPr",
        "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"}
BREAKS = {W + "tab": "\t", W + "br": "\n", W + "cr": "\n"}
MATH_T = "{http://schemas.openxmlformats.org/officeDocument/2006/math}t"
CONVERT_FIRST = {".pptx", ".ppt", ".xlsx", ".xls", ".doc", ".odt", ".odp", ".ods", ".key", ".pages", ".numbers"}
CONTEXT = 3
GONE, HERE = "gone", "here"  # 佔位塊：這一段搬走了 / 搬到這裡
SLOT = "\ue000%d\ue001"       # 搬走的位置先留記號，等搬到的那一處有了編號再填
KINDS = [("text", "文字與表格"), ("code", "代碼"), ("visual", "畫面"), ("sketch", "示意")]
esc = html.escape


class Fail(Exception):
    """輸入有問題；訊息直接給使用者看。"""


def norm(s):
    return " ".join(s.split())


def squash(blocks):
    """去掉所有空白後接起來：只用來判斷「同一段文字換了斷行或斷段」。"""
    return "".join("".join(flat(b).split()) for b in blocks)


def wide(c):
    return ord(c) >= 0x2E80


def join_lines(parts):
    """把斷開的行接回一段：中日韓字之間不補空白，其餘補一格。"""
    out = ""
    for s in parts:
        out += ("" if not out or (wide(out[-1]) and wide(s[0])) else " ") + s
    return out


# ---- 取出區塊：("p", 文字, 標題層級) 或 ("t", [[格, ...], ...])；圍欄代碼塊是 ("p", 文字, 0, "code") ----
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")  # 縮四格以上的是內容，不是圍欄記號

def docx_text(node):
    out = []

    def walk(n):
        if n.tag in (W + "t", MATH_T):
            out.append(n.text or "")
        elif n.tag in BREAKS:
            out.append(BREAKS[n.tag])
        elif n.tag not in SKIP:
            if n.tag == W + "p" and out:
                out.append("\n")
            for c in n:
                walk(c)

    walk(node)
    return "".join(out).strip()


def read_docx(path):
    try:
        with zipfile.ZipFile(path) as z:
            root = ElementTree.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise Fail("%s 不是讀得懂的 docx：%s" % (path, e))
    blocks = []

    def body(parent):
        for n in parent:
            if n.tag == W + "p":
                text = docx_text(n)
                style = n.find(W + "pPr/" + W + "pStyle")
                m = re.match(r"(?:heading|title|標題)\s*(\d)?", "" if style is None else style.get(W + "val", ""), re.I)
                if text:
                    blocks.append(("p", text, int(m.group(1) or 1) if m else 0))
            elif n.tag == W + "tbl":
                blocks.append(("t", [[docx_text(c) for c in r.findall(W + "tc")] for r in n.findall(W + "tr")]))
            else:
                body(n)

    body(root)
    return blocks


def read_md(text):
    blocks, para, lines, i = [], [], text.splitlines(), 0

    def flush(code=False):
        if para:
            blocks.append(("p", "\n".join(para), 0) + (("code",) if code else ()))
            del para[:]

    fence = ""  # 圍欄代碼塊開頭的那串記號；在裡面時每一行都是內容，# 開頭的不是標題
    while i < len(lines):
        ln = lines[i]
        mark = FENCE.match(ln)
        if fence or mark:
            if not fence:
                flush()
                fence = mark.group(1)
                para.append(ln)
            else:
                para.append(ln)
                if mark and mark.group(1).startswith(fence) and not ln.strip().strip(fence[0]):
                    fence = ""
                    flush(code=True)
            i += 1
            continue
        head = re.match(r"(#{1,6})\s+(.*)", ln)
        if "|" in ln and i + 1 < len(lines) and re.match(r"\s*\|?\s*:?-+:?\s*(\||$)", lines[i + 1]):
            flush()
            rows = []
            while i < len(lines) and "|" in lines[i] and not FENCE.match(lines[i]):
                rows.append([c.strip() for c in re.split(r"(?<!\\)\|", lines[i].strip().strip("|"))])
                i += 1
            blocks.append(("t", rows[:1] + rows[2:]))
            continue
        elif not ln.strip():
            flush()
        elif head:
            flush()
            blocks.append(("p", head.group(2), len(head.group(1))))
        else:
            if re.match(r"\s*([-*+]|\d+[.)])\s", ln):
                flush()
            para.append(ln)
        i += 1
    flush(code=bool(fence))
    return blocks


def fitz_module():
    try:
        import pymupdf  # 由 uv 臨時提供
        return pymupdf
    except ImportError:
        raise Fail("讀 PDF 需要 PyMuPDF，改用：uv run --no-project --with pymupdf " + " ".join(sys.argv))


def read_pdf(path):
    """照 PDF 內的順序把文字行接回段落：同一列的碎片併成一行，行距小的併成一段。"""
    blocks = []
    for page in fitz_module().open(str(path)):
        para, box = [], None
        for blk in page.get_text("dict")["blocks"]:
            for line in blk.get("lines", []):
                text = "".join(s["text"] for s in line["spans"]).strip()
                if not text:
                    continue
                x0, y0, x1, y1 = line["bbox"]
                h = y1 - y0
                same_row = box and min(y1, box[3]) - max(y0, box[1]) > 0.5 * min(h, box[3] - box[1])
                next_row = box and 0 <= y0 - box[3] < 0.6 * h and x0 < box[2] and x1 > box[0]
                if para and not (same_row or next_row):
                    blocks.append(("p", join_lines(para), 0))
                    para = []
                para.append(text)
                box = (x0, y0, x1, y1) if not same_row else (box[0], min(y0, box[1]), x1, max(y1, box[3]))
        if para:
            blocks.append(("p", join_lines(para), 0))
    return blocks


def read_blocks(path, kind):
    if path is None:
        return []
    ext = path.suffix.lower() if kind == "doc" else ""
    if ext in CONVERT_FIRST:
        raise Fail("%s：這種檔先把兩邊用同一個方法轉成 PDF 再比" % path.name)
    if ext in (".docx", ".pdf"):
        return read_docx(path) if ext == ".docx" else read_pdf(path)
    text = path.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")
    if ext in (".md", ".markdown"):
        return read_md(text)
    return [("p", ln.expandtabs(4), 0) for ln in text.split("\n") if ln.strip() or kind == "code"]


# ---- 比對 ----

def tokens(s):
    return re.findall(r"[A-Za-z0-9_À-ɏ]+(?:[.,]\d+)*|\s+|.", s, re.S)


def inline(a, b):
    """回傳 (前的 HTML, 後的 HTML, 合併的 HTML)，改掉的字包在 del / ins 裡。"""
    ta, tb = tokens(a), tokens(b)
    old, new, both = [], [], []
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    words = lambda ts: sum(not t.isspace() for t in ts)
    kept = sum(words(ta[m.a:m.a + m.size]) for m in sm.get_matching_blocks())
    # 留下來的字不到較短那邊的一半，逐字標會碎成一片，改成整段換掉
    ops = sm.get_opcodes() if 2 * kept >= min(words(ta), words(tb)) else [("replace", 0, len(ta), 0, len(tb))]
    for tag, i1, i2, j1, j2 in ops:
        x, y = esc("".join(ta[i1:i2])), esc("".join(tb[j1:j2]))
        if tag == "equal":
            old.append(x), new.append(y), both.append(y)
        else:
            dx, iy = "<del>%s</del>" % x if x else "", "<ins>%s</ins>" % y if y else ""
            old.append(dx), new.append(iy), both.append(dx + iy)
    return "".join(old), "".join(new), "".join(both)


def flat(block):
    return norm(block[1]) if block[0] == "p" else norm(" ".join(c for row in block[1] for c in row))


def block_sim(a, b):
    if a[0] != b[0]:
        return 0
    sm = difflib.SequenceMatcher(None, flat(a), flat(b), autojunk=False)
    if a[0] == "t":
        return max(sm.ratio(), 0.51)
    return sm.ratio() if sm.quick_ratio() > 0.5 else 0


def row_sim(a, b):
    return difflib.SequenceMatcher(None, norm(" ".join(a)), norm(" ".join(b)), autojunk=False).ratio()


def pair(A, B, sim, same_kind=None):
    """順序不變，把最像的配成對；回傳 [(a 或 None, b 或 None)]。"""
    best, bi, bj = 0.5, -1, -1
    if A and B and len(A) * len(B) <= 4000:
        for i, a in enumerate(A):
            for j, b in enumerate(B):
                r = sim(a, b)
                if r > best:
                    best, bi, bj = r, i, j
    if bi < 0:  # 沒有夠像的：同類的照位置配成「整段換掉」，其餘算刪除與新增
        n = min(len(A), len(B))
        if same_kind and not all(same_kind(a, b) for a, b in zip(A, B)):
            n = 0
        return list(zip(A[:n], B[:n])) + [(a, None) for a in A[n:]] + [(None, b) for b in B[n:]]
    return pair(A[:bi], B[:bj], sim, same_kind) + [(A[bi], B[bj])] + pair(A[bi + 1:], B[bj + 1:], sim, same_kind)


def align_rows(A, B):
    out = []
    sm = difflib.SequenceMatcher(None, [tuple(map(norm, r)) for r in A], [tuple(map(norm, r)) for r in B], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        out += zip(A[i1:i2], B[j1:j2]) if tag == "equal" or i2 - i1 == j2 - j1 else pair(A[i1:i2], B[j1:j2], row_sim)
    return out


def text_key(b):
    """兩段文字算不算同一段：一般段落不看空白怎麼排，圍欄代碼塊裡縮排和換行都算數。"""
    return b[1] if len(b) > 3 else norm(b[1])


def block_key(b):
    return text_key(b) if b[0] == "p" else "\0" + norm(" ".join(b[1][0] if b[1] else []))


def identify(A, B, fuzzy):
    """給每個區塊一個身分，回傳兩邊的身分清單。文字相同的同一個身分；fuzzy 時，只小改的段落也算同一段。"""
    ka, kb = [block_key(x) for x in A], [block_key(x) for x in B]
    in_a, in_b = set(ka), set(kb)
    la = [i for i, x in enumerate(A) if x[0] == "p" and ka[i] not in in_b and len(ka[i]) >= 8]
    lb = [j for j, x in enumerate(B) if x[0] == "p" and kb[j] not in in_a and len(kb[j]) >= 8]
    if not fuzzy or len(la) * len(lb) > 6000:
        return ka, kb
    close = []
    for i in la:
        for j in lb:
            sm = difflib.SequenceMatcher(None, ka[i], kb[j], autojunk=False)
            if sm.real_quick_ratio() >= 0.6 and sm.quick_ratio() >= 0.6 and sm.ratio() >= 0.6:
                close.append((-sm.ratio(), i, j))
    taken_a, taken_b = set(), set()
    for _, i, j in sorted(close):
        if i not in taken_a and j not in taken_b:
            kb[j] = ka[i]
            taken_a.add(i), taken_b.add(j)
    return ka, kb


def align_blocks(A, B, loose=False, moves=None):
    """把前後兩邊的區塊配成 [(a 或 None, b 或 None)]。

    moves 給一個空 dict 時找整段搬動：同一段在一邊落在「刪除」、另一邊落在「新增」，就是搬走了。
    搬走的位置回傳 ((GONE, k), None)，搬到的位置回傳 (None, (HERE, k))，moves[k] = (a, b)。
    loose（PDF）：只是斷行或斷段不同的一組當成沒改；斷段不同又真的有改時，整組接起來逐字比。
    """
    ka, kb = identify(A, B, fuzzy=moves is not None and not loose)
    ops = difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes()
    reflow = [tag != "equal" and loose and squash(A[i1:i2]) == squash(B[j1:j2]) for tag, i1, i2, j1, j2 in ops]
    gone, here, dropped = {}, {}, {}
    if moves is not None:
        open_ops = [op for op, r in zip(ops, reflow) if op[0] != "equal" and not r]
        for _, i1, i2, _, _ in open_ops:
            for i in range(i1, i2):
                if A[i][0] == "p" and len(ka[i]) >= 4:
                    dropped.setdefault(ka[i], []).append(i)
        for _, _, _, j1, j2 in open_ops:
            for j in range(j1, j2):
                if B[j][0] == "p" and dropped.get(kb[j]):
                    k = len(moves) + 1
                    i = dropped[kb[j]].pop(0)
                    moves[k], gone[i], here[j] = (A[i], B[j]), k, k
    out = []
    for (tag, i1, i2, j1, j2), same_text in zip(ops, reflow):
        if tag == "equal":
            out += zip(A[i1:i2], B[j1:j2])
            continue
        if same_text:
            out += [(b, b) for b in B[j1:j2]]
            continue
        ia = [i for i in range(i1, i2) if i not in gone]
        ib = [j for j in range(j1, j2) if j not in here]
        if loose and ia and ib and len(ia) != len(ib) and all(x[0] == "p" for x in [A[i] for i in ia] + [B[j] for j in ib]):
            merged = (("p", join_lines([A[i][1] for i in ia]), 0), ("p", join_lines([B[j][1] for j in ib]), 0))
            pairs, blocks = [(ia[0], ib[0])], {(ia[0], ib[0]): merged}
        else:
            pairs = pair(ia, ib, lambda i, j: block_sim(A[i], B[j]), lambda i, j: A[i][0] == B[j][0])
            blocks = {}
        ga, hb = [i for i in range(i1, i2) if i in gone], [j for j in range(j1, j2) if j in here]
        for i, j in pairs:  # 佔位塊照原本的位置插回去
            while ga and i is not None and ga[0] < i:
                out.append(((GONE, gone[ga.pop(0)]), None))
            while hb and j is not None and hb[0] < j:
                out.append((None, (HERE, here[hb.pop(0)])))
            out.append(blocks.get((i, j)) or (None if i is None else A[i], None if j is None else B[j]))
        out += [((GONE, gone[i]), None) for i in ga] + [(None, (HERE, here[j])) for j in hb]
    return out


# ---- 產生 HTML ----

class Page:
    def __init__(self):
        self.changes = []  # (種類, 位置, 前, 後)
        self.notes = []
        self.has_doc = False

    def add(self, where, before, after, kind="text"):
        self.changes.append((kind, where, before, after))
        return len(self.changes)

    def mark(self, n):
        return '<a class="no" href="#c%d">%d</a>' % (n, n)

    def tally(self):
        counts = [(name, sum(c[0] == k for c in self.changes)) for k, name in KINDS]
        shown = ["%s %d" % (name, n) for name, n in counts if n or (name == "文字與表格" and self.has_doc)]
        return "共 %d 處（%s）" % (len(self.changes), "、".join(shown)) if shown else "共 0 處"

    def table(self, a, b, ti):
        """回傳 (HTML, 有沒有改)。a 或 b 為 None 表示整張表新增或刪除。"""
        if a is None or b is None:
            n = self.add("表 %d（整張%s）" % (ti, "新增" if b else "刪除"), "" if b else flat(a), flat(b) if b else "")
            body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % esc(c) for c in r) for r in (b or a)[1])
            return '<div class="tbl chg %s" id="c%d">%s<div class="tw"><table>%s</table></div></div>' % (
                "add" if b else "del", n, self.mark(n), body), True
        out, ia, ib, changed = [], 0, 0, False
        rows = align_rows(a[1], b[1])
        ha, hb, cols, whole = (a[1] or [[]])[0], (b[1] or [[]])[0], [], {}
        if len(ha) != len(hb):  # 插了欄或刪了欄：照表頭把欄對齊，整欄算一處；None 是那一邊沒有這一欄
            sm = difflib.SequenceMatcher(None, [norm(c) for c in ha], [norm(c) for c in hb], autojunk=False)
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                paired = tag == "equal" or i2 - i1 == j2 - j1
                cols += zip(range(i1, i2), range(j1, j2)) if paired else [(i, None) for i in range(i1, i2)] + [(None, j) for j in range(j1, j2)]
            for i, j in [c for c in cols if None in c]:
                side, k = (a, i) if j is None else (b, j)
                text = " | ".join(r[k] for r in side[1] if len(r) == len(side[1][0]))
                whole[i, j] = [self.add("表 %d（整欄%s）「%s」" % (ti, "刪除" if j is None else "新增", side[1][0][k]),
                                        text if j is None else "", "" if j is None else text), True]

        def fits(x, y):
            return whole and len(x) == len(ha) and len(y) == len(hb)
        # 配成對但格數不同、又對不上表頭的兩列沒辦法逐格比，拆成一刪一增
        for x, y in [q for x, y in rows for q in ([(x, None), (None, y)] if x and y and len(x) != len(y) and not fits(x, y) else [(x, y)])]:
            ia, ib = ia + bool(x), ib + bool(y)
            if x and y:
                cells, hit = [], False
                for i, j in cols if fits(x, y) else [(k, k) for k in range(min(len(x), len(y)))]:
                    if i is None or j is None:  # 整欄新增或刪除：編號標在最上面那一格
                        n, first = whole[i, j]
                        whole[i, j][1], hit = False, hit or first
                        cells.append('<td class="chg %s"%s>%s%s</td>' % ("del" if j is None else "add", ' id="c%d"' % n if first else "",
                                                                        self.mark(n) if first else "", esc(x[i] if j is None else y[j])))
                        continue
                    u, v = x[i], y[j]
                    if norm(u) == norm(v):
                        cells.append("<td>%s</td>" % esc(v))
                    else:
                        n = self.add("表 %d 列 %d 欄 %d「%s」" % (ti, ib, j + 1, (hb + [""] * (j + 1))[j]), u, v)
                        cells.append('<td class="chg" id="c%d">%s%s</td>' % (n, self.mark(n), inline(u, v)[2]))
                        hit = True
                out.append('<tr%s>%s</tr>' % ("" if hit or ib == 1 else ' class="same"', "".join(cells)))
                changed = changed or hit
            else:
                row = y or x
                n = self.add("表 %d 列 %d（整列%s）" % (ti, ib if y else ia, "新增" if y else "刪除"),
                             "" if y else " | ".join(x), " | ".join(y) if y else "")
                cells = "".join("<td>%s</td>" % esc(c) for c in row)
                out.append('<tr class="chg %s" id="c%d"><td>%s</td>%s</tr>' % ("add" if y else "del", n, self.mark(n), cells))
                changed = True
        return '<div class="tbl"><div class="tw"><table>%s</table></div></div>' % "".join(out), changed

    def doc(self, A, B, loose=False):
        items, ti, moves, landed = [], 0, {}, {}  # items：(HTML, 有沒有改, 標題層級)
        for a, b in align_blocks(A, B, loose, moves):
            blk = b or a
            if blk[0] == GONE:
                items.append(('<p class="was">原本在這裡的一段搬到了%s：%s</p>' % (SLOT % blk[1], esc(clip(moves[blk[1]][0][1], 40))), True, 0))
                continue
            moved = blk[1] if blk[0] == HERE else 0  # 搬到這裡的那一段的編號
            if moved:
                a, b = moves[moved]
                blk = b
            if blk[0] == "t":
                ti += 1
                items.append(self.table(a, b, ti) + (0,))
                continue
            tag = "h%d" % min(blk[2] + 2, 6) if blk[2] else "p"
            same = a and b and text_key(a) == text_key(b)
            if same and not moved:
                items.append(("<%s>%s</%s>" % (tag, esc(b[1]), tag), False, blk[2]))
                continue
            where = "段落" if not moved else "段落移位（文字沒變）" if same else "段落移位並修改"
            n = self.add(where, a[1] if a else "", b[1] if b else "")
            body = inline(a[1], b[1])[2] if a and b else esc(blk[1])
            cls = "chg mov" if moved else "chg" if a and b else "chg add" if b else "chg del"
            if moved:
                landed[moved] = n
                body = '<span class="tag">移位</span>' + body
            items.append(('<%s class="%s" id="c%d">%s%s</%s>' % (tag, cls, n, self.mark(n), body, tag), True, blk[2]))
        keep, level = [False] * len(items), 0  # 留下有改動的那幾節的標題
        for i in range(len(items) - 1, -1, -1):
            if items[i][1]:
                keep[i], level = True, 7
            elif items[i][2] and items[i][2] < level:
                keep[i], level = True, items[i][2]
        out, same = [], []
        for (h, _, _), k in zip(items + [("", 0, 0)], keep + [True]):
            if k and same:
                out.append('<div class="same" data-n="%d">%s</div>' % (len(same), "".join(same)))
                same = []
            (out if k else same).append(h)
        text = "".join(out)
        for k, n in landed.items():
            text = text.replace(SLOT % k, '<a href="#c%d">第 %d 處</a>' % (n, n))
        return text

    def code(self, A, B, only, label):
        rows = align_blocks(A, B)
        hot = [i for i, (a, b) in enumerate(rows) if not (a and b and a[1] == b[1])]
        hunks, nums, out = [], [(0, 0)], []
        for i in hot:
            if hunks and i - hunks[-1][1] <= 2 * CONTEXT:
                hunks[-1][1] = i
            else:
                hunks.append([i, i])
        for a, b in rows:
            nums.append((nums[-1][0] + bool(a), nums[-1][1] + bool(b)))
        del nums[0]
        for bad in [k for k in only or [] if not 1 <= k <= len(hunks)]:
            raise Fail("「%s」的 only 寫了第 %s 段，這個檔只有 %d 段改動" % (label, bad, len(hunks)))
        for h, (first, last) in enumerate(hunks, 1):
            if only and h not in only:
                continue
            lines, old, new = [], [], []
            for i in range(max(first - CONTEXT, 0), min(last + CONTEXT + 1, len(rows))):
                a, b = rows[i]
                if a and b and a[1] == b[1]:
                    # 沒改的行帶兩個行號：合併和「改後」那一欄顯示新檔的，並排的「改前」那一欄顯示舊檔的
                    lines.append('<i class="o">%4d  </i><i>%4d  </i>%s\n' % (nums[i][0], nums[i][1], esc(b[1])))
                    continue
                x, y, _ = inline(a[1], b[1]) if a and b else (esc(a[1]) if a else "", esc(b[1]) if b else "", "")
                if a:
                    old.append(a[1])
                    lines.append('<span class="del"><i>%4d -</i>%s</span>' % (nums[i][0], x))
                if b:
                    new.append(b[1])
                    lines.append('<span class="add"><i>%4d +</i>%s</span>' % (nums[i][1], y))
            n = self.add("%s 第 %d 段（第 %d 行起）" % (label, h, nums[first][1]), "\n".join(old), "\n".join(new), "code")
            out.append('<div class="code chg" id="c%d">%s<pre>%s</pre></div>' % (n, self.mark(n), "".join(lines)))
        hidden = len(hunks) - len(only) if only else 0
        if hidden:
            self.notes.append("「%s」另有 %d 段改動沒有列出" % (label, hidden))
            out.append('<p class="note">這個檔另有 %d 段改動沒有列出。</p>' % hidden)
        return "".join(out)

    def visual(self, before, after, label, how, numbered=True, cap=True):
        """cap=False：這一節的小標已經是 label，圖上面不再重複一次。"""
        pair_html = '<div class="pair">%s%s</div><p class="note how">取得方式：%s</p>' % (
            media(before, "改前"), media(after, "改後"), esc(how))
        if not numbered:
            return '<div class="vis"><p class="cap">%s</p>%s</div>' % (esc(label), pair_html)
        n = self.add("畫面：%s" % label, "", "", "visual")
        head = '<p class="cap">%s%s</p>' % (self.mark(n), esc(label)) if cap else self.mark(n)
        return '<div class="vis chg" id="c%d">%s%s</div>' % (n, head, pair_html)

    def pdf_pages(self, before, after, label, numbered):
        """比兩份 PDF 每一頁的畫面，回傳有差異的頁的並排 HTML。"""
        fitz = fitz_module()
        da, db = fitz.open(str(before)), fitz.open(str(after))
        tmp, out, more = Path(tempfile.mkdtemp(prefix="diffpage-")), [], 0
        for i in range(max(len(da), len(db))):
            pa, pb = (d[i] if i < len(d) else None for d in (da, db))
            if pa and pb:
                ga, gb = (p.get_pixmap(dpi=40, colorspace=fitz.csGRAY) for p in (pa, pb))
                differ = sum(abs(u - v) > 32 for u, v in zip(ga.samples, gb.samples)) / max(len(ga.samples), 1)
                if (ga.width, ga.height) == (gb.width, gb.height) and differ < 0.002:
                    continue
            more += len(out) >= 6
            if len(out) >= 6:
                continue
            figs = [p and tmp / ("%s-%d.png" % (side, i + 1)) for side, p in (("before", pa), ("after", pb))]
            for f, p in zip(figs, (pa, pb)):
                if p:
                    p.get_pixmap(dpi=110).save(str(f))
            out.append(self.visual(figs[0], figs[1], "%s 第 %d 頁的畫面" % (label, i + 1),
                                   "PyMuPDF 以 110 dpi 把兩份 PDF 的這一頁轉成圖", numbered))
        if more:
            self.notes.append("「%s」另有 %d 頁畫面不同，沒有放進頁面" % (label, more))
            out.append('<p class="note">另有 %d 頁畫面不同，沒有放進來。</p>' % more)
        return "".join(out)


def clip(text, n):
    text = norm(text)
    return text if len(text) <= n else text[:n] + "…"


def media(path, side):
    if path is None:
        return "<figure><figcaption>%s：沒有</figcaption></figure>" % side
    kind = mimetypes.guess_type(path.name)[0] or "image/png"
    uri = "data:%s;base64,%s" % (kind, base64.b64encode(path.read_bytes()).decode())
    tag = '<video controls muted src="%s"></video>' if kind.startswith("video") else '<img alt="%s" src="%%s">' % side
    return "<figure><figcaption>%s</figcaption>%s</figure>" % (side, tag % uri)


def inside(base, rel, label):
    """part 裡的路徑：要在 DIR 裡面，而且檔案存在。"""
    if not rel:
        return None
    path = (base / rel).resolve()
    if base.resolve() not in path.parents:
        raise Fail("「%s」的 %s 不在 %s 裡面：先把它複製到 before/ 或 after/ 再比。"
                   "頁面旁要留著這次比的兩邊，原檔不動，下一次「上一次的 diff 與當前的」才接得上" % (label, rel, base))
    if not path.is_file():
        raise Fail("找不到檔案：%s" % path)
    return path


def build(spec, base):
    page, body = Page(), []
    for part in spec.get("parts") or []:
        kind, label = part.get("kind"), part.get("label", "")
        before, after = (inside(base, part.get(k), label) for k in ("before", "after"))
        body.append("<h2>%s</h2>" % esc(label))
        if kind == "sketch":
            src = inside(base, part.get("file"), label)
            if src is None:
                raise Fail("sketch「%s」缺 file：手寫的 HTML 片段放在哪個檔" % label)
            frag = src.read_text(encoding="utf-8")
            if re.search(r"<\s*(script|link|iframe|style)\b|\son\w+\s*=", frag, re.I):
                raise Fail("sketch「%s」只放靜態的 HTML 片段，不放 script、style、link、iframe 和 on… 事件" % label)
            n = page.add("示意：%s" % label, "", "", "sketch")
            body.append('<section class="sketch chg" id="c%d"><p class="cap">%s<span class="tag">示意</span>'
                        '用例子走過前後兩版；這一節是手寫的，不是程式比出來的改動。</p><div class="frag">%s</div></section>'
                        % (n, page.mark(n), frag))
            continue
        if before is None and after is None:
            raise Fail("「%s」前後兩邊都沒有給" % label)
        if kind == "visual":
            if not part.get("how"):
                raise Fail("visual「%s」缺 how：寫出這份證據是怎麼取得的" % label)
            body.append(page.visual(before, after, label, part["how"], cap=False))
            continue
        if part.get("how"):
            body.append('<p class="note how">取得方式：%s</p>' % esc(part["how"]))
        if kind == "code":
            body.append(page.code(read_blocks(before, kind), read_blocks(after, kind), part.get("only"), label))
        elif kind == "doc":
            page.has_doc = True
            count = len(page.changes)
            pdf = bool(before and after and before.suffix.lower() == after.suffix.lower() == ".pdf")
            text = page.doc(read_blocks(before, kind), read_blocks(after, kind), loose=pdf)
            changed = len(page.changes) > count
            shots = page.pdf_pages(before, after, label, numbered=not changed) if pdf else ""
            body.append(text + shots if changed else shots + text)
        else:
            raise Fail("不認得的 kind：%r（可用 doc、code、visual、sketch）" % kind)
    return page, "".join(body)


# 「#4」指第 4 處改動。下面幾種照原樣留著，它們說的是別的東西：\#4、issue/PR/票後面的號碼（可以一串）、&#39; 這種實體、repo#12
REF = re.compile(r"(?P<esc>\\#(?=[0-9]))"
                 r"|(?P<ext>(?:\b(?:issues?|prs?|pull requests?|mrs?|tickets?)|票)\s*[:：]?\s*#[0-9]+(?:\s*(?:[,，、&]|and|和|及)\s*#[0-9]+)*)"
                 r"|(?P<ent>&#x?[0-9A-Fa-f]+;)"
                 r"|(?P<att>(?<=[A-Za-z0-9_/])#[0-9]+)"
                 r"|#(?P<n>[0-9]+)", re.I)


def link(text, total):
    out, pos = [], 0
    for m in REF.finditer(text):  # 在原字串上找，逐段跳脫：先跳脫再找，&#39; 會被當成第 39 處
        out.append(esc(text[pos:m.start()]))
        pos = m.end()
        if m.group("esc"):
            out.append("#")
        elif m.group("n") is None:
            out.append(esc(m.group(0)))
        else:
            n = int(m.group("n"))
            if not 1 <= n <= total:
                raise Fail("#%s 不在改動清單裡（共 %d 處）；要寫字面的 #%s，在 spec.json 裡寫成 \\\\#%s" % ((m.group("n"), total) + (m.group("n"),) * 2))
            out.append('<a href="#c%d">第 %d 處</a>' % (n, n))
    return "".join(out) + esc(text[pos:])


def render(spec, page, body):
    total = len(page.changes)
    scope = spec.get("scope") or {}
    if not (scope.get("before") and scope.get("after")):
        raise Fail("spec 缺 scope.before 或 scope.after：寫明這次比的是哪兩個狀態（哪個 commit、哪個檔、哪個時間點）")
    row = '<div%s><dt>%s</dt><dd>%s</dd></div>'
    top = row % ("", "改前", esc(scope["before"])) + row % ("", "改後", esc(scope["after"]))
    if scope.get("note"):
        top += row % (' class="more"', "備註", esc(scope["note"]))
    lead = '<span class="tally">%s。</span>%s' % (page.tally(), link(spec["lead"], total))
    reasons = []
    for r in spec.get("reasons") or []:
        if not (r.get("source") or r.get("guess")):
            raise Fail("原因「%s」沒有 source；沒有出處就標 \"guess\": true，或拿掉" % r.get("text"))
        text = link(r.get("text", ""), total)
        reasons.append('<li><span class="guess">推測</span>%s</li>' % text if r.get("guess")
                       else '<li>%s<span class="src">來源：%s</span></li>' % (text, esc(r["source"])))
    if reasons:
        body += '<section class="why"><h2>為什麼改</h2><ul class="reasons">%s</ul></section>' % "".join(reasons)
    views = [j if isinstance(j, str) else j.get("text", "") for j in spec.get("judgement") or []]
    if views:
        body += ('<section class="verdict"><h2>我的判斷</h2><p class="note">這一區是看法，不是改動本身；改了什麼以上面算出來的標記為準。</p>'
                 '<ul class="judge">%s</ul></section>' % "".join("<li>%s</li>" % link(v, total) for v in views))
    shell = (Path(__file__).resolve().parent.parent / "assets" / "page.html").read_text(encoding="utf-8")
    return shell.replace("<!--TITLE-->", esc(spec.get("title") or "前後對照")).replace(
        "<!--SCOPE-->", top).replace("<!--LEAD-->", lead).replace("<!--BODY-->", body)


def page_of(folder):
    return folder.parent / (folder.name + ".html")


def new(slug, root):
    home = root / ".scratch" / "before-after"
    home.mkdir(parents=True, exist_ok=True)
    if not (home / ".gitignore").exists():  # 對照頁和兩邊的副本不進使用者的 git status
        (home / ".gitignore").write_text("*\n", encoding="utf-8")
    done = [d for d in home.iterdir() if d.is_dir() and page_of(d).is_file() and (d / "spec.json").is_file()]
    name = time.strftime("%Y%m%d-%H%M") + "-" + (re.sub(r"[^\w-]+", "-", slug).strip("-") or "diff")
    folder, k = home / name, 2
    while folder.exists():
        folder, k = home / ("%s-%d" % (name, k)), k + 1
    for side in ("before", "after"):
        (folder / side).mkdir(parents=True)
    skeleton = {"title": "", "scope": {"before": "", "after": "", "note": ""}, "parts": []}
    (folder / "spec.json").write_text(json.dumps(skeleton, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("這次的資料夾：%s" % folder)
    print("頁面會寫到：%s" % page_of(folder))
    if not done:
        print("上一頁：沒有")
        return 0
    last = max(done, key=lambda d: page_of(d).stat().st_mtime)
    try:
        scope = json.loads((last / "spec.json").read_text(encoding="utf-8-sig")).get("scope") or {}
    except ValueError:
        scope = {}
    print("上一頁：%s" % page_of(last))
    print("上一頁的「後」：%s（%s）" % (last / "after", scope.get("after") or "spec 沒寫"))
    return 0


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # Windows 主控台預設編碼印不出中文
            stream.reconfigure(encoding="utf-8", errors="replace")
    if len(argv) == 3 and argv[1] == "new":
        return new(argv[2], Path.cwd())
    if len(argv) != 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    base = Path(argv[1]).resolve()
    base = base.parent if base.name == "spec.json" else base
    try:
        spec = json.loads((base / "spec.json").read_text(encoding="utf-8-sig"))
        page, body = build(spec, base)
        for n, (_, where, a, b) in enumerate(page.changes, 1):
            print("#%d %s%s" % (n, where, "\n  前：%s\n  後：%s" % (a[:300] or "（無）", b[:300] or "（無）") if a or b else ""))
        print("\n".join(page.notes + [page.tally()]))
        if not spec.get("lead"):
            print("spec 還沒有 lead：補上後重跑才會寫出頁面")
            return 0
        out = page_of(base)
        out.write_text(render(spec, page, body), encoding="utf-8")
        print("已寫出 %s" % out)
        return 0
    except (Fail, OSError, ValueError) as e:
        print("diffpage: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
