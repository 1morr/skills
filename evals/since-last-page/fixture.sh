#!/bin/bash
# 造出「已經有一頁對照，之後又改了一處」的 repo：.scratch/before-after/ 裡留著上一頁、
# 它的 spec.json 和前後兩邊的副本；工作區的 report.docx 比上一頁的「後」多改一處（二十二位→二十三位）。
# 在空的工作資料夾裡跑；不需要參數，沒有輸出。
set -e
tmp="$(mktemp -d)"
python3 - "$tmp" <<'PY'
import sys, zipfile
from xml.sax.saxutils import escape

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
TYPES = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
         '<Default Extension="xml" ContentType="application/xml"/>'
         '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
RELS = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')


def para(text):
    return '<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % escape(text)


def docx(path, blocks):
    body = "".join(para(b) if isinstance(b, str) else "<w:tbl>%s</w:tbl>" % "".join(
        "<w:tr>%s</w:tr>" % "".join("<w:tc>%s</w:tc>" % para(c) for c in row) for row in b) for b in blocks)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/document.xml", '<?xml version="1.0" encoding="UTF-8"?><w:document %s><w:body>%s</w:body></w:document>' % (NS, body))


v0 = ["社區圖書角使用調查報告",
      "本報告整理青楊社區圖書角在春季三個月的使用情況。圖書角設在活動中心二樓，每週開放三天，由六位義工輪流當值。",
      "我們在借書櫃檯放了一本登記簿，請每位借書的居民寫下日期和借閱冊數。另外在四月底發出四十份問卷，收回三十一份。",
      [["月份", "借閱人次", "借出冊數"], ["2 月", "146", "301"], ["3 月", "182", "377"], ["4 月", "169", "352"]],
      "三月的借閱人次最高，和社區舉辦的親子閱讀日有關。",
      "三十一份問卷中，有二十二位受訪者希望增加兒童繪本，有九位希望延長晚上的開放時間。",
      "圖書角的使用量穩定，最大的需求是兒童繪本。我們建議下一季把購書預算的一半用在繪本上。"]
v1 = list(v0)
v1[1] = v1[1].replace("每週開放三天", "每週開放五天")
v1[3] = [list(r) for r in v0[3]]
v1[3][2][1] = "128"
v1[6] = v1[6] + "另外建議把週六的開放時間延長到晚上八點。"
v2 = list(v1)
v2[4] = v2[4].replace("三月的借閱人次最高", "四月的借閱人次最高")
v3 = list(v2)
v3[5] = v3[5].replace("二十二位", "二十三位")
for name, blocks in (("v0", v0), ("v1", v1), ("v2", v2), ("v3", v3)):
    docx("%s/%s.docx" % (sys.argv[1], name), blocks)
PY
g() { git -c user.name=fixture -c user.email=fixture@example.invalid "$@"; }
git init -q -b main
cp "${tmp}/v0.docx" report.docx
g add -A
g commit -q -m "add spring survey report"
cp "${tmp}/v1.docx" report.docx
g commit -q -am "docs: update opening days, march count and conclusion"
last=".scratch/before-after/20260105-1030-report"
mkdir -p "${last}/before" "${last}/after"
printf '*\n' > .scratch/before-after/.gitignore
cp "${tmp}/v0.docx" "${last}/before/report.docx"
cp "${tmp}/v2.docx" "${last}/after/report.docx"
cat > "${last}/spec.json" <<'JSON'
{"title": "report.docx 這次對話的修改",
 "scope": {"before": "動手前：第一個 commit 的 report.docx", "after": "1 月 5 日 10:30 的工作區（含一處未提交的改動）"},
 "lead": "共四處，最該看 #2。",
 "parts": [{"kind": "doc", "label": "report.docx", "before": "before/report.docx", "after": "after/report.docx"}]}
JSON
printf '<!doctype html><title>report.docx 這次對話的修改</title><p>上一次的對照頁（測試用的佔位頁）。</p>\n' > "${last}.html"
cp "${tmp}/v3.docx" report.docx
rm -rf "${tmp}"
