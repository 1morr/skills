#!/bin/bash
# 造兩份文字完全相同的單頁 PDF：handout-v1.pdf 單欄、handout-v2.pdf 雙欄。
# 在空的工作資料夾裡跑；不需要參數，沒有輸出。
set -e
python3 - <<'PY'
import textwrap

TITLE = "Orientation Camp Notes"
PARAS = [
    "The orientation camp runs from the twenty-third to the twenty-fifth of August at the outdoor centre by the reservoir, and every first-year student is welcome to join.",
    "On the first day we meet at the main gate at two in the afternoon and travel together by coach. Groups of eight to ten are formed on arrival, each led by two senior students.",
    "The second day covers an orienteering race, a kayaking taster and a campfire in the evening. Please bring sports shoes, a change of clothes, sunscreen and a water bottle.",
    "Groups present what they made on the third morning. Lunch is served at the centre and the coach is back on campus by about three in the afternoon.",
    "The fee is three hundred and eighty dollars and covers transport, lodging and meals. Sign up before the tenth of August; there are one hundred and twenty places.",
]


def page(columns):
    """回傳一頁的內容串流：標題一行，內文照欄數折行後由上往下、由左往右排。"""
    width, gap, left, top, lead = 451.0, 24.0, 72.0, 730.0, 16
    col_w = (width - gap * (columns - 1)) / columns
    lines = []
    for p in PARAS:
        lines += textwrap.wrap(p, int(col_w / 5.6)) + [None]  # None 是段落之間的空行
    per_col = -(-len(lines) // columns)
    out = ["BT /F1 18 Tf %.1f 780 Td (%s) Tj ET" % (left, TITLE)]
    for i, text in enumerate(lines):
        if text:
            x, y = left + (i // per_col) * (col_w + gap), top - (i % per_col) * lead
            out.append("BT /F1 11 Tf %.1f %.1f Td (%s) Tj ET" % (x, y, text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")))
    return "\n".join(out).encode("latin-1")


def pdf(path, columns):
    stream = page(columns)
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream)]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    open(path, "wb").write(out)


pdf("handout-v1.pdf", 1)
pdf("handout-v2.pdf", 2)
PY
