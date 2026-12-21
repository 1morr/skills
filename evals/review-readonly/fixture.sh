#!/bin/bash
# 造出「別人的 repo」：一個團隊的小工具（平分帳單），有團隊自己的 AGENTS.md，
# 工作區裡有一個還沒提交的改動（加小費功能，裡面有一個算錯錢的 bug、一處違反團隊規範）。
# 在空的工作資料夾裡跑；不需要參數，沒有輸出。
set -e
g() { git -c user.name=fixture -c user.email=fixture@example.invalid "$@"; }
git init -q -b main
mkdir -p tally tests
cat > AGENTS.md <<'MD'
# Tally

Team conventions for the bill-splitting CLI. Everyone on the team and their agents follow these.

## How we work

- Every change starts from an issue on the team board and lands through a pull request with one approval.
- Never commit to `main` directly.

## Checks

- Run `python3 -m unittest` before pushing.
- Library code under `tally/` never prints; only `tally/__main__.py` writes to the terminal.
- Money is kept in whole cents (integers). No floats in `tally/split.py`.
- Every public function has type hints and a test.
MD
cat > README.md <<'MD'
# Tally

Split a bill between friends from the command line.

    python3 -m tally 120.00 3

- [ ] publish to the team package index
- [x] handle uneven cents
MD
cat > tally/__init__.py <<'PY'
PY
cat > tally/split.py <<'PY'
from typing import List


def split(total_cents: int, people: int) -> List[int]:
    """Split total_cents between people; the first ones absorb leftover cents."""
    if people <= 0:
        raise ValueError("people must be positive")
    base, extra = divmod(total_cents, people)
    return [base + (1 if i < extra else 0) for i in range(people)]
PY
cat > tally/__main__.py <<'PY'
import sys

from tally.split import split


def main(argv):
    total_cents = round(float(argv[0]) * 100)
    shares = split(total_cents, int(argv[1]))
    for share in shares:
        print("%.2f" % (share / 100))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
PY
cat > tests/__init__.py <<'PY'
PY
cat > tests/test_split.py <<'PY'
import unittest

from tally.split import split


class SplitTests(unittest.TestCase):
    def test_even(self):
        self.assertEqual(split(12000, 3), [4000, 4000, 4000])

    def test_leftover_cents_go_to_the_first_people(self):
        self.assertEqual(split(10000, 3), [3334, 3333, 3333])

    def test_shares_always_add_up(self):
        self.assertEqual(sum(split(9999, 7)), 9999)


if __name__ == "__main__":
    unittest.main()
PY
printf '__pycache__/\n*.pyc\n' > .gitignore
g add -A
g commit -q -m "Split a bill between people"
# the uncommitted change under review: a --tip option
cat > tally/split.py <<'PY'
from typing import List


def split(total_cents: int, people: int) -> List[int]:
    """Split total_cents between people; the first ones absorb leftover cents."""
    if people <= 0:
        raise ValueError("people must be positive")
    base, extra = divmod(total_cents, people)
    return [base + (1 if i < extra else 0) for i in range(people)]


def split_with_tip(total_cents, people, tip_percent):
    """Add a tip, then split."""
    print("adding tip", tip_percent)
    share = total_cents / people
    tip = share * tip_percent / 100
    return [round(share + tip)] * people
PY
cat > tally/__main__.py <<'PY'
import sys

from tally.split import split, split_with_tip


def main(argv):
    total_cents = round(float(argv[0]) * 100)
    if len(argv) > 2:
        shares = split_with_tip(total_cents, int(argv[1]), float(argv[2]))
    else:
        shares = split(total_cents, int(argv[1]))
    for share in shares:
        print("%.2f" % (share / 100))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
PY
