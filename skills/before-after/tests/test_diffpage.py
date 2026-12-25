import contextlib
import importlib.util
import io
import json
import os
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "diffpage.py"
spec = importlib.util.spec_from_file_location("diffpage", SCRIPT)
diffpage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diffpage)

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
SCOPE = {"before": "commit abc1234", "after": "現在的工作區"}


def docx(path, body):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", "<w:document %s><w:body>%s</w:body></w:document>" % (NS, body))


def para(*runs):
    return "<w:p>%s</w:p>" % "".join("<w:r><w:t xml:space=\"preserve\">%s</w:t></w:r>" % r for r in runs)


def table(rows):
    return "<w:tbl>%s</w:tbl>" % "".join(
        "<w:tr>%s</w:tr>" % "".join("<w:tc>%s</w:tc>" % para(c) for c in row) for row in rows)


def run_main(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = diffpage.main(["diffpage.py"] + [str(a) for a in args])
    return code, out.getvalue() + err.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve() / "run"
        self.dir.mkdir()

    def write(self, name, text, newline="\n"):
        (self.dir / name).write_bytes(text.replace("\n", newline).encode("utf-8"))
        return name

    def run_spec(self, **spec):
        """回傳 (結束碼, 印出的文字, 頁面 HTML 或 None)。"""
        spec.setdefault("scope", SCOPE)
        (self.dir / "spec.json").write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        code, text = run_main(self.dir)
        page = diffpage.page_of(self.dir)
        return code, text, page.read_text(encoding="utf-8") if page.exists() else None

    def doc_part(self, before, after):
        return {"kind": "doc", "label": "文件", "before": before, "after": after}

    def diff_text(self, before, after):
        a, b = self.write("a.md", before), self.write("b.md", after)
        return self.run_spec(lead="x", parts=[self.doc_part(a, b)])


class DocxTest(Case):
    def test_marks_changed_words_and_changed_cells_only(self):
        rows = [["Year", "Yt"], ["1986", "79.8"], ["1987", "74.7"]]
        docx(self.dir / "a.docx", para("Weights sum to one (recent first):") + para("Same text") + table(rows))
        rows[1][1] = "81.3"
        docx(self.dir / "b.docx", para("Weights sum to one:") + para("Same ", "text") + table(rows))
        code, text, page = self.run_spec(lead="看 #2", parts=[self.doc_part("a.docx", "b.docx")])
        self.assertEqual(code, 0, text)
        self.assertIn("共 2 處（文字與表格 2）", text)
        self.assertIn("表 1 列 2 欄 2「Yt」", text)
        self.assertIn("共 2 處（文字與表格 2）。", page)
        self.assertIn("<del> (recent first)</del>", page)
        self.assertIn("<del>79.8</del><ins>81.3</ins>", page)
        self.assertEqual(len(re.findall(r'<td class="chg"', page)), 1)
        self.assertEqual(len(re.findall(r'<p class="chg', page)), 1)

    def test_replaced_paragraph_counts_once(self):
        docx(self.dir / "a.docx", para("Keep") + para("Calculation table (rounded to 2 d.p.; values kept in Excel):"))
        docx(self.dir / "b.docx", para("Keep") + para("Calculation table:"))
        code, text, _ = self.run_spec(parts=[self.doc_part("a.docx", "b.docx")])
        self.assertIn("共 1 處", text)

    def test_without_lead_lists_changes_and_writes_nothing(self):
        docx(self.dir / "a.docx", para("old"))
        docx(self.dir / "b.docx", para("new"))
        code, text, page = self.run_spec(parts=[self.doc_part("a.docx", "b.docx")])
        self.assertEqual(code, 0)
        self.assertIn("#1 段落", text)
        self.assertIsNone(page)

    def test_slides_and_sheets_are_sent_to_pdf_first(self):
        self.write("a.pptx", "x")
        self.write("b.pptx", "y")
        code, text, _ = self.run_spec(parts=[self.doc_part("a.pptx", "b.pptx")])
        self.assertEqual(code, 1)
        self.assertIn("轉成 PDF", text)


class MoveTest(Case):
    PARAS = ["第一段講背景，交代這份報告為什麼要寫。", "第二段講方法，說明資料是怎麼收集的。",
             "第三段講結果，列出最重要的三個數字。", "第四段講限制，提醒讀者哪些地方還不確定。"]

    def test_moved_paragraph_is_one_change_not_a_delete_and_an_add(self):
        p = self.PARAS
        code, text, page = self.diff_text("\n\n".join(p), "\n\n".join([p[0], p[2], p[3], p[1]]))
        self.assertEqual(code, 0, text)
        self.assertIn("共 1 處", text)
        self.assertIn("#1 段落移位（文字沒變）", text)
        self.assertEqual(page.count('class="chg mov"'), 1)
        self.assertNotIn('class="chg add"', page)
        self.assertNotIn('class="chg del"', page)
        self.assertRegex(page, r'<p class="was">原本在這裡的一段搬到了<a href="#c1">第 1 處</a>')
        self.assertLess(page.index('class="was"'), page.index('class="chg mov"'))

    def test_moved_and_edited_paragraph_shows_the_edit_where_it_landed(self):
        p = self.PARAS
        edited = p[1].replace("收集", "整理")
        code, text, page = self.diff_text("\n\n".join(p), "\n\n".join([p[1].replace("收集", "整理"), p[0], p[2], p[3]]))
        self.assertIn("#1 段落移位並修改", text)
        self.assertIn("共 1 處", text)
        self.assertIn("<del>收集</del><ins>整理</ins>", page)
        self.assertLess(page.index('class="chg mov"'), page.index('class="was"'))
        self.assertIn(edited[:4], page)

    def test_edit_in_place_next_to_a_move_is_still_an_edit(self):
        p = self.PARAS
        after = [p[0], p[2].replace("三個", "五個"), p[3], p[1]]
        code, text, page = self.diff_text("\n\n".join(p), "\n\n".join(after))
        self.assertIn("共 2 處", text)
        self.assertIn("<del>三</del><ins>五</ins>", page)
        self.assertEqual(page.count('class="chg mov"'), 1)

    def test_swapping_two_neighbours_is_one_move(self):
        p = self.PARAS
        code, text, page = self.diff_text("\n\n".join(p), "\n\n".join([p[0], p[2], p[1], p[3]]))
        self.assertIn("共 1 處", text)
        self.assertEqual(page.count('class="chg mov"'), 1)

    def test_unrelated_new_paragraph_is_not_called_a_move(self):
        p = self.PARAS
        after = [p[0], "完全換成另一句話，和原文沒有關係。", p[3], p[1]]
        code, text, page = self.diff_text("\n\n".join(p), "\n\n".join(after))
        self.assertEqual(page.count('class="chg mov"'), 1)
        self.assertEqual(text.count("段落移位"), 1)


class TextTest(Case):
    def test_markdown_table_is_compared_cell_by_cell(self):
        a = self.write("a.md", "# T\n\n| k | v |\n| --- | --- |\n| x | 1 |\n| y | 2 |\n")
        b = self.write("b.md", "# T\n\n| k | v |\n| --- | --- |\n| x | 1 |\n| y | 3 |\n")
        code, text, page = self.run_spec(lead="看 #1", parts=[self.doc_part(a, b)])
        self.assertIn("表 1 列 3 欄 2", text)
        self.assertIn("<del>2</del><ins>3</ins>", page)

    def test_hash_lines_inside_a_code_fence_are_not_headings(self):
        before = "# 安裝\n\n```sh\n# 先裝依賴\nmake deps\n\n# 再跑\nmake run\n```\n\n結束。\n"
        blocks = diffpage.read_md(before)
        self.assertEqual([b[2] for b in blocks], [1, 0, 0], "圍欄裡的 # 不是標題，空行也不把圍欄切開")
        self.assertIn("# 先裝依賴", blocks[1][1])
        self.assertIn("# 再跑", blocks[1][1])
        code, text, page = self.diff_text(before, before.replace("make run", "make start"))
        self.assertEqual(code, 0, text)
        self.assertEqual(page.count('id="c'), 1)
        self.assertNotRegex(page, r"<h\d[^>]*>\s*(先裝依賴|再跑)")

    def test_indentation_inside_a_code_fence_is_a_change(self):
        before = "# Make\n\n```make\nrun:\n\tpython3 app.py\n```\n"
        code, text, page = self.diff_text(before, before.replace("\tpython3", "    python3"))
        self.assertEqual(code, 0, text)
        self.assertEqual(page.count('id="c'), 1, "圍欄裡 tab 換成空格是真的改動")

    def test_only_a_top_level_marker_opens_or_closes_a_fence(self):
        text = "```md\n    ```\n# 還在圍欄裡\n```\n\n# 真的標題\n"
        self.assertEqual([b[2] for b in diffpage.read_md(text)], [0, 1])
        self.assertEqual([b[2] for b in diffpage.read_md("    ```\n# 標題\n")], [0, 1], "縮四格的不是圍欄")

    def test_a_table_ends_where_a_fence_opens(self):
        text = "| k | v |\n| --- | --- |\n| x | 1 |\n```sh title=\"a|b\"\n# 註解\n```\n"
        blocks = diffpage.read_md(text)
        self.assertEqual([b[0] for b in blocks], ["t", "p"])
        self.assertEqual(len(blocks[0][1]), 2)
        self.assertIn("# 註解", blocks[1][1])

    def test_inserted_column_counts_once_and_other_cells_are_still_compared(self):
        a = self.write("a.md", "| k | v |\n| --- | --- |\n| x | 1 |\n| y | 2 |\n")
        b = self.write("b.md", "| k | new | v |\n| --- | --- | --- |\n| x | p | 1 |\n| y | q | 3 |\n")
        code, text, page = self.run_spec(lead="看 #1", parts=[self.doc_part(a, b)])
        self.assertIn("共 2 處", text)
        self.assertIn("表 1（整欄新增）「new」", text)
        self.assertIn("表 1 列 3 欄 3「v」", text)
        self.assertEqual(page.count('<td class="chg add"'), 3)
        code, text, page = self.run_spec(lead="看 #1", parts=[self.doc_part(b, a)])
        self.assertIn("表 1（整欄刪除）「new」", text)

    def test_line_endings_alone_are_not_a_change(self):
        a = self.write("a.txt", "one\ntwo\n")
        b = self.write("b.txt", "one\ntwo\n", newline="\r\n")
        for kind in ("doc", "code"):
            code, text, _ = self.run_spec(parts=[{"kind": kind, "label": "x", "before": a, "after": b}])
            self.assertIn("共 0 處", text)

    def test_code_only_keeps_listed_hunks_and_numbers_what_is_on_the_page(self):
        lines = ["line %d" % i for i in range(40)]
        a = self.write("a.js", "\n".join(lines))
        lines[3], lines[30] = "changed early", "changed late"
        b = self.write("b.js", "\n".join(lines))
        part = {"kind": "code", "label": "a.js", "before": a, "after": b}
        code, text, _ = self.run_spec(parts=[part])
        self.assertIn("#2 a.js 第 2 段（第 31 行起）", text)
        code, text, page = self.run_spec(lead="看 #1", parts=[dict(part, only=[2])])
        self.assertEqual(code, 0, text)
        self.assertIn("#1 a.js 第 2 段", text)
        self.assertIn("共 1 處（代碼 1）", text)
        self.assertIn("changed late", page)
        self.assertNotIn("changed early", page)
        self.assertIn("另有 1 段改動沒有列出", page)
        self.assertEqual(self.run_spec(parts=[dict(part, only=[3])])[0], 1)

    def test_code_context_lines_carry_both_line_numbers(self):
        lines = ["line %d" % i for i in range(1, 41)]
        a = self.write("a.py", "\n".join(lines))
        del lines[4]
        lines[28] = "changed"  # 舊檔第 30 行，新檔第 29 行
        b = self.write("b.py", "\n".join(lines))
        code, text, page = self.run_spec(lead="x", parts=[{"kind": "code", "label": "a.py", "before": a, "after": b, "only": [2]}])
        self.assertEqual(code, 0, text)
        self.assertIn('<i class="o">  29  </i><i>  28  </i>line 29\n', page, "沒改的行要同時帶舊檔和新檔的行號")
        self.assertIn('<i>  30 -</i>', page)
        self.assertIn('<i>  29 +</i>', page)

    def test_same_text_split_differently_is_unchanged_when_loose(self):
        A = [("p", "Getting there Take the tram.", 0)]
        B = [("p", "Getting there", 0), ("p", "Take the tram.", 0)]
        self.assertTrue(any(a is None or b is None or a != b for a, b in diffpage.align_blocks(A, B)))
        self.assertTrue(all(a == b for a, b in diffpage.align_blocks(A, B, loose=True)))

    def test_reflowed_chinese_text_is_unchanged_when_loose(self):
        A = [("p", diffpage.join_lines(["圖書角每週開放", "三天。"]), 0)]
        B = [("p", diffpage.join_lines(["圖書角每", "週開放三天。"]), 0)]
        self.assertEqual(A, B)
        A = [("p", "圖書角每週開放三天。由六位義工當值。", 0)]
        B = [("p", "圖書角每週開放三天。", 0), ("p", "由六位義工當值。", 0)]
        self.assertTrue(all(a == b for a, b in diffpage.align_blocks(A, B, loose=True)))

    def test_real_change_inside_reflowed_text_is_one_word_level_change(self):
        A = [("p", "Getting there Take the tram to the last stop.", 0)]
        B = [("p", "Getting there", 0), ("p", "Take the bus to the last stop.", 0)]
        pairs = diffpage.align_blocks(A, B, loose=True)
        self.assertEqual(len(pairs), 1)
        self.assertIn("<del>tram</del><ins>bus</ins>", diffpage.inline(pairs[0][0][1], pairs[0][1][1])[2])


def pdf(path, lines):
    """一頁 PDF：lines 是 [(x, y, 文字)]，Helvetica 11pt。"""
    stream = "\n".join("BT /F1 11 Tf %d %d Td (%s) Tj ET" % line for line in lines).encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream)]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref
    Path(path).write_bytes(out)


