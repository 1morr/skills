#!/usr/bin/env python3
"""整台電腦共用的排隊：吃記憶體或 CPU 的命令一次只放行幾個，其餘的等。

用法：
  python3 heavy.py run "<標籤>" [--wait 分鐘] -- <命令> [參數 ...]   排隊，輪到了就跑這個命令，結束碼和它一樣
  python3 heavy.py status [--json]                     現在誰在跑、誰在等、這台機器還剩多少
  python3 heavy.py slots <N>                           改成同時放行 N 個（記在狀態資料夾裡，之後都照它）

標籤寫給人看：哪個項目、哪張票、在跑什麼，例如「播放器 票 075：完整檢查」。
每個項目、每段對話、每個 worker 用的是同一條隊伍：隊伍放在 /tmp/steer-heavy-<uid>/。放在 /tmp 是因為
關在沙盒裡的 session（例如 Codex 的 worker）寫不了家目錄，寫得了 /tmp；重開機清掉也沒關係，那時沒有人在排。
STEER_HEAVY_DIR 可以另外指定（測試用）。

run 做的事，依序：
  1. 磁碟剩不到 10 GB（STEER_HEAVY_MIN_DISK 可以改，0 是不看）就不排也不跑：印 `disk low: ...`，結束碼 74。
     看的是現在這個資料夾和家目錄所在的磁碟。輪到的時候再看一次。
  2. 登記成在等，照登記的先後輪。等的時候每 30 秒在 stderr 印一行
     `waiting for: <正在跑的標籤> (<它跑了多久>)`，那是在排隊，不是卡住。等超過 --wait（預設 120 分鐘）
     就印 `gave up after <N> min`，命令沒有跑，結束碼 75。
     隊伍的資料夾寫不進去（沙盒連 /tmp 也擋）就印 `cannot join the line: ...`，命令沒有跑，結束碼 73。
  3. 輪到了，可用的記憶體低於 15% 就再等（STEER_HEAVY_MIN_FREE 可以改；最多等 10 分鐘，之後照跑並印一行）。
  4. 跑命令。命令自己的時間上限寫在 `--` 後面（例如 `-- timeout 600 make test`）：排隊的時間不算在裡面。
  5. 這個行程收到 TERM 或 INT 時，連同命令開出來的子行程一起停掉，位子馬上讓出來。

結束碼 73、74、75 都表示命令沒有跑，其餘是命令自己的結束碼。

已經在一個 run 裡面的命令再叫 run（例如包在裡面的 commit 觸發了也會排隊的檢查），直接跑、不再排：
自己等自己永遠等不到。

同時放行幾個：`slots` 設過就照它（記在 ~/.local/state/steer-heavy/slots，有設 XDG_STATE_HOME 就在它底下），
否則看環境變數 STEER_HEAVY_SLOTS，再沒有就是 1。
行程死掉時位子由作業系統收回（檔案鎖），不會留下佔著位子的死紀錄。
每個位子是隊伍資料夾裡的一個 `slot-<n>.lock`，正在跑的把自己的標籤寫在裡面。

輸出：status 印三段——`running:` 每個正在跑的一行 `<標籤> | <資料夾> | <跑了多久>`，`waiting:` 照先後一行一個，
`machine: disk free <N> GB, memory free <N>%`；沒有就寫 `(none)`。--json 印
{"slots": N, "running": [...], "waiting": [...], "machine": {"disk_free_gb": N, "memory_free_percent": N 或 null}}，
running 和 waiting 的每一項是 {"label", "cwd", "pid", "since"}（since 是 epoch 秒）。
只用 Python 3.9 以上的標準函式庫；檔案鎖用 fcntl，所以只在 macOS 和 Linux 跑。
"""
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

POLL = float(os.environ.get("STEER_HEAVY_POLL") or 2)  # seconds between two looks at the line (the tests shorten it)
SAY_EVERY = 30.0      # seconds between two "waiting for" lines
MEMORY_PATIENCE = 600  # seconds to wait for memory before running anyway
HELD = "STEER_HEAVY_HELD"
CANNOT_JOIN = 73  # EX_CANTCREAT: this session may not write where the line lives
DISK_LOW = 74     # EX_IOERR: too little disk left to start
GAVE_UP = 75      # EX_TEMPFAIL: the line did not move in time; try again later


def state_dir():
    """Where the line lives. Every session of this user can write /tmp, also a sandboxed one that cannot write the home folder."""
    base = os.environ.get("STEER_HEAVY_DIR") or "/tmp/steer-heavy-%d" % os.getuid()
    os.makedirs(base, mode=0o700, exist_ok=True)
    return base


