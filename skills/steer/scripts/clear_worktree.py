#!/usr/bin/env python3
"""清掉一個已經合併的 worktree 和它的分支；沒進 git 的檔逐項說了去留才刪。

用法：
  python3 clear_worktree.py <worktree>                              列出要決定的，沒有就直接清掉
  python3 clear_worktree.py <worktree> --keep PATH ... --drop PATH ...
      --keep 搬到項目目錄同樣的路徑；那裡有同名而內容不同的檔時，放進項目目錄的
             .scratch/kept/<分支名>/，檔名不變（改名會讓 .env 這種檔不再被 git 忽略）
      --drop 不要了，跟着 worktree 刪掉
      PATH 照列出來的寫，也可以寫裡面更深的一個檔或資料夾；每一項都要說到

  python3 clear_worktree.py <worktree> --into <項目目錄> ...
      合併到哪個 checkout：項目平常在做的那個目錄。沒給時，現在的資料夾是同一個 repo 的
      另一個 checkout 就用它，否則用最初 clone 的那個

不用說去留、直接不留的：項目目錄同一個路徑有一模一樣的檔；__pycache__、node_modules、
*.pyc、.DS_Store。

輸出：
  decide  local/measure.md  1 file   308 B      要決定的，一行一項；有這種行就什麼都沒動，結束碼 1
  kept    local/measure.md -> <項目目錄裡的路徑>
  cleared <worktree>                            清掉了，結束碼 0
  refused <原因>                                沒有清，結束碼 2：還沒合併、有沒提交的修改、有程序還在裡面、
                                                submodule 有沒推的東西、git 讀不出來、是主目錄
用 Orca 清（`orca worktree rm`），Orca 不認得它時用 git。只用 Python 3.9 以上的標準函式庫。
"""

import argparse
import filecmp
import os
import re
import shutil
import subprocess
import sys

SHELL = re.compile(r"-?(\S*/)?(ba|z|fi|da|k)?sh( -(l|i|il|li))?$")
REMADE = re.compile(r"(^|/)(__pycache__|node_modules)(/|$)|\.pyc$|(^|/)\.DS_Store$")


def run(args, cwd=None):
    try:
        done = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, "", str(error)
    return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")


def git(root, *args):
    code, out, _err = run(["git", "-c", "core.quotepath=false", "-C", root] + list(args))
    return out if code == 0 else None


class Unreadable(Exception):
    """git could not say: treating that as "nothing there" would delete what it could not list."""


def must(root, *args):
    code, out, error = run(["git", "-c", "core.quotepath=false", "-C", root] + list(args))
    if code != 0:
        raise Unreadable("git %s failed in %s: %s" % (args[0], root, error.strip()))
    return out


def inside(path, tree):
    return path == tree or path.startswith(tree + os.sep)


def in_use(tree):
    """[(pid, command, [files it is writing])] for processes working inside tree, or None when it cannot be told.

    A bare shell is left out: Orca keeps one open in every worktree. So is whatever called this.
    """
    tree = os.path.realpath(tree)
    found = {}
    if os.path.isdir("/proc/self/fd"):
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                if inside(os.readlink("/proc/%s/cwd" % pid), tree):
                    found.setdefault(pid, set())
            except OSError:  # another user's process, or gone already
                pass
    else:
        code, out, _error = run(["lsof", "-nP", "-w", "-Fpfan"])  # exits 1 when it could not read some process
        if not out:
            return None
        pid = kind = mode = ""
        for line in out.splitlines():
            tag, value = line[:1], line[1:]
            if tag == "p":
                pid = value
            elif tag == "f":
                kind, mode = value, ""
            elif tag == "a":
                mode = value
            elif tag == "n" and inside(value, tree):
                writing = kind.isdigit() and mode in ("w", "u")
                if kind == "cwd" or writing:
                    found.setdefault(pid, set()).update([os.path.relpath(value, tree)] if writing else [])
    if not found:
        return []
    table = {}
    for line in run(["ps", "-A", "-o", "pid=,ppid=,command="])[1].splitlines():
        cols = line.split(None, 2)
        if len(cols) == 3:
            table[cols[0]] = (cols[1], cols[2])
    mine, pid = set(), str(os.getpid())
    while pid in table and pid not in mine:
        mine.add(pid)
        pid = table[pid][0]
    return [(pid, table[pid][1], sorted(names)) for pid, names in sorted(found.items(), key=lambda row: int(row[0]))
            if pid in table and pid not in mine and (names or not SHELL.match(table[pid][1]))]


