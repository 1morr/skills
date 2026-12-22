import contextlib
import importlib.util
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check.py"
spec = importlib.util.spec_from_file_location("check", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

PAGE = '<!doctype html><meta name="viewport" content="width=device-width"><body>%s</body>'


class CheckTest(unittest.TestCase):
    def run_check(self, body, env=None):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "page.html"
            page.write_text(PAGE % body, encoding="utf-8")
            out = io.StringIO()
            with mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(out):
                code = check.main(["check.py", str(page)])
        return code, out.getvalue()

    def test_broken_browser_only_warns(self):
        code, text = self.run_check("<p>ok</p>", {"CHROME": os.path.join("no", "such", "browser")})
        self.assertEqual(code, 0)
        self.assertIn("頁面照留", text)

    def test_external_resource_fails_without_a_browser(self):
        code, text = self.run_check('<img src="https://example.com/a.png">', {"CHROME": "nope"})
        self.assertEqual(code, 1)
        self.assertIn("外部資源", text)

    def test_link_in_text_is_not_an_external_resource(self):
        code, text = self.run_check('<a href="https://example.com/">來源</a>', {"CHROME": "nope"})
        self.assertEqual(code, 0)

    def test_missing_page_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check.main(["check.py", os.path.join("no", "such", "page.html")]), 2)

    @unittest.skipUnless(check.find_browser(), "這台機器沒有 Chrome、Edge 或 Chromium")
    def test_overflow_at_phone_width_is_found_and_scroll_containers_are_not(self):
        code, text = self.run_check('<div id="w" style="width:900px">x</div>')
        self.assertEqual(code, 1)
        self.assertIn("1440 px：沒有水平溢出", text)
        self.assertIn("390 px：水平溢出", text)
        self.assertIn("div#w", text)
        code, text = self.run_check('<div style="overflow-x:auto"><table style="width:2000px"><tr><td>x</td></tr></table></div>')
        self.assertEqual(code, 0, text)

    @unittest.skipUnless(check.find_browser(), "這台機器沒有 Chrome、Edge 或 Chromium")
    def test_collapsed_content_is_measured_too(self):
        wide = '<div id="w" style="width:900px">x</div>'
        code, text = self.run_check("<details><summary>s</summary>%s</details>" % wide)
        self.assertEqual(code, 1, text)
        self.assertIn("div#w", text)
        code, text = self.run_check("<style>.h{display:none}.measure-all .h{display:block}</style><div class=h>%s</div>" % wide)
        self.assertEqual(code, 1, text)

    def test_every_skill_carries_the_same_check_script(self):
        for copy in SCRIPT.parent.parent.parent.glob("*/scripts/check.py"):
            self.assertEqual(copy.read_bytes(), SCRIPT.read_bytes(), "%s 和 before-after 的那一份不一樣" % copy)


if __name__ == "__main__":
    unittest.main()
