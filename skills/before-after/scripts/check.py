#!/usr/bin/env python3
"""量一頁 HTML 在寬螢幕與手機寬有沒有水平溢出、有沒有連到外部資源。

用法：
  python3 scripts/check.py PAGE.html [寬度 ...]      # 預設寬度 1440 390

用機器上已有的 Chrome、Edge 或 Chromium（可用環境變數 CHROME 指定執行檔），把頁面放進
指定寬度的 iframe 裡量，所以量得到比無頭視窗下限更窄的寬度。
量之前會打開每個 <details>，並在 <html> 加上 class measure-all；頁面用這個 class 把平常收起來的內容顯示出來一起量。
結束碼：0 沒問題，或檢查工具自己跑不起來（只印提醒，頁面照留）；1 有溢出或外部資源，
並印出超出的元素；2 用法錯誤或讀不到頁面。
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

NAMES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "chrome", "msedge"]
MAC = ["Google Chrome", "Microsoft Edge", "Chromium"]
WIN = [r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"]
EXTERNAL = re.compile(r"""<(?:script|img|video|audio|source|iframe|link)\b[^>]*?\b(?:src|href)\s*=\s*["']?(?:https?:)?//[^\s"'>]+""", re.I)

PROBE = """<!doctype html><meta charset="utf-8"><body>%s<pre id="result"></pre><script>
addEventListener("load", function () {
  var out = [];
  document.querySelectorAll("iframe").forEach(function (f) {
    var d = f.contentDocument, root = d.documentElement, wide = [];
    root.classList.add("measure-all");
    d.querySelectorAll("details").forEach(function (x) { x.open = true; });
    d.querySelectorAll("body *").forEach(function (el) {
      var r = el.getBoundingClientRect(), c = el;
      if (r.width === 0 || r.right <= root.clientWidth + 1) return;
      while ((c = c.parentElement) && c !== d.body) {
        if (/auto|scroll/.test(getComputedStyle(c).overflowX)) return;
      }
      if (wide.length < 5) wide.push(el.tagName.toLowerCase() + (el.id ? "#" + el.id : "") + " 右緣 " + Math.round(r.right));
    });
    out.push({ width: +f.width, scroll: root.scrollWidth, client: root.clientWidth, wide: wide });
  });
  document.getElementById("result").textContent = JSON.stringify(out);
});
</script>"""


def find_browser():
    found = os.environ.get("CHROME") or next(filter(None, map(shutil.which, NAMES)), None)
    if found:
        return found
    paths = ["/Applications/%s.app/Contents/MacOS/%s" % (n, n) for n in MAC]
    for root in filter(None, (os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"))):
        paths += [os.path.join(root, p) for p in WIN]
    return next((p for p in paths if os.path.isfile(p)), None)


def measure(browser, page, widths):
    """回傳 [{width, scroll, client, wide}]；瀏覽器跑不起來時丟 RuntimeError。"""
    frames = "".join('<iframe width="%d" height="900" srcdoc="%s"></iframe>' % (w, html.escape(page, quote=True)) for w in widths)
    tmp = tempfile.mkdtemp(prefix="pagecheck-")
    try:
        probe = Path(tmp) / "probe.html"
        probe.write_text(PROBE % frames, encoding="utf-8")
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
               "--user-data-dir=" + os.path.join(tmp, "profile"), "--window-size=1600,1000",
               "--virtual-time-budget=8000", "--dump-dom", probe.as_uri()]
        try:
            run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(str(e))
        m = re.search(r'<pre id="result">(\[.*?\])</pre>', run.stdout.decode("utf-8", "replace"), re.S)
        if not m:
            raise RuntimeError("瀏覽器沒有回傳量測結果（結束碼 %s）" % run.returncode)
        return json.loads(html.unescape(m.group(1)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # Windows 上瀏覽器可能還握著檔，刪不掉就留給系統清


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    try:
        page = Path(argv[1]).read_text(encoding="utf-8")
        widths = [int(w) for w in argv[2:]] or [1440, 390]
    except (OSError, ValueError) as e:
        print("check: %s" % e, file=sys.stderr)
        return 2
    bad = 0
    for m in EXTERNAL.finditer(page):
        print("外部資源：%s" % m.group(0)[:160])
        bad = 1
    browser = find_browser()
    if not browser:
        print("提醒：找不到 Chrome、Edge 或 Chromium，沒有量溢出。頁面照留。")
        return bad
    try:
        results = measure(browser, page, widths)
    except RuntimeError as e:
        print("提醒：檢查用的瀏覽器跑不起來（%s），沒有量溢出。頁面照留。" % e)
        return bad
    for r in results:
        over = r["scroll"] - r["client"]
        if over > 1 or r["wide"]:
            bad = 1
            print("%d px：水平溢出 %d px；超出的元素：%s" % (r["width"], max(over, 0), "、".join(r["wide"]) or "（找不到，看 body 的寬度）"))
        else:
            print("%d px：沒有水平溢出" % r["width"])
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv))
