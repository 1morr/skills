"""在真的瀏覽器裡操作閱讀器：每按一次都檢查目標真的在畫面上，不只看計數有沒有變。"""
import contextlib
import html
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE.parent / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


diffpage, check = load("diffpage"), load("check")

PROBE = """<!doctype html><meta charset="utf-8"><body>%s<pre id="result"></pre><script>
function drive(f) {
  var w = f.contentWindow, d = f.contentDocument, log = { width: +f.width };
  var bar = d.getElementById("bar"), pos = d.getElementById("pos"), heads = d.querySelector(".colhead");
  var marks = [].slice.call(d.querySelectorAll("main .chg[id]"));
  function seen(el) { return el.getClientRects().length > 0; }
  function floor() { return Math.max(bar.getBoundingClientRect().bottom, seen(heads) ? heads.getBoundingClientRect().bottom : 0); }
  /* 並排時原本那一塊收起來，畫面上是拆出來的那一列，或那一列裡的同一格 */
  function shown(el) {
    if (seen(el)) return el;
    var alts = [].filter.call(d.querySelectorAll('main [data-c="' + el.id + '"]'), seen), a = alts[alts.length - 1];
    return !a ? el : a.parentNode.classList.contains("row") ? a.parentNode : a;
  }
  function top(el) { return shown(el).getBoundingClientRect().top; }
  /* 離工具列（並排時含欄頭）下緣多遠：讀的人看到的位置 */
  function depth(el) { return top(el) - floor(); }
  function click(id) { d.getElementById(id).click(); }
  function press(attr, value) { d.querySelector("[" + attr + '="' + value + '"]').click(); }
  function pressed(attr) { return d.querySelector("[" + attr + '][aria-pressed="true"]').getAttribute(attr); }
  function key(k) { d.dispatchEvent(new w.KeyboardEvent("keydown", { key: k, bubbles: true })); }
  /* 目標左上角那一點上，最上層的元素是不是目標自己：被工具列或欄頭蓋住就不是 */
  function uncovered(el) {
    var r = el.getBoundingClientRect(), hit = d.elementFromPoint(r.left + Math.min(r.width / 2, 40), r.top + Math.min(r.height / 2, 10));
    return !!hit && (el.contains(hit) || hit.contains(el));
  }
  function state() {
    var now = d.querySelector(".now"), el = now ? shown(now) : null, r = el ? el.getBoundingClientRect() : null;
    return { now: now ? now.id : null, pos: pos.textContent, top: r && r.top, bottom: r && r.bottom,
             floor: floor(), height: w.innerHeight, y: w.scrollY, uncovered: !!el && uncovered(el) };
  }
  function after(act) { act(); return state(); }
  function under_bar(el) { w.scrollBy(0, top(el) - floor() - 2); }
  log.count = marks.length;
  log.start = pos.textContent;
  log.next = marks.map(function () { return after(function () { click("next"); }); });
  log.wrap = after(function () { click("next"); });
  log.prev = after(function () { click("prev"); });
  log.keys = ["n", "j", "p", "k"].map(function (k) { return after(function () { key(k); }); });
  w.scrollTo(0, 0);
  log.from_top = after(function () { click("next"); });
  w.scrollTo(0, d.documentElement.scrollHeight);
  log.above = marks.filter(function (el) { return shown(el).getBoundingClientRect().bottom <= floor(); }).length;
  log.from_bottom = after(function () { click("prev"); });
  log.link = after(function () { d.querySelector('.lead a[href="#c3"]').click(); });

  var para = marks.filter(function (el) { return el.tagName === "P"; })[2], t0;
  under_bar(para);
  t0 = depth(para);
  log.hold = [["data-scope", "all"], ["data-view", "split"], ["data-scope", "changes"], ["data-view", "merged"]].map(function (b) {
    press(b[0], b[1]);
    return { did: b[1], body: d.body.className, moved: depth(para) - t0, seen: seen(shown(para)), pressed: pressed(b[0]) };
  });

  /* 讀的是一段沒改的文字：切並排、切回來，它都留在原位 */
  press("data-scope", "all");
  var plain = [].filter.call(d.querySelectorAll("main .same > p"), seen)[20];
  under_bar(plain);
  t0 = plain.getBoundingClientRect().top - floor();
  press("data-view", "split");
  var twin = seen(plain) ? plain : plain.nextElementSibling;
  log.plain = [{ moved: twin.getBoundingClientRect().top - floor() - t0, seen: seen(twin), sides: twin.querySelectorAll(".side").length }];
  press("data-view", "merged");
  log.plain.push({ moved: plain.getBoundingClientRect().top - floor() - t0, seen: seen(plain) });
  press("data-scope", "changes");

  press("data-view", "split");
  var row = shown(para), sides = row.querySelectorAll(".side");
  log.split = { sides: sides.length, before_del: sides[0].querySelectorAll("del").length, before_ins: sides[0].querySelectorAll("ins").length,
                after_del: sides[1].querySelectorAll("del").length, after_ins: sides[1].querySelectorAll("ins").length,
                cell: marks.filter(function (el) { return el.tagName === "TD"; }).map(function (el) { return seen(shown(el)) && !seen(el); }),
                was: [].map.call(d.querySelector("main p.was").nextElementSibling.querySelectorAll(".side"), function (x) { return x.textContent.trim(); }) };
  /* 第二段代碼在並排時，兩欄各自看得到的行號 */
  log.code_numbers = [].map.call(shown(marks.filter(function (el) { return el.classList.contains("code"); })[1]).querySelectorAll(".side"), function (s) {
    return [].filter.call(s.querySelectorAll("pre i"), seen).map(function (i) { return parseInt(i.textContent, 10); });
  });
  log.side_walk = marks.map(function () { return after(function () { click("next"); }); });
  press("data-view", "merged");

  press("data-scope", "all");
  var fold = [].slice.call(d.querySelectorAll("div.same")).filter(function (x) { return x.querySelectorAll(":scope > p").length > 4; })[0];
  var inner = fold.querySelectorAll(":scope > p")[3];
  under_bar(inner);
  t0 = top(inner);
  press("data-scope", "changes");
  log.fold = { moved: fold.getBoundingClientRect().top - t0, hidden: !seen(inner) };
  t0 = fold.getBoundingClientRect().top;
  fold.click();
  log.unfold = { moved: fold.getBoundingClientRect().top - t0, open: seen(inner) };
  log.end = [pressed("data-scope"), pressed("data-view")];

  var root = d.documentElement;
  log.theme = [root.getAttribute("data-theme")];
  click("theme");
  log.theme.push(root.getAttribute("data-theme"), w.getComputedStyle(d.body).color);
  click("theme");
  log.theme.push(root.getAttribute("data-theme"), w.getComputedStyle(d.body).color);

  /* 自己捲動：捲動事件平常晚一步才到，這裡直接送出，讓下面讀到的是捲完之後的計數 */
  function scrolled(move) { move(); w.dispatchEvent(new w.Event("scroll")); return state(); }
  log.link_again = after(function () { d.querySelector('.lead a[href="#c3"]').click(); });
  log.nudged = scrolled(function () { w.scrollBy(0, 6); });
  log.to_top = scrolled(function () { w.scrollTo(0, 0); });
  log.to_fifth = scrolled(function () { under_bar(marks[4]); });
  log.then_next = after(function () { click("next"); });
  log.to_end = scrolled(function () { w.scrollTo(0, root.scrollHeight); });
  log.last_in_view = marks.filter(function (el) { return seen(shown(el)) && shown(el).getBoundingClientRect().top < w.innerHeight; }).length;
  return log;
}
addEventListener("load", function () {
  var out = [];
  document.querySelectorAll("iframe").forEach(function (f) {
    try { out.push(drive(f)); } catch (e) { out.push({ width: +f.width, error: String(e && e.stack || e) }); }
  });
  document.getElementById("result").textContent = JSON.stringify(out);
});
</script>"""