def settings_dir():
    """Where `slots` is remembered across restarts."""
    return os.environ.get("STEER_HEAVY_DIR") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "steer-heavy")


def slots():
    for source in (lambda: open(os.path.join(settings_dir(), "slots")).read(), lambda: os.environ.get("STEER_HEAVY_SLOTS") or ""):
        try:
            count = int(source().strip())
            if count >= 1:
                return count
        except (OSError, ValueError):
            pass
    return 1


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            row = json.load(handle)
        return row if isinstance(row, dict) and isinstance(row.get("pid"), int) else None
    except (OSError, ValueError):
        return None


def write(path, row):
    fresh = "%s.%d" % (path, os.getpid())
    with open(fresh, "w", encoding="utf-8") as handle:
        json.dump(row, handle, ensure_ascii=False)
    os.replace(fresh, path)


def waiting(base):
    """Everyone in line, oldest first; a line left by a process that died is removed."""
    rows = []
    for name in os.listdir(base):
        if not re.match(r"wait-\d+\.json$", name):
            continue
        path = os.path.join(base, name)
        row = read(path)
        if row is None or not alive(row["pid"]):
            try:
                os.unlink(path)
            except OSError:
                pass
            continue
        rows.append(row)
    return sorted(rows, key=lambda row: (row.get("since", 0), row["pid"]))


def slot_path(base, index):
    return os.path.join(base, "slot-%d.lock" % index)


def take(base, index):
    """Try to take slot `index`: the open, locked file when it was free, else None."""
    handle = open(slot_path(base, index), "a+", encoding="utf-8")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def locked(path):
    """Whether someone holds this slot. Opens read-only, so a session that may not write here can still look."""
    try:
        handle = open(path, encoding="utf-8")
    except OSError:
        return False
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    finally:
        handle.close()
    return False


def running(base):
    """What holds a slot right now. A slot nobody locks is free, whatever was last written in it."""
    rows = []
    for name in sorted(os.listdir(base)):
        if not re.match(r"slot-(\d+)\.lock$", name) or not locked(os.path.join(base, name)):
            continue
        row = read(os.path.join(base, name))
        rows.append(row if row is not None else {"label": "a command that has just started", "pid": 0, "since": time.time()})
    return sorted(rows, key=lambda row: row.get("since", 0))


def memory_free_percent():
    """Share of memory still available, 0-100, or None where it cannot be read."""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["memory_pressure", "-Q"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5).stdout.decode()
            found = re.search(r"free percentage:\s*(\d+)%", out)
            return int(found.group(1)) if found else None
        with open("/proc/meminfo") as handle:
            text = handle.read()
        total, free = re.search(r"MemTotal:\s+(\d+)", text), re.search(r"MemAvailable:\s+(\d+)", text)
        return int(100 * int(free.group(1)) / int(total.group(1))) if total and free else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def machine():
    try:
        disk = round(shutil.disk_usage(os.path.expanduser("~")).free / 1e9, 1)
    except OSError:
        disk = None
    return {"disk_free_gb": disk, "memory_free_percent": memory_free_percent()}


def disk_short():
    """(free GB, wanted GB, path) when this folder's disk or the home disk is below the floor, else None."""
    want = float(os.environ.get("STEER_HEAVY_MIN_DISK") or 10)
    for path in (os.getcwd(), os.path.expanduser("~")):
        try:
            free = shutil.disk_usage(path).free / 1e9
        except OSError:
            continue
        if free < want:
            return free, want, path
    return None


def refuse_for_disk():
    short = disk_short()
    if short is None:
        return False
    free, want, path = short
    say("disk low: %.1f GB free on the disk of %s, wants %g GB (STEER_HEAVY_MIN_DISK)" % (free, path, want))
    say("the command was not run. Free space first (worktrees already merged, build caches), or ask the user; then run it again.")
    return True


def status(base=None):
    base = base or state_dir()
    keep = ("label", "cwd", "pid", "since")
    return {"slots": slots(), "running": [dict((k, row.get(k)) for k in keep) for row in running(base)],
            "waiting": [dict((k, row.get(k)) for k in keep) for row in waiting(base)], "machine": machine()}