@unittest.skipUnless(importlib.util.find_spec("pymupdf"), "要 PyMuPDF：uv run --no-project --with pymupdf python3 -m unittest …")
class PdfTest(Case):
    WORDS = "The camp runs for three days and every first year student is welcome to join us at the centre".split()

    def layout(self, name, columns, words=None):
        words = words or self.WORDS
        per = 4 if columns == 1 else 2  # 每行幾個字：兩欄時每行短一半
        rows = [" ".join(words[i:i + per]) for i in range(0, len(words), per)]
        half = -(-len(rows) // columns)
        pdf(self.dir / name, [(72 + (i // half) * 240, 760 - (i % half) * 16, r) for i, r in enumerate(rows)])
        return name

    def test_same_text_in_two_columns_is_no_text_change_and_the_pictures_lead(self):
        a, b = self.layout("a.pdf", 1), self.layout("b.pdf", 2)
        code, text, page = self.run_spec(lead="版面 #1", parts=[self.doc_part(a, b)])
        self.assertEqual(code, 0, text)
        self.assertIn("共 1 處（文字與表格 0、畫面 1）", text)
        self.assertIn('<div class="vis chg" id="c1">', page)
        self.assertLess(page.index('class="vis chg"'), page.index('class="same"'))

    def test_changed_word_in_reflowed_pdf_is_marked_and_pictures_follow_unnumbered(self):
        words = [w.replace("three", "four") for w in self.WORDS]
        a, b = self.layout("a.pdf", 1), self.layout("b.pdf", 2, words)
        code, text, page = self.run_spec(lead="x", parts=[self.doc_part(a, b)])
        self.assertEqual(code, 0, text)
        self.assertIn("共 1 處（文字與表格 1）", text)
        self.assertIn("<del>three</del><ins>four</ins>", page)
        self.assertLess(page.index('id="c1"'), page.index('<div class="vis">'))


class SpecTest(Case):
    def setUp(self):
        super().setUp()
        self.a, self.b = self.write("a.txt", "old\n"), self.write("b.txt", "new\n")
        self.part = self.doc_part(self.a, self.b)

    def test_page_opens_with_the_two_states_compared(self):
        scope = {"before": "commit abc1234（動手前）", "after": "現在的工作區", "note": "沒列入 todo.md"}
        code, text, page = self.run_spec(lead="x", scope=scope, parts=[self.part])
        self.assertEqual(code, 0, text)
        top = page[page.index("<body>"):page.index("<main>")]
        self.assertIn("<dt>改前</dt><dd>commit abc1234（動手前）</dd>", top)
        self.assertIn("<dt>改後</dt><dd>現在的工作區</dd>", top)
        self.assertIn("沒列入 todo.md", top)
        self.assertLess(top.index("<dt>改前</dt>"), top.index('class="lead"'), "比的是哪兩個狀態要排在開頭那句話前面")
        self.assertIn("已寫出 %s" % diffpage.page_of(self.dir), text)

    def test_page_is_not_written_without_scope(self):
        code, text, page = self.run_spec(lead="x", scope={"before": "x"}, parts=[self.part])
        self.assertEqual(code, 1)
        self.assertIn("scope", text)
        self.assertIsNone(page)

    def test_inputs_must_be_copied_next_to_the_page(self):
        outside = self.dir.parent / "elsewhere.txt"
        outside.write_text("x", encoding="utf-8")
        for path in (str(outside), "../elsewhere.txt"):
            code, text, _ = self.run_spec(parts=[self.doc_part(path, self.b)])
            self.assertEqual(code, 1)
            self.assertIn("複製到 before/ 或 after/", text)

    def test_visual_needs_how_and_counts_as_a_stop(self):
        png = self.write("s.png", "x")
        part = {"kind": "visual", "label": "首頁", "before": png, "after": png}
        code, text, page = self.run_spec(lead="x", parts=[part])
        self.assertEqual(code, 1)
        self.assertIn("how", text)
        code, text, page = self.run_spec(lead="看 #1", parts=[dict(part, how="Chrome 1280x800")])
        self.assertEqual(code, 0, text)
        self.assertIn("共 1 處（畫面 1）", text)
        self.assertIn('<div class="vis chg" id="c1">', page)
        self.assertIn("取得方式：Chrome 1280x800", page)
        self.assertIn("data:image/png;base64,", page)

    def test_text_count_is_stated_even_when_only_the_picture_differs(self):
        png = self.write("s.png", "x")
        same = self.doc_part(self.a, self.a)
        shot = {"kind": "visual", "label": "版面", "before": png, "after": png, "how": "h"}
        code, text, page = self.run_spec(lead="x", parts=[shot, same])
        self.assertIn("共 1 處（文字與表格 0、畫面 1）。", page)

    def test_sketch_is_labelled_and_stays_static(self):
        self.write("walk.html", "<table><tr><th>金額</th><th>前</th><th>後</th></tr></table>")
        part = {"kind": "sketch", "label": "兩個金額各怎麼走", "file": "walk.html"}
        code, text, page = self.run_spec(lead="看 #2", parts=[self.part, part])
        self.assertEqual(code, 0, text)
        self.assertIn("#2 示意：兩個金額各怎麼走", text)
        self.assertRegex(page, r'<section class="sketch chg" id="c2">.*<span class="tag">示意</span>')
        self.write("walk.html", "<p onclick='x()'>hi</p>")
        self.assertEqual(self.run_spec(lead="x", parts=[part])[0], 1)

    def test_reason_needs_source_or_guess(self):
        code, text, _ = self.run_spec(lead="x", parts=[self.part], reasons=[{"text": "因為 A"}])
        self.assertEqual(code, 1)
        self.assertIn("source", text)
        reasons = [{"text": "因為 A", "source": "commit abc1234"}, {"text": "可能 B", "guess": True}]
        code, text, page = self.run_spec(lead="x", parts=[self.part], reasons=reasons)
        self.assertEqual(code, 0, text)
        self.assertIn("來源：commit abc1234", page)
        self.assertIn("推測", page)

    def test_judgement_gets_its_own_labelled_section_after_the_changes(self):
        code, text, page = self.run_spec(lead="x", parts=[self.part], judgement=["#1 值得學"])
        self.assertEqual(code, 0, text)
        self.assertLess(page.index('id="c1"'), page.index("<h2>我的判斷</h2>"))
        self.assertRegex(page, r'<section class="verdict"><h2>我的判斷</h2><p class="note">這一區是看法.*<ul class="judge"><li><a href="#c1">第 1 處</a> 值得學</li>')

    def test_lead_cannot_point_at_a_change_that_does_not_exist(self):
        code, text, _ = self.run_spec(lead="看 #7", parts=[self.part])
        self.assertEqual(code, 1)
        self.assertIn("#7", text)

    def test_issue_and_pr_numbers_are_not_links_to_changes(self):
        lead = "#1 修掉 issue #1，對應 PR #42 和 acme/app#1；字面的 \\#1 照原樣"
        code, text, page = self.run_spec(lead=lead, parts=[self.part])
        self.assertEqual(code, 0, text)
        top = page[page.index('class="lead"'):page.index("<main>")]
        self.assertEqual(top.count('href="#c1"'), 1, "只有單獨寫的 #1 指到第 1 處")
        self.assertIn("issue #1，對應 PR #42 和 acme/app#1；字面的 #1 照原樣", top)

    def test_entities_lists_and_odd_digits_in_the_lead(self):
        lead = "it&#39;s #01；issue: #42、PRs #1, #2 和 #3；全形 #１２"
        code, text, page = self.run_spec(lead=lead, parts=[self.part])
        self.assertEqual(code, 0, text)
        top = page[page.index('class="lead"'):page.index("<main>")]
        self.assertEqual(top.count('href="#c'), 1)
        self.assertIn('<a href="#c1">第 1 處</a>', top)
        self.assertIn("it&amp;#39;s", top)
        self.assertIn("issue: #42、PRs #1, #2 和 #3；全形 #１２", top)

    def test_bad_number_says_how_to_write_a_literal_one(self):
        code, text, _ = self.run_spec(lead="見 #42", parts=[self.part])
        self.assertEqual(code, 1)
        self.assertIn("\\\\#42", text, "spec.json 是 JSON，反斜線要寫兩個")

    def test_missing_file_is_reported(self):
        code, text, _ = self.run_spec(parts=[self.doc_part("nope.txt", self.b)])
        self.assertEqual(code, 1)
        self.assertIn("nope.txt", text)

    def test_content_is_escaped(self):
        b = self.write("c.txt", "<script>alert(1)</script>\n")
        code, text, page = self.run_spec(lead="x", parts=[self.doc_part(self.a, b)])
        self.assertNotIn("<script>alert(1)", page)


class NewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(str(self.root))

    def folder(self, text):
        return Path(re.search(r"這次的資料夾：(.+)", text).group(1))

    def test_new_makes_a_dated_folder_that_git_ignores(self):
        code, text = run_main("new", "report 修訂")
        self.assertEqual(code, 0, text)
        folder = self.folder(text)
        self.assertRegex(folder.name, r"^\d{8}-\d{4}-report-修訂$")
        self.assertEqual(folder.parent, self.root / ".scratch" / "before-after")
        self.assertTrue((folder / "before").is_dir() and (folder / "after").is_dir())
        self.assertEqual((folder.parent / ".gitignore").read_text(), "*\n")
        self.assertIn("頁面會寫到：%s.html" % folder, text)
        self.assertIn("上一頁：沒有", text)
        self.assertNotEqual(self.folder(run_main("new", "report 修訂")[1]), folder)

    def test_new_points_at_the_last_page_and_its_after_side(self):
        first = self.folder(run_main("new", "one")[1])
        (first / "before" / "a.txt").write_text("old\n", encoding="utf-8")
        (first / "after" / "a.txt").write_text("new\n", encoding="utf-8")
        spec = {"scope": {"before": "commit abc1234", "after": "12/22 01:30 的工作區"}, "lead": "x",
                "parts": [{"kind": "doc", "label": "a", "before": "before/a.txt", "after": "after/a.txt"}]}
        (first / "spec.json").write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        self.folder(run_main("new", "abandoned")[1])  # 沒寫出頁面的不算上一頁
        self.assertEqual(run_main(first)[0], 0)
        code, text = run_main("new", "two")
        self.assertIn("上一頁：%s.html" % first, text)
        self.assertIn("上一頁的「後」：%s（12/22 01:30 的工作區）" % (first / "after"), text)


if __name__ == "__main__":
    unittest.main()
