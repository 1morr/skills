#!/usr/bin/env python3
"""清掉一個已經合併的 worktree 和它的分支；沒進 git 的檔逐項說了去留才刪。

用法：
  python3 clear_worktree.py <worktree>                              列出要決定的，沒有就直接清掉
  python3 clear_worktree.py <worktree> --keep PATH ... --drop PATH ...
      --keep 搬到主目錄同樣的路徑（那裡有同名而內容不同的檔時，新的那份檔名後面加上分支名）
      --drop 不要了，跟着 worktree 刪掉
      PATH 照列出來的寫，也可以寫裡面更深的一個檔或資料夾；每一項都要說到

不用說去留、直接不留的：主目錄同一個路徑有一模一樣的檔；__pycache__、node_modules、
*.pyc、.DS_Store。

輸出：
  decide  local/measure.md  1 file   308 B      要決定的，一行一項；有這種行就什麼都沒動，結束碼 1
  kept    local/measure.md -> <主目錄裡的路徑>
  cleared <worktree>                            清掉了，結束碼 0
  refused <原因>                                什麼都沒動，結束碼 2：還沒合併、有沒提交的修改、是主目錄
用 Orca 清（`orca worktree rm`），Orca 不認得它時用 git。只用 Python 3.9 以上的標準函式庫。
"""

import argparse
import filecmp
import os
import re
import shutil
import subprocess
import sys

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
    parser = argparse.ArgumentParser(description="remove a merged worktree without losing ignored files")
    parser.add_argument("worktree")
    parser.add_argument("--keep", nargs="+", action="extend")
    parser.add_argument("--drop", nargs="+", action="extend")
    args = parser.parse_args(argv)
    top = git(args.worktree, "rev-parse", "--show-toplevel") if os.path.isdir(args.worktree) else None
    if not top:
        return refuse("not a git worktree: %s" % args.worktree)
    tree = os.path.realpath(top.strip())
    main_tree = os.path.realpath((git(tree, "worktree", "list", "--porcelain") or "").splitlines()[0].split(" ", 1)[1])
    if tree == main_tree:
        return refuse("this is the main checkout")
    if git(main_tree, "merge-base", "--is-ancestor", git(tree, "rev-parse", "HEAD").strip(), "HEAD") is None:
        return refuse("its commits are not in %s yet" % main_tree)
    changed = (git(tree, "status", "--porcelain", "--untracked-files=no") or "").splitlines()
    if changed:
        return refuse("uncommitted changes:\n" + "\n".join(changed))

    listed = (git(tree, "ls-files", "-z", "--others", "--directory", "--no-empty-directory") or "").split("\0")
    listed += (git(tree, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory", "--no-empty-directory") or "").split("\0")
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
            stem, ext = os.path.splitext(target)
            target = "%s-%s%s" % (stem, re.sub(r"[^A-Za-z0-9._-]", "-", branch or "worktree"), ext)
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