def ago(since):
    seconds = max(0, int(time.time() - (since or 0)))
    return "%d s" % seconds if seconds < 90 else "%d min" % (seconds // 60) if seconds < 5400 else "%.1f h" % (seconds / 3600.0)


def say(text):
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


def sign(held, me):
    """Write who holds this slot into its lock file, where everyone waiting reads it."""
    held.seek(0)
    held.truncate()
    json.dump(me, held, ensure_ascii=False)
    held.flush()


def run(label, command, minutes=120.0):
    if os.environ.get(HELD):
        return subprocess.call(command)
    if refuse_for_disk():
        return DISK_LOW
    me = {"label": label, "cwd": os.getcwd(), "pid": os.getpid(), "since": time.time()}
    try:
        base = state_dir()
        ticket = os.path.join(base, "wait-%d.json" % os.getpid())
        write(ticket, me)
    except OSError as error:
        say("cannot join the line: %s" % error)
        say("the command was not run: this session may not write where the line lives. "
            "Tell whoever dispatched you; they can run the command for you, or let this session write that folder.")
        return CANNOT_JOIN
    child = []

    def stop(signum, _frame):
        for process in child:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except OSError:
                pass
        try:
            os.unlink(ticket)
        except OSError:
            pass
        sys.exit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    held, index, said = None, None, 0.0
    try:
        while held is None:
            count = slots()
            ahead = [row["pid"] for row in waiting(base)]
            rank = ahead.index(os.getpid()) if os.getpid() in ahead else 0
            if rank < count:
                for index in range(count):
                    held = take(base, index)
                    if held is not None:
                        break
            if held is None:
                if time.time() - me["since"] >= minutes * 60:
                    say("gave up after %g min" % minutes)
                    return GAVE_UP
                if time.time() - said >= SAY_EVERY:
                    now = running(base)
                    say("waiting for: %s" % ("; ".join("%s (%s)" % (row.get("label"), ago(row.get("since"))) for row in now) or "the line to move"))
                    said = time.time()
                time.sleep(POLL)
        sign(held, me)  # from here on it holds the place, also while it waits for memory
        try:
            os.unlink(ticket)
        except OSError:
            pass
        low = float(os.environ.get("STEER_HEAVY_MIN_FREE") or 15)
        began = time.time()
        while True:
            free = memory_free_percent()
            if free is None or free >= low:
                break
            if time.time() - began > MEMORY_PATIENCE:
                say("memory still low (%d%% free) after %d min: running anyway" % (free, MEMORY_PATIENCE // 60))
                break
            if time.time() - said >= SAY_EVERY:
                say("waiting for: memory (%d%% free, wants %d%%)" % (free, low))
                said = time.time()
            time.sleep(POLL)
        if refuse_for_disk():  # whoever ran before may have filled it
            return DISK_LOW
        me["since"] = time.time()
        sign(held, me)
        process = subprocess.Popen(command, env=dict(os.environ, **{HELD: label or "1"}), start_new_session=True)
        child.append(process)
        return process.wait()
    finally:
        try:
            os.unlink(ticket)
        except OSError:
            pass
        if held is not None:
            held.close()


def main(argv):
    if len(argv) >= 4 and argv[0] == "run" and "--" in argv[2:]:
        at = argv.index("--", 2)
        options, command, minutes = argv[2:at], argv[at + 1:], 120.0
        try:
            if options:
                name, value = options
                minutes = float(value) if name == "--wait" else None
        except ValueError:
            minutes = None
        if command and minutes is not None:
            try:
                return run(argv[1], command, minutes)
            except FileNotFoundError:
                say("heavy: command not found: %s" % command[0])
                return 127
    if argv and argv[0] == "status" and argv[1:] in ([], ["--json"]):
        try:
            now = status()
        except OSError as error:
            say("cannot read the line: %s" % error)
            return CANNOT_JOIN
        if argv[1:]:
            print(json.dumps(now, ensure_ascii=False))
            return 0
        for title, rows in (("running", now["running"]), ("waiting", now["waiting"])):
            print("%s:" % title)
            for row in rows:
                print("  %s | %s | %s" % (row["label"], row["cwd"] or "-", ago(row["since"])))
            if not rows:
                print("  (none)")
        box = now["machine"]
        print("machine: disk free %s GB, memory free %s%%" % (box["disk_free_gb"], box["memory_free_percent"]))
        return 0
    if len(argv) == 2 and argv[0] == "slots" and argv[1].isdigit() and int(argv[1]) >= 1:
        os.makedirs(settings_dir(), exist_ok=True)
        with open(os.path.join(settings_dir(), "slots"), "w") as handle:
            handle.write(argv[1] + "\n")
        print("slots: %s" % argv[1])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
