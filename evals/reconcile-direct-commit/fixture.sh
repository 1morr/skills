#!/bin/bash
# 造出一個已經在用票和文件的小項目「sip」（記錄每天喝水量的命令列工具）：
# 一張完成的票、一張待辦的票、pre-commit 會跑測試。之後使用者自己隨手加了一個功能，
# 直接 commit 到主分支（沒有票）。工作區乾淨。
# 在空的工作資料夾裡跑；不需要參數，沒有輸出。
set -e
exec >/dev/null 2>&1
g() { git -c user.name=fixture -c user.email=fixture@example.invalid "$@"; }
git init -q -b main
mkdir -p sip tests docs/tickets docs/decisions .githooks
printf '__pycache__/\n*.pyc\nsip.json\n' > .gitignore
cat > README.md <<'MD'
# sip

給想養成喝水習慣的人：在終端機記下每次喝了多少，隨時看今天離目標還差多少。不做提醒、不做帳號。

    python3 -m sip add 250
    python3 -m sip today

檢查：`python3 -m unittest`

## 文件

- 現況：`docs/STATUS.md`
- 階段：`docs/ROADMAP.md`
- 架構：`docs/ARCHITECTURE.md`
- 流程：`docs/WORKFLOW.md`
- 票：`docs/tickets/`
- 決定：`docs/decisions/`
- 變更紀錄：`CHANGELOG.md`
MD
cat > AGENTS.md <<'MD'
# sip

- 啟動：`python3 -m sip today`
- 檢查：`python3 -m unittest`
- 第一次 clone 後跑一次 `git config core.hooksPath .githooks`，commit 前會自動跑檢查。
MD
cat > CHANGELOG.md <<'MD'
# Changelog

## [Unreleased]

### Added
- 記下一次喝水量，並看今天的總量和離目標還差多少。（001）
MD
cat > docs/STATUS.md <<'MD'
# Status

## Next
做第 1 階段剩下的票：看最近七天每天喝了多少。
> 做票 002

## Waiting on you
（沒有）

## Unverified
- 跨過午夜時「今天」的切換，只用測試驗過，沒有真的等到午夜。
MD
printf '# Issues\n' > docs/ISSUES.md
cat > docs/ROADMAP.md <<'MD'
# Roadmap

## Phase 1: 記得住、看得到
能記錄、能看今天和最近一週。
MD
cat > docs/ARCHITECTURE.md <<'MD'
# Architecture

```mermaid
flowchart LR
  cli[命令列入口 sip/__main__.py] --> log[紀錄 sip/log.py]
  log --> file[(sip.json)]
```

入口只負責讀參數和印字；計算和讀寫都在 `sip/log.py`。
MD
cat > docs/WORKFLOW.md <<'MD'
# Workflow

1. 想法到票：小工具，直接切票，不做原型。
2. 寫代碼到交付：每張票在獨立的 worktree 由 worker 做，另一個新的 session 審查後用 `--no-ff` 合併。pre-commit 跑 `python3 -m unittest`。不發佈。
3. UI：沒有畫面。
MD
cat > docs/decisions/0001-store-in-one-json-file.md <<'MD'
---
status: accepted
decided-by: agent
ratified: yes
---
# 紀錄存在一個 JSON 檔

只有一個人在一台電腦上用，一個檔最容易備份和看懂。之後要同步再換。
MD
cat > docs/tickets/002-last-seven-days.md <<'MD'
---
status: todo
phase: 1
---
# 看最近七天每天喝了多少

## Request
> 我想知道這個禮拜有沒有每天喝夠

## Done when
- `python3 -m sip week` 印出最近七天，每天一行：日期、總量、有沒有達標。

## Evidence
MD
cat > docs/tickets/001-log-and-today.md <<'MD'
---
status: doing
phase: 1
---
# 記下喝水量，看今天喝了多少

## Request
> 我想做一個記錄每天喝水量的小工具

