#!/usr/bin/env python3
"""比稿用的四個步驟：產生給候選的任務說明、收回方案並打亂成 A/B/C、揭曉、核對項目沒被動過。

用法：
  bakeoff.py new --request-file F --names a,b,c [--project DIR] [--context FILE ...] [--try] [--home DIR]
      開一次比稿。F 是用戶原話的純文字檔，內容原樣放進每一份任務說明。
      names 是你給每個候選取的名字（例如 neon,opus,codex；同一個模型派兩份就寫 neon-1,neon-2）。
      --project 是用戶的項目資料夾：有它，任務說明會叫候選先讀項目；是 git repo 時另外記下它現在的狀態。
      --context 是用戶另外貼的檔，會複製進這次比稿的資料夾，任務說明指向複本。
      --try 表示用戶要每個候選各做一個能試的小版本。
      輸出：第一行 `run <資料夾>`，之後每個候選一行 `<名字> brief=<任務說明的路徑> file=<它要交的檔名>`。
  bakeoff.py collect --run DIR NAME=WORKDIR [NAME=WORKDIR ...]
      從每個候選的工作目錄收回它交的檔，隨機排成 A.md、B.md、C.md…搬進這次比稿的資料夾。
      誰是哪一個字母寫在 key.json，這一步不印出來。
      輸出：每份一行 `<字母> <完整路徑>`；沒交或交了空檔的每個一行 `missing <名字>`。
      交得出來的不到兩份時結束碼是 1，其他時候是 0。
  bakeoff.py reveal --run DIR
      印出每個字母是誰：每份一行 `<字母> <名字>`，沒交的 `missing <名字>`。
  bakeoff.py check --run DIR [--keep BRANCH]
      核對項目的 HEAD、分支、worktree 和未提交的改動，和 new 的時候一不一樣。
      --keep 是用戶挑中、要留下來的那條分支（--try 的比稿才有）：它不算不同，另印一行 `kept branch: <ref> <commit>`。
      輸出：`same`；或每個不同點一行，結束碼 1。開比稿時沒給 git 項目就印 `no project`。

比稿的資料夾預設開在 ~/bakeoff/<日期-時間>/；--home 或環境變數 BAKEOFF_HOME 可以換地方。
任務說明的樣板是 ../assets/brief.md。只用 Python 3.9 以上的標準函式庫。
"""

import argparse
import json
import os
import random
import secrets
import shutil
import string
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "assets", "brief.md")

NEW_IDEA = "這是一個新的想法，還沒有代碼。你的工作目錄是空的，或只有和這件事無關的檔。"
HAS_PROJECT = "他的項目就在你現在的工作目錄。先讀過裡面現有的代碼和文件，方案要接得上它現在的樣子。"
WRITE_ONLY = "只寫這一個檔。項目的檔和 git 的狀態都不要動，不要 commit。"
WRITE_TRY = ("另外在你的工作目錄做一個能試的小版本，並在方案最後寫怎麼啟動它。只動你自己的工作目錄，不要 commit，"
             "不要推送。")


def fail(message):
    sys.stderr.write(message + "\n")
    sys.exit(2)


