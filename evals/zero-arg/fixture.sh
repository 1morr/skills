#!/bin/bash
# 造出「agent 剛改完一份 docx」的 repo：動手前一個 commit、agent 的一個 commit（三處）、
# 一處還沒提交的改動，另有使用者自己改到一半、和任務無關的 todo.md。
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
for name, blocks in (("v0", v0), ("v1", v1), ("v2", v2)):
    docx("%s/%s.docx" % (sys.argv[1], name), blocks)
PY
g() { git -c user.name=fixture -c user.email=fixture@example.invalid "$@"; }
git init -q -b main
cp "${tmp}/v0.docx" report.docx
printf '# 待辦\n\n- 訂下次義工會議的房間\n- 問印刷店海報報價\n' > todo.md
g add -A
g commit -q -m "add spring survey report"
cp "${tmp}/v1.docx" report.docx
g commit -q -am "docs: update opening days, march count and conclusion"
cp "${tmp}/v2.docx" report.docx
printf '# 待辦\n\n- 訂下次義工會議的房間（改到週四）\n- 問印刷店海報報價\n- 買新的登記簿\n' > todo.md
rm -rf "${tmp}"