def build_page(folder):
    """造一份夠長的頁面：改字、搬動、表格、代碼兩段、示意各有，沒改動的段落多到要捲。"""
    paras = ["第 %d 段。這一段用來把頁面撐長，內容是自造的說明文字，講的是圖書角第 %d 週的值班安排。" % (i, i) for i in range(1, 61)]
    rows = ["| 月份 | 人次 |", "| --- | --- |"] + ["| %d 月 | %d |" % (m, 100 + m) for m in range(1, 9)]
    before = paras[:30] + ["\n".join(rows)] + paras[30:]
    after = list(paras)
    after[4] = after[4].replace("值班安排", "開放時間")
    after[17] = after[17].replace("自造的", "新寫的")
    after[41] = after[41].replace("圖書角", "閱覽室")
    after[55] = after[55] + "另外補一句。"
    after.insert(48, after.pop(24))
    after = after[:29] + ["\n".join(rows).replace("| 5 月 | 105 |", "| 5 月 | 150 |")] + after[29:]
    code = ["line %d" % i for i in range(1, 81)]
    (folder / "a.md").write_text("\n\n".join(before), encoding="utf-8")
    (folder / "b.md").write_text("\n\n".join(after), encoding="utf-8")
    (folder / "a.js").write_text("\n".join(code), encoding="utf-8")
    code[9], code[59] = "line 10 changed", "line 60 changed"
    code.insert(10, "line 10b, new")  # 多一行：之後每一行在新檔的行號都比舊檔多 1
    (folder / "b.js").write_text("\n".join(code), encoding="utf-8")
    (folder / "walk.html").write_text("<table><tr><th>例子</th><th>前</th><th>後</th></tr><tr><td>甲</td><td>1</td><td>2</td></tr></table>", encoding="utf-8")
    spec = {"title": "閱讀器測試", "scope": {"before": "a", "after": "b"}, "lead": "先看 #3 和 #5。",
            "parts": [{"kind": "doc", "label": "文件", "before": "a.md", "after": "b.md"},
                      {"kind": "code", "label": "x.js", "before": "a.js", "after": "b.js"},
                      {"kind": "sketch", "label": "示意", "file": "walk.html"}],
            "judgement": ["#1 合理。"]}
    (folder / "spec.json").write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        assert diffpage.main(["diffpage.py", str(folder)]) == 0
    return diffpage.page_of(folder).read_text(encoding="utf-8")


