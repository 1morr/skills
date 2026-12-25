"""Tests for scripts/bakeoff.py. Run: python3 -m unittest discover -s skills/bakeoff/tests"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "bakeoff.py")
REQUEST = "我想做一個跟室友分攤家裡開支的小工具，\n幾個模型各出一份方案給我比。  「水電」要分 $HOME `x`\n"


def run(*args, **kwargs):
    done = subprocess.run([sys.executable, SCRIPT] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          **kwargs)
    return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")


def git(repo, *args):
    subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid"] + list(args),
                   check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class BakeoffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = os.path.join(self.tmp, "home")
        self.request = os.path.join(self.tmp, "request.txt")
        with open(self.request, "w", encoding="utf-8") as handle:
            handle.write(REQUEST)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def new(self, *extra):
        code, out, err = run("new", "--request-file", self.request, "--home", self.home, *extra)
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("run "))
        folder = lines[0][4:]
        candidates = {}
        for line in lines[1:]:
            name, brief, filename = line.split(" ")
            candidates[name] = (brief[len("brief="):], filename[len("file="):])
        return folder, candidates

    def repo(self):
        project = os.path.join(self.tmp, "project")
        os.makedirs(project)
        git(project, "init", "-q", "-b", "main")
        with open(os.path.join(project, "app.txt"), "w") as handle:
            handle.write("v1\n")
        git(project, "add", "-A")
        git(project, "commit", "-q", "-m", "start")
        return project

    def deliver(self, candidates, names, text="方案 %s"):
        places = []
        for name in names:
            workdir = os.path.join(self.tmp, "work-" + name)
            os.makedirs(workdir, exist_ok=True)
            with open(os.path.join(workdir, candidates[name][1]), "w", encoding="utf-8") as handle:
                handle.write(text % name)
            places.append("%s=%s" % (name, workdir))
        return places

    def test_brief_carries_the_request_unchanged(self):
        folder, candidates = self.new("--names", "neon,opus,codex")
        self.assertEqual(len(candidates), 3)
        with open(os.path.join(folder, "request.txt"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), REQUEST)
        for brief, filename in candidates.values():
            with open(brief, encoding="utf-8") as handle:
                text = handle.read()
            self.assertIn("<<<\n" + REQUEST.rstrip("\n") + "\n>>>", text)
            self.assertIn(filename, text)
            self.assertNotIn("{{", text)
            self.assertIn("還沒有代碼", text)

    def test_briefs_differ_only_in_the_file_to_hand_in(self):
        _, candidates = self.new("--names", "a,b")
        texts = []
        for brief, filename in candidates.values():
            with open(brief, encoding="utf-8") as handle:
                texts.append(handle.read().replace(filename, "FILE"))
        self.assertEqual(texts[0], texts[1])
        self.assertNotEqual(candidates["a"][1], candidates["b"][1])

    def test_brief_names_do_not_leak_the_candidate(self):
        _, candidates = self.new("--names", "neon,opus")
        for name, (brief, filename) in candidates.items():
            self.assertNotIn(name, os.path.basename(brief))
            self.assertNotIn(name, filename)
            with open(brief, encoding="utf-8") as handle:
                self.assertNotIn(name, handle.read())

    def test_project_and_context_and_try(self):
        project = self.repo()
        extra = os.path.join(self.tmp, "notes.md")
        with open(extra, "w", encoding="utf-8") as handle:
            handle.write("背景")
        folder, candidates = self.new("--names", "a,b", "--project", project, "--context", extra, "--try")
        with open(candidates["a"][0], encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("先讀過裡面現有的代碼", text)
        self.assertIn(os.path.join(folder, "context", "notes.md"), text)
        self.assertIn("能試的小版本", text)
        self.assertTrue(os.path.isfile(os.path.join(folder, "context", "notes.md")))

    def test_new_rejects_bad_input(self):
        for names in ("solo", "a,a", "a,b=c"):
            code, _, _ = run("new", "--request-file", self.request, "--home", self.home, "--names", names)
            self.assertEqual(code, 2, names)
        empty = os.path.join(self.tmp, "empty.txt")
        open(empty, "w").close()
        code, _, _ = run("new", "--request-file", empty, "--home", self.home, "--names", "a,b")
        self.assertEqual(code, 2)

    def test_collect_shuffles_hides_and_reveal_tells(self):
        seen = set()
        for _ in range(12):
            folder, candidates = self.new("--names", "neon,opus,codex")
            code, out, _ = run("collect", "--run", folder, *self.deliver(candidates, ["neon", "opus", "codex"]))
            self.assertEqual(code, 0)
            for name in ("neon", "opus", "codex"):
                self.assertNotIn(name, out)
            lines = out.splitlines()
            self.assertEqual([line.split(" ")[0] for line in lines], ["A", "B", "C"])
            with open(os.path.join(folder, "A.md"), encoding="utf-8") as handle:
                first = handle.read()
            code, told, _ = run("reveal", "--run", folder)
            self.assertEqual(code, 0)
            mapping = dict(line.split(" ") for line in told.splitlines())
            self.assertEqual(first, "方案 %s" % mapping["A"])
            self.assertEqual(sorted(mapping.values()), ["codex", "neon", "opus"])
            seen.add(mapping["A"])
            shutil.rmtree(os.path.join(self.tmp, "work-neon"))
            shutil.rmtree(os.path.join(self.tmp, "work-opus"))
            shutil.rmtree(os.path.join(self.tmp, "work-codex"))
        self.assertGreater(len(seen), 1, "A was the same candidate twelve times in a row")

    def test_collect_moves_the_files_out_of_the_workdirs(self):
        folder, candidates = self.new("--names", "a,b")
        places = self.deliver(candidates, ["a", "b"])
        run("collect", "--run", folder, *places)
        for name in ("a", "b"):
            self.assertFalse(os.path.exists(os.path.join(self.tmp, "work-" + name, candidates[name][1])))

    def test_collect_resets_file_times(self):
        folder, candidates = self.new("--names", "a,b")
        places = self.deliver(candidates, ["a", "b"])
        old = 1000000000
        for name in ("a", "b"):
            os.utime(os.path.join(self.tmp, "work-" + name, candidates[name][1]), (old, old + (name == "b") * 500))
        run("collect", "--run", folder, *places)
        times = [os.path.getmtime(os.path.join(folder, letter + ".md")) for letter in "AB"]
        self.assertGreater(min(times), old + 1000)
        self.assertLess(abs(times[0] - times[1]), 5)

    def test_collect_reports_missing_and_empty(self):
        folder, candidates = self.new("--names", "a,b,c")
        places = self.deliver(candidates, ["a", "b"])
        workdir = os.path.join(self.tmp, "work-c")
        os.makedirs(workdir)
        open(os.path.join(workdir, candidates["c"][1]), "w").close()
        code, out, _ = run("collect", "--run", folder, *(places + ["c=" + workdir]))
        self.assertEqual(code, 0)
        self.assertIn("missing c", out.splitlines())
        self.assertEqual(len([line for line in out.splitlines() if line[0] in "AB" and line[1] == " "]), 2)
        _, told, _ = run("reveal", "--run", folder)
        self.assertIn("missing c", told.splitlines())

    def test_collect_with_one_left_exits_1_and_twice_is_refused(self):
        folder, candidates = self.new("--names", "a,b")
        places = self.deliver(candidates, ["a"])
        code, out, _ = run("collect", "--run", folder, *places)
        self.assertEqual(code, 1)
        self.assertIn("missing b", out)
        code, _, err = run("collect", "--run", folder, *places)
        self.assertEqual(code, 2)
        self.assertIn("already collected", err)

    def test_collect_rejects_unknown_names(self):
        folder, _ = self.new("--names", "a,b")
        code, _, _ = run("collect", "--run", folder, "z=" + self.tmp)
        self.assertEqual(code, 2)

    def test_check_same_then_each_kind_of_change(self):
        project = self.repo()
        folder, _ = self.new("--names", "a,b", "--project", project)
        self.assertEqual(run("check", "--run", folder)[:2], (0, "same\n"))

        with open(os.path.join(project, "stray.md"), "w") as handle:
            handle.write("x")
        code, out, _ = run("check", "--run", folder)
        self.assertEqual(code, 1)
        self.assertIn("new uncommitted: ?? stray.md", out)
        os.remove(os.path.join(project, "stray.md"))

        git(project, "branch", "extra")
        code, out, _ = run("check", "--run", folder)
        self.assertEqual(code, 1)
        self.assertIn("new branch: refs/heads/extra", out)
        git(project, "branch", "-D", "extra")

        tree = os.path.join(self.tmp, "tree")
        git(project, "worktree", "add", "-q", "-b", "side", tree)
        code, out, _ = run("check", "--run", folder)
        self.assertEqual(code, 1)
        self.assertIn("new worktree", out)
        git(project, "worktree", "remove", tree)
        git(project, "branch", "-D", "side")
        self.assertEqual(run("check", "--run", folder)[:2], (0, "same\n"))

        git(project, "commit", "-q", "--allow-empty", "-m", "moved")
        code, out, _ = run("check", "--run", folder)
        self.assertEqual(code, 1)
        self.assertIn("HEAD moved", out)

    def test_check_accepts_only_the_branch_the_user_picked(self):
        project = self.repo()
        folder, _ = self.new("--names", "a,b", "--project", project, "--try")
        git(project, "branch", "picked")
        git(project, "branch", "other")
        code, out, _ = run("check", "--run", folder, "--keep", "picked")
        self.assertEqual(code, 1, "另一條留下來的分支仍然要報")
        self.assertIn("new branch: refs/heads/other", out)
        self.assertNotIn("refs/heads/picked", out.replace("kept branch: refs/heads/picked", ""))
        git(project, "branch", "-D", "other")
        code, out, _ = run("check", "--run", folder, "--keep", "picked")
        self.assertEqual((code, out.splitlines()[-1]), (0, "same"))
        self.assertIn("kept branch: refs/heads/picked", out)
        code, out, _ = run("check", "--run", folder, "--keep", "nope")
        self.assertEqual(code, 1)
        self.assertIn("no such branch: nope", out)

    def test_check_keeps_changes_that_were_there_before(self):
        project = self.repo()
        with open(os.path.join(project, "wip.md"), "w") as handle:
            handle.write("half done")
        folder, _ = self.new("--names", "a,b", "--project", project)
        self.assertEqual(run("check", "--run", folder)[:2], (0, "same\n"))

    def test_check_without_a_git_project(self):
        folder, _ = self.new("--names", "a,b")
        self.assertEqual(run("check", "--run", folder)[:2], (0, "no project\n"))
        plain = os.path.join(self.tmp, "plain")
        os.makedirs(plain)
        folder, _ = self.new("--names", "a,b", "--project", plain)
        self.assertEqual(run("check", "--run", folder)[:2], (0, "no project\n"))

    def test_state_file_is_plain_json(self):
        folder, _ = self.new("--names", "a,b")
        with open(os.path.join(folder, "state.json"), encoding="utf-8") as handle:
            state = json.load(handle)
        self.assertEqual(sorted(state["candidates"]), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