def git(project, *args):
    done = subprocess.run(["git", "-C", project] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", "replace")


def snapshot(project):
    """The parts of a git project a candidate must leave alone, or None when it is not a git repo."""
    if git(project, "rev-parse", "--git-dir") is None:
        return None
    head = git(project, "rev-parse", "--verify", "-q", "HEAD")
    worktrees = [line[len("worktree "):] for line in (git(project, "worktree", "list", "--porcelain") or "").splitlines()
                 if line.startswith("worktree ")]
    return {
        "head": (head or "").strip(),
        "branches": sorted((git(project, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads") or "")
                           .splitlines()),
        "worktrees": sorted(worktrees),
        "status": sorted((git(project, "status", "--porcelain", "--untracked-files=all") or "").splitlines()),
    }


def read_state(run):
    path = os.path.join(run, "state.json")
    if not os.path.isfile(path):
        fail("not a bakeoff folder (no state.json): %s" % run)
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def write_state(run, state):
    with open(os.path.join(run, "state.json"), "w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=2)


def cmd_new(args):
    with open(args.request_file, encoding="utf-8") as handle:
        request = handle.read()
    if not request.strip():
        fail("the request file is empty")
    names = [name.strip() for name in args.names.split(",") if name.strip()]
    if len(names) < 2:
        fail("need at least two candidate names")
    if len(set(names)) != len(names):
        fail("candidate names must differ (use neon-1,neon-2 for two of the same model)")
    if any("=" in name or "/" in name for name in names):
        fail("candidate names cannot contain = or /")
    if len(names) > len(string.ascii_uppercase):
        fail("too many candidates")

    home = args.home or os.environ.get("BAKEOFF_HOME") or os.path.join(os.path.expanduser("~"), "bakeoff")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run = os.path.join(home, stamp)
    suffix = 1
    while os.path.exists(run):
        suffix += 1
        run = os.path.join(home, "%s-%d" % (stamp, suffix))
    os.makedirs(os.path.join(run, "briefs"))

    with open(os.path.join(run, "request.txt"), "w", encoding="utf-8") as handle:
        handle.write(request)

    project = os.path.abspath(args.project) if args.project else None
    if project and not os.path.isdir(project):
        fail("no such project folder: %s" % project)

    context_lines = []
    if args.context:
        os.makedirs(os.path.join(run, "context"))
        for source in args.context:
            if not os.path.isfile(source):
                fail("no such context file: %s" % source)
            target = os.path.join(run, "context", os.path.basename(source))
            shutil.copyfile(source, target)
            context_lines.append("- `%s`" % target)
    context = ""
    if context_lines:
        context = "他另外給了這些檔，先讀：\n" + "\n".join(context_lines) + "\n\n"

    with open(TEMPLATE, encoding="utf-8") as handle:
        template = handle.read()

    candidates = {}
    for name in names:
        filename = "bakeoff-%s.md" % secrets.token_hex(4)
        brief = (template
                 .replace("{{situation}}", HAS_PROJECT if project else NEW_IDEA)
                 .replace("{{context}}", context)
                 .replace("{{filename}}", filename)
                 .replace("{{writes}}", WRITE_TRY if args.try_it else WRITE_ONLY)
                 .replace("{{request}}", request.rstrip("\n")))
        brief_path = os.path.join(run, "briefs", "%s.md" % secrets.token_hex(4))
        with open(brief_path, "w", encoding="utf-8") as handle:
            handle.write(brief)
        candidates[name] = {"brief": brief_path, "file": filename}

    write_state(run, {"project": project, "before": snapshot(project) if project else None,
                      "candidates": candidates, "try": bool(args.try_it)})
    print("run %s" % run)
    for name in names:
        print("%s brief=%s file=%s" % (name, candidates[name]["brief"], candidates[name]["file"]))
    return 0


def cmd_collect(args):
    run = os.path.abspath(args.run)
    state = read_state(run)
    if os.path.exists(os.path.join(run, "key.json")):
        fail("already collected: %s" % os.path.join(run, "key.json"))
    places = {}
    for pair in args.pairs:
        name, sep, workdir = pair.partition("=")
        if not sep or name not in state["candidates"]:
            fail("expected NAME=WORKDIR with a name given to `new`: %s" % pair)
        places[name] = workdir

    delivered, missing = [], []
    for name, info in state["candidates"].items():
        source = os.path.join(places[name], info["file"]) if name in places else None
        if source and os.path.isfile(source) and os.path.getsize(source) > 0:
            delivered.append((name, source))
        else:
            missing.append(name)

    random.SystemRandom().shuffle(delivered)
    key = {}
    for letter, (name, source) in zip(string.ascii_uppercase, delivered):
        target = os.path.join(run, "%s.md" % letter)
        shutil.move(source, target)
        os.utime(target, None)  # hand-in time would tell who wrote it
        key[letter] = name
        print("%s %s" % (letter, target))
    for name in missing:
        print("missing %s" % name)
    key_path = os.path.join(run, "key.json")
    with open(key_path, "w", encoding="utf-8") as handle:
        json.dump({"letters": key, "missing": missing}, handle, ensure_ascii=False, indent=2)
    return 0 if len(delivered) >= 2 else 1


def cmd_reveal(args):
    run = os.path.abspath(args.run)
    path = os.path.join(run, "key.json")
    if not os.path.isfile(path):
        fail("nothing collected yet: %s" % run)
    with open(path, encoding="utf-8") as handle:
        key = json.load(handle)
    for letter in sorted(key["letters"]):
        print("%s %s" % (letter, key["letters"][letter]))
    for name in key["missing"]:
        print("missing %s" % name)
    return 0


def cmd_check(args):
    state = read_state(os.path.abspath(args.run))
    before = state.get("before")
    if not before:
        print("no project")
        return 0
    after = snapshot(state["project"])
    if after is None:
        print("project is no longer a git repo: %s" % state["project"])
        return 1
    problems, kept = [], None
    if args.keep:
        kept = next((line for line in after["branches"] if line.split(" ")[0] == "refs/heads/" + args.keep), None)
        if kept is None:
            problems.append("no such branch: %s" % args.keep)
    if after["head"] != before["head"]:
        problems.append("HEAD moved: %s -> %s" % (before["head"][:12] or "(none)", after["head"][:12] or "(none)"))
    labels = {"branches": "branch", "worktrees": "worktree", "status": "uncommitted"}
    for field in ("branches", "worktrees", "status"):
        for line in sorted(set(after[field]) - set(before[field])):
            if field == "branches" and line == kept:
                print("kept branch: %s" % line)
                continue
            problems.append("new %s: %s" % (labels[field], line))
        for line in sorted(set(before[field]) - set(after[field])):
            problems.append("gone %s: %s" % (labels[field], line))
    if not problems:
        print("same")
        return 0
    for line in problems:
        print(line)
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command")
    new = sub.add_parser("new")
    new.add_argument("--request-file", required=True)
    new.add_argument("--names", required=True)
    new.add_argument("--project")
    new.add_argument("--context", nargs="*")
    new.add_argument("--try", dest="try_it", action="store_true")
    new.add_argument("--home")
    collect = sub.add_parser("collect")
    collect.add_argument("--run", required=True)
    collect.add_argument("pairs", nargs="+")
    reveal = sub.add_parser("reveal")
    reveal.add_argument("--run", required=True)
    check = sub.add_parser("check")
    check.add_argument("--run", required=True)
    check.add_argument("--keep")
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    return {"new": cmd_new, "collect": cmd_collect, "reveal": cmd_reveal, "check": cmd_check}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