def drive(browser, page, sizes):
    frames = "".join('<iframe width="%d" height="%d" srcdoc="%s"></iframe>' % (w, h, html.escape(page, quote=True)) for w, h in sizes)
    tmp = tempfile.mkdtemp(prefix="readertest-")
    try:
        probe = Path(tmp) / "probe.html"
        probe.write_text(PROBE % frames, encoding="utf-8")
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
               "--user-data-dir=" + os.path.join(tmp, "profile"), "--window-size=1600,1000",
               "--virtual-time-budget=8000", "--dump-dom", probe.as_uri()]
        run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
        m = re.search(r'<pre id="result">(\[.*?\])</pre>', run.stdout.decode("utf-8", "replace"), re.S)
        if not m:
            raise unittest.SkipTest("瀏覽器沒有回傳結果（結束碼 %s）" % run.returncode)
        return json.loads(html.unescape(m.group(1)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(check.find_browser(), "這台機器沒有 Chrome、Edge 或 Chromium")
class ReaderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name).resolve() / "run"
        folder.mkdir()
        cls.logs = drive(check.find_browser(), build_page(folder), [(1440, 800), (390, 700)])

    def at_each_width(self, verify):
        for log in self.logs:
            with self.subTest(width=log["width"]):
                self.assertNotIn("error", log, log.get("error"))
                verify(log)

    def assertOnScreen(self, s, msg=""):
        """目標的上緣在工具列下面、沒被蓋住；整個放得進畫面，或太高時貼著工具列。"""
        self.assertIsNotNone(s["now"], msg)
        self.assertGreaterEqual(s["top"], s["floor"] - 1, "%s 被工具列蓋住：%s" % (msg, s))
        self.assertTrue(s["bottom"] <= s["height"] + 1 or s["top"] - s["floor"] < 40, "%s 不在畫面上：%s" % (msg, s))
        self.assertTrue(s["uncovered"], "%s 那個位置上最上層的不是目標：%s" % (msg, s))

    def test_next_walks_every_stop_and_each_one_is_on_screen(self):
        def verify(log):
            n = log["count"]
            self.assertEqual(n, 9)
            self.assertEqual(log["start"], "共 9 處")
            self.assertEqual([s["now"] for s in log["next"]], ["c%d" % i for i in range(1, n + 1)])
            self.assertEqual([s["pos"] for s in log["next"]], ["第 %d 處／共 %d 處" % (i, n) for i in range(1, n + 1)])
            for s in log["next"]:
                self.assertOnScreen(s, "下一處")
            self.assertGreater(len(set(round(s["y"]) for s in log["next"])), n - 3, "頁面幾乎沒有捲動")
        self.at_each_width(verify)

    def test_next_wraps_and_prev_goes_back(self):
        def verify(log):
            self.assertEqual(log["wrap"]["now"], "c1")
            self.assertEqual(log["prev"]["now"], "c%d" % log["count"])
            self.assertOnScreen(log["wrap"])
            self.assertOnScreen(log["prev"])
        self.at_each_width(verify)

    def test_keyboard_moves_the_same_way(self):
        def verify(log):
            n = log["count"]
            self.assertEqual([s["now"] for s in log["keys"]], ["c1", "c2", "c1", "c%d" % n])
            for s in log["keys"]:
                self.assertOnScreen(s, "鍵盤")
        self.at_each_width(verify)

    def test_after_scrolling_away_it_starts_from_what_is_on_screen(self):
        def verify(log):
            self.assertEqual(log["from_top"]["now"], "c1")
            self.assertEqual(log["from_bottom"]["now"], "c%d" % log["above"])
            self.assertOnScreen(log["from_bottom"])
        self.at_each_width(verify)

    def test_link_in_the_lead_jumps_to_that_stop(self):
        def verify(log):
            self.assertEqual(log["link"]["now"], "c3")
            self.assertEqual(log["link"]["pos"], "第 3 處／共 %d 處" % log["count"])
            self.assertOnScreen(log["link"], "開頭的連結")
        self.at_each_width(verify)

    def test_switching_views_keeps_the_reading_position(self):
        def verify(log):
            self.assertEqual([h["body"].split() for h in log["hold"]], [["all"], ["all", "sbs"], ["sbs"], []])
            self.assertEqual([h["pressed"] for h in log["hold"]], ["all", "split", "changes", "merged"])
            for h in log["hold"]:
                self.assertTrue(h["seen"], h)
                self.assertLess(abs(h["moved"]), 1.5, "切到「%s」後讀到的那一段跑掉了：%s" % (h["did"], h))
            for h in log["plain"]:
                self.assertTrue(h["seen"], h)
                self.assertLess(abs(h["moved"]), 1.5, "沒改的那一段在切並排時跑掉了：%s" % h)
            self.assertLess(abs(log["fold"]["moved"]), 1.5, log["fold"])
            self.assertTrue(log["fold"]["hidden"])
            self.assertLess(abs(log["unfold"]["moved"]), 1.5, log["unfold"])
            self.assertTrue(log["unfold"]["open"])
            self.assertEqual(log["end"], ["changes", "merged"])
        self.at_each_width(verify)

    def test_side_by_side_puts_old_words_on_one_side_and_new_words_on_the_other(self):
        def verify(log):
            s = log["split"]
            self.assertEqual(s["sides"], 2)
            self.assertGreater(s["before_del"], 0)
            self.assertGreater(s["after_ins"], 0)
            self.assertEqual((s["before_ins"], s["after_del"]), (0, 0), "改前那一欄出現新增的字，或改後那一欄出現刪去的字")
            self.assertEqual(s["cell"], [True], "並排時表格裡改過的那一格沒有對應到畫面上的格子")
            if log["width"] > 720:
                self.assertEqual(log["plain"][0]["sides"], 2, "寬螢幕並排時，沒改的段落兩欄都要有")
        self.at_each_width(verify)

    def test_each_side_of_the_code_shows_its_own_line_numbers(self):
        def verify(log):
            before, after = log["code_numbers"]
            self.assertEqual(before, list(range(57, 64)), "改前那一欄要用舊檔的行號，中間不跳號")
            self.assertEqual(after, list(range(58, 65)), "改後那一欄要用新檔的行號")
        self.at_each_width(verify)

    def test_next_works_in_side_by_side(self):
        def verify(log):
            walk = log["side_walk"]
            self.assertEqual(sorted(s["now"] for s in walk), sorted("c%d" % i for i in range(1, log["count"] + 1)))
            for s in walk:
                self.assertOnScreen(s, "並排")
        self.at_each_width(verify)

    def test_count_follows_the_readers_own_scrolling(self):
        def verify(log):
            n = log["count"]
            self.assertEqual(log["nudged"]["now"], "c3", "剛跳到的那一處還在畫面上，捲一點點不該換")
            self.assertEqual(log["to_top"]["pos"], "共 %d 處" % n, "捲回頁首，還沒讀到任何一處")
            self.assertIsNone(log["to_top"]["now"])
            self.assertEqual(log["to_fifth"]["pos"], "第 5 處／共 %d 處" % n)
            self.assertEqual(log["to_fifth"]["now"], "c5")
            self.assertEqual(log["then_next"]["now"], "c6", "計數寫第 5 處，下一處就是第 6 處")
            self.assertOnScreen(log["then_next"])
            self.assertEqual(log["to_end"]["pos"], "第 %d 處／共 %d 處" % (log["last_in_view"], n))
        self.at_each_width(verify)

    def test_side_by_side_says_where_a_moved_paragraph_was_only_on_the_before_side(self):
        def verify(log):
            before, after = log["split"]["was"]
            self.assertIn("搬到了", before)
            self.assertEqual(after, "", "改後那一欄在這個位置沒有東西，不重複那句說明")
        self.at_each_width(verify)

    def test_dark_is_switched_by_hand(self):
        def verify(log):
            start, dark, dark_ink, light, light_ink = log["theme"]
            self.assertEqual((start, dark, light), ("light", "dark", "light"))
            self.assertNotEqual(dark_ink, light_ink)
        self.at_each_width(verify)


if __name__ == "__main__":
    unittest.main()