def hidden_edits(tree):
    """Files git was told not to look at (skip-worktree, assume-unchanged) whose contents were changed."""
    flagged = [row[2:] for row in must(tree, "ls-files", "-v", "-z").split("\0") if row and (row[0] == "S" or row[0].islower())]
    out = []
    for name in flagged:
        if os.path.lexists(os.path.join(tree, name)):
            entry = must(tree, "ls-files", "-s", "--", ":(literal)" + name).split()
            if os.path.islink(os.path.join(tree, name)) or must(tree, "hash-object", "--", name).strip() != entry[1]:
                out.append(name)
    return out


def submodule_work(tree):
    """What only exists in a submodule checked out here: its own files and commits go with the worktree."""
    out = []
    for row in must(tree, "ls-files", "-s", "-z").split("\0"):
        name = row.partition("\t")[2]
        if row.startswith("160000") and os.path.lexists(os.path.join(tree, name, ".git")):
            path = os.path.join(tree, name)
            out += ["%s/%s" % (name, line[3:]) for line in must(path, "status", "--porcelain", "--ignored").splitlines()]
            out += ["%s: %s" % (name, line) for line in
                    must(path, "log", "--format=%h %s", "HEAD", "--branches", "--not", "--remotes").splitlines()]
    return out


def files_under(root, relative):
    """Every file and link under one path, relative to root."""
    path = os.path.join(root, relative)
    if os.path.islink(path) or not os.path.isdir(path):
        return [relative.rstrip("/")]
    out = []
    for folder, dirs, names in os.walk(path):
        linked = [name for name in dirs if os.path.islink(os.path.join(folder, name))]
        for name in names + linked:
            out.append(os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/"))
    return sorted(out)


def same(one, other):
    if os.path.islink(one) or os.path.islink(other):
        return os.path.islink(one) and os.path.islink(other) and os.readlink(one) == os.readlink(other)
    return os.path.isfile(one) and os.path.isfile(other) and filecmp.cmp(one, other, shallow=False)


def covers(choice, name):
    return choice == "" or name == choice or name.startswith(choice + "/")


def size(number):
    for unit in ("B", "KB", "MB"):
        if number < 1024:
            return "%d %s" % (number, unit)
        number /= 1024
    return "%.1f GB" % number


def hide_scratch(root):
    """Keep .scratch/ out of every commit, on this machine only."""
    if git(root, "check-ignore", "-q", ".scratch/kept/x") is None:
        path = os.path.join(root, must(root, "rev-parse", "--git-path", "info/exclude").strip())
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("\n.scratch/\n")


def refuse(why):
    print("refused %s" % why)
    return 2


def choices(values, tree):
    out = []
    for value in values or []:
        path = os.path.realpath(value) if os.path.isabs(value) else value
        if os.path.isabs(path):
            path = os.path.relpath(path, tree)
        out.append(os.path.normpath(path).replace(os.sep, "/"))
    return ["" if path == "." else path for path in out]


def main(argv=None):
    try:
        return clear(argv)
    except Unreadable as error:
        return refuse(str(error))


def clear(argv):
    parser = argparse.ArgumentParser(description="remove a merged worktree without losing ignored files")
    parser.add_argument("worktree")
    parser.add_argument("--keep", nargs="+", action="extend")
    parser.add_argument("--drop", nargs="+", action="extend")
    parser.add_argument("--into")
    args = parser.parse_args(argv)
    top = git(args.worktree, "rev-parse", "--show-toplevel") if os.path.isdir(args.worktree) else None
    if not top:
        return refuse("not a git worktree: %s" % args.worktree)
    tree = os.path.realpath(top.strip())
    checkouts = [os.path.realpath(line[9:]) for line in must(tree, "worktree", "list", "--porcelain").splitlines() if line.startswith("worktree ")]
    if tree == checkouts[0]:
        return refuse("this is the main checkout")
    into = os.path.realpath((git(args.into or os.getcwd(), "rev-parse", "--show-toplevel") or "").strip() or os.sep)
    if args.into and (into not in checkouts or into == tree):
        return refuse("--into is not another checkout of this repo: %s" % args.into)
    main_tree = into if into in checkouts and into != tree else checkouts[0]
    if git(main_tree, "merge-base", "--is-ancestor", must(tree, "rev-parse", "HEAD").strip(), "HEAD") is None:
        return refuse("its commits are not in %s yet%s" % (
            main_tree, "" if args.into or len(checkouts) < 3 else " (merged into another checkout? name it with --into)"))
    only_here = submodule_work(tree)
    if only_here:
        return refuse("a submodule holds work that is nowhere else:\n" + "\n".join(only_here))
    changed = must(tree, "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=none").splitlines()
    changed += ["hidden from git status: " + name for name in hidden_edits(tree)]
    if changed:
        return refuse("uncommitted changes:\n" + "\n".join(changed))
    busy = in_use(tree)
    if busy is None and os.name != "nt":
        return refuse("could not tell whether something is still running in it: lsof gave no answer")
    if busy:
        return refuse("still running in it:\n%s\nLook at what each one is. Work that is not finished: leave the worktree, and say so. "
                      "A session that has reported and is done: close it (orca terminal close --terminal <handle>), then run this again."
                      % "\n".join("  %s %s%s" % (pid, command[:110], "  writing " + ", ".join(files[:3]) if files else "") for pid, command, files in busy))

    listed = must(tree, "ls-files", "-z", "--others", "--directory", "--no-empty-directory").split("\0")
    listed += must(tree, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory", "--no-empty-directory").split("\0")
    names = set()
    for entry in listed:
        if entry:
            names.update(files_under(tree, entry))
    keep, drop = choices(args.keep, tree), choices(args.drop, tree)
    open_names, kept = [], []
    for name in sorted(names):
        # the deeper of two choices wins, so one file can be kept out of a dropped folder
        choice = max([(len(c), "keep") for c in keep if covers(c, name)] + [(len(c), "drop") for c in drop if covers(c, name)] or [(-1, None)])[1]
        if choice == "keep":
            kept.append(name)
        elif choice is None and not REMADE.search(name) and not same(os.path.join(tree, name), os.path.join(main_tree, name)):
            open_names.append(name)
    wrong = [c for c in keep + drop if not any(covers(c, name) for name in names)]
    if wrong:
        return refuse("nothing outside git is at: %s" % ", ".join(wrong))
    if open_names:
        groups = {}
        for name in open_names:
            groups.setdefault(name.split("/")[0], []).append(name)
        for top_name, members in sorted(groups.items()):
            # a few files are named one by one, so what they are can be judged; a big folder is one line
            for label, group in [(name, [name]) for name in members] if len(members) <= 8 else [(top_name + "/", members)]:
                total = sum(os.lstat(os.path.join(tree, name)).st_size for name in group)
                print("decide  %s  %d file%s  %s" % (label, len(group), "" if len(group) == 1 else "s", size(total)))
        print("nothing was removed. Open what you cannot place, then run again with --keep and --drop for each line.")
        return 1

    branch = (git(tree, "symbolic-ref", "--short", "-q", "HEAD") or "").strip()
    for name in kept:
        source, target = os.path.join(tree, name), os.path.join(main_tree, name)
        if os.path.lexists(target) and not same(source, target):
            target = os.path.join(main_tree, ".scratch", "kept", re.sub(r"[^A-Za-z0-9._-]", "-", branch or "worktree"), name)
            hide_scratch(main_tree)
            if os.path.lexists(target) and not same(source, target):
                return refuse("%s is already there with other contents" % target)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if not os.path.lexists(target):
            shutil.copy2(source, target, follow_symlinks=False)
        if not same(source, target):
            return refuse("could not copy %s" % name)
        print("kept    %s -> %s" % (name, target))

    code, _out, error = run(["orca", "worktree", "rm", "--worktree", "path:" + tree, "--force", "--delete-branch", "--json"])
    if os.path.isdir(tree) and os.path.exists(os.path.join(tree, ".git")):
        if run(["git", "-C", main_tree, "worktree", "remove", "--force", tree])[0] != 0:
            return refuse("could not remove it: %s" % error.strip())
    if branch and git(main_tree, "rev-parse", "--verify", "-q", "refs/heads/" + branch):
        if git(main_tree, "branch", "-d", branch) is None:
            print("branch  %s is still there: git would not delete it" % branch)
    print("cleared %s" % tree)
    return 0


if __name__ == "__main__":
    sys.exit(main())