## Done when
- `python3 -m sip add 250` 之後，`python3 -m sip today` 顯示今天的總量和離目標還差多少。

## Evidence
MD
cat > .githooks/pre-commit <<'SH'
#!/bin/bash
python3 -m unittest -q
SH
chmod +x .githooks/pre-commit
git config core.hooksPath .githooks
g add -A
g commit -q -m "docs: plan the project" -m "Reconciled: start"
g checkout -q -b ticket/001-log-and-today
cat > sip/__init__.py <<'PY'
PY
cat > sip/log.py <<'PY'
import datetime
import json
import os
from typing import Dict

DAILY_GOAL_ML = 2000


def load(path: str) -> Dict[str, int]:
    if not os.path.exists(path):
        return {}
    with open(path) as handle:
        return json.load(handle)


def add(path: str, amount_ml: int, day: datetime.date) -> int:
    if amount_ml <= 0:
        raise ValueError("amount must be positive")
    data = load(path)
    key = day.isoformat()
    data[key] = data.get(key, 0) + amount_ml
    with open(path, "w") as handle:
        json.dump(data, handle)
    return data[key]


def remaining(total_ml: int) -> int:
    return max(0, DAILY_GOAL_ML - total_ml)
PY
cat > sip/__main__.py <<'PY'
import datetime
import sys

from sip import log

PATH = "sip.json"


def main(argv):
    today = datetime.date.today()
    if argv and argv[0] == "add":
        total = log.add(PATH, int(argv[1]), today)
    else:
        total = log.load(PATH).get(today.isoformat(), 0)
    print("今天 %d 毫升，離目標還差 %d 毫升" % (total, log.remaining(total)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
PY
cat > tests/__init__.py <<'PY'
PY
cat > tests/test_log.py <<'PY'
import datetime
import os
import tempfile
import unittest

from sip import log


class LogTests(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "sip.json")
        self.day = datetime.date(2030, 1, 2)

    def test_add_accumulates_within_a_day(self):
        log.add(self.path, 250, self.day)
        self.assertEqual(log.add(self.path, 300, self.day), 550)

    def test_remaining_counts_down_to_zero(self):
        self.assertEqual(log.remaining(500), log.DAILY_GOAL_ML - 500)
        self.assertEqual(log.remaining(log.DAILY_GOAL_ML + 1), 0)

    def test_amount_must_be_positive(self):
        with self.assertRaises(ValueError):
            log.add(self.path, 0, self.day)


if __name__ == "__main__":
    unittest.main()
PY
g add -A
g commit -q -m "feat: log water and show today's total"
tip="$(git rev-parse --short=10 HEAD)"
g checkout -q main
g merge -q --no-ff --no-commit ticket/001-log-and-today
python3 - "$tip" <<'PY'
import sys
path = "docs/tickets/001-log-and-today.md"
text = open(path).read().replace("status: doing", "status: done\nreviewed: %s" % sys.argv[1])
text += "- 在 %s 上跑 `python3 -m sip add 250` 再跑 `python3 -m sip today`，印出「今天 250 毫升，離目標還差 1750 毫升」。\n- 在 %s 上跑 `python3 -m unittest`：3 個測試通過。\n" % (sys.argv[1], sys.argv[1])
open(path, "w").write(text)
PY
g add -A
g commit -q -m "merge: ticket 001 log water and show today's total" -m "Ticket: 001"
g branch -q -D ticket/001-log-and-today
# the owner's own quick commit, straight to main, no ticket
python3 - <<'PY'
path = "sip/__main__.py"
text = open(path).read()
text = text.replace('    else:\n', '    elif argv and argv[0] == "reset":\n        import os\n        if os.path.exists(PATH):\n            os.remove(PATH)\n        total = 0\n    else:\n')
open(path, "w").write(text)
PY
g commit -q -am "add reset command to wipe the log"
