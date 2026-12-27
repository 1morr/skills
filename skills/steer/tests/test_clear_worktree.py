"""Tests for scripts/clear_worktree.py. Run: python3 -m unittest discover -s skills/steer/tests"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "clear_worktree.py")


class ClearTests(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="clear-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.root, self.tree = os.path.join(self.base, "main"), os.path.join(self.base, "side")
        os.makedirs(self.root)
        # no Orca here: a stand-in that fails, so the script falls back to git
        os.makedirs(os.path.join(self.base, "bin"))
        with open(os.path.join(self.base, "bin", "orca"), "w") as handle:
            handle.write("#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(self.base, "bin", "orca"), 0o755)
        self.git("init", "-q", "-b", "main")
        for key, value in (("user.email", "t@example.invalid"), ("user.name", "T"), ("commit.gpgsign", "false")):
            self.git("config", key, value)
        self.write(self.root, ".gitignore", "local/\nbuild/\n__pycache__/\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")
        self.git("worktree", "add", "-q", self.tree, "-b", "me/t002")
        self.write(self.tree, "app.py", "1\n")
        self.git("add", "-A", at=self.tree)
        self.git("commit", "-q", "-m", "feat: app", at=self.tree)
        self.write(self.tree, "local/notes.md", "measured\n")
        self.write(self.tree, "build/cache.bin", "x" * 3000)
        self.write(self.tree, "__pycache__/a.pyc", "x")

    def git(self, *args, **kwargs):
        subprocess.run(["git", "-C", kwargs.get("at", self.root)] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

    def merge(self):
        self.git("merge", "-q", "--no-ff", "me/t002", "-m", "merge")

    def write(self, root, name, text):
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)

    def read(self, name):
        with open(os.path.join(self.root, name)) as handle:
            return handle.read()

    def clear(self, *args):
        env = dict(os.environ, PATH=os.path.join(self.base, "bin") + os.pathsep + os.environ["PATH"])
        done = subprocess.run([sys.executable, SCRIPT, self.tree] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        return done.returncode, done.stdout.decode("utf-8") + done.stderr.decode("utf-8")

    def test_removes_nothing_until_every_ignored_file_is_placed(self):
        self.merge()
        for args in ((), ("--drop", "build"), ("--keep", "local")):
            code, out = self.clear(*args)
            self.assertEqual(code, 1, out)
            self.assertTrue(os.path.isfile(os.path.join(self.tree, "local/notes.md")), out)
        self.assertIn("decide  local/notes.md  1 file", self.clear()[1])
        self.assertNotIn("__pycache__", self.clear()[1])

    def test_keeps_what_is_named_and_clears_the_rest_with_the_branch(self):
        self.merge()
        code, out = self.clear("--keep", "local", "--drop", "build")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("local/notes.md"), "measured\n")
        self.assertFalse(os.path.exists(os.path.join(self.root, "build")))
        self.assertFalse(os.path.exists(self.tree))
        branches = subprocess.check_output(["git", "-C", self.root, "branch"]).decode()
        self.assertNotIn("t002", branches)

    def test_never_overwrites_a_file_of_the_same_name(self):
        self.merge()
        self.write(self.root, "local/notes.md", "older\n")
        code, out = self.clear("--keep", "local", "--drop", "build")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.read("local/notes.md"), self.read(".scratch/kept/me-t002/local/notes.md")), ("older\n", "measured\n"))

    def test_a_kept_secret_stays_ignored_by_git(self):
        self.write(self.root, ".git/info/exclude", ".env\n")
        self.merge()
        self.write(self.root, ".env", "A=1\n")
        self.write(self.tree, ".env", "A=2\n")
        code, out = self.clear("--keep", ".env", "--drop", "build", "local")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.read(".env"), self.read(".scratch/kept/me-t002/.env")), ("A=1\n", "A=2\n"))
        self.assertEqual(subprocess.check_output(["git", "-C", self.root, "status", "--porcelain"]), b"")

    def refused(self, *args):
        code, out = self.clear(*(args or ("--drop", "build", "local")))
        self.assertEqual(code, 2, out)
        self.assertTrue(os.path.isdir(self.tree), out)
        return out

    def test_refuses_while_something_is_still_running_in_it(self):
        self.merge()
        job = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], cwd=self.tree)
        log = open(os.path.join(self.tree, "build", "run.log"), "w")
        writer = subprocess.Popen(["sleep", "61"], cwd=self.base, stdout=log)
        log.close()
        self.addCleanup(lambda: [(p.kill(), p.wait()) for p in (job, writer) if p.poll() is None])
        out = self.refused("--keep", "build", "--drop", "local")
        self.assertIn("%d " % job.pid, out)
        if not os.path.isdir("/proc/self/fd"):
            self.assertIn("writing build/run.log", out)
        for process in (job, writer):
            process.kill()
            process.wait()
        self.assertEqual(self.clear("--drop", "build", "local")[0], 0)

    def test_a_bare_shell_left_open_does_not_count(self):
        self.merge()
        shell = subprocess.Popen(["/bin/sh"], cwd=self.tree, stdin=subprocess.PIPE)
        self.addCleanup(lambda: (shell.stdin.close(), shell.wait()))
        code, out = self.clear("--drop", "build", "local")
        self.assertEqual(code, 0, out)

    def test_refuses_when_git_cannot_say_what_is_there(self):
        self.merge()
        self.write(self.tree, "app.py", "2\n")
        self.write(self.root, ".git/worktrees/side/index", "garbage")
        self.assertIn("failed", self.refused())

    def test_refuses_edits_that_git_status_hides(self):
        self.merge()
        for flag in ("--skip-worktree", "--assume-unchanged"):
            self.git("update-index", flag, "app.py", at=self.tree)
            self.write(self.tree, "app.py", flag)
            self.assertIn("app.py", self.refused())
            self.write(self.tree, "app.py", "1\n")
            self.git("update-index", "--no-skip-worktree", "--no-assume-unchanged", "app.py", at=self.tree)
        self.git("update-index", "--skip-worktree", "app.py", at=self.tree)
        self.assertEqual(self.clear("--drop", "build", "local")[0], 0)

    def test_refuses_work_that_only_exists_in_a_submodule(self):
        lib = os.path.join(self.base, "lib")
        shutil.copytree(self.root, lib, ignore=shutil.ignore_patterns("worktrees"))
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", lib, "lib", at=self.tree)
        self.git("commit", "-q", "-m", "chore: lib", at=self.tree)
        self.merge()
        self.write(self.tree, "lib/notes.txt", "1\n")
        self.assertIn("lib/notes.txt", self.refused())
        self.git("add", "-A", at=os.path.join(self.tree, "lib"))
        self.git("-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "only here", at=os.path.join(self.tree, "lib"))
        self.refused()
        self.git("reset", "-q", "--hard", "HEAD~1", at=os.path.join(self.tree, "lib"))
        code, out = self.clear("--drop", "build", "local")
        self.assertEqual(code, 0, out)

    def test_a_project_kept_in_a_worktree_is_named_with_into(self):
        home, side = os.path.join(self.base, "home"), self.tree
        self.git("worktree", "add", "-q", home, "-b", "release")
        self.git("merge", "-q", "--no-ff", "me/t002", "-m", "merge", at=home)
        self.assertIn("--into", self.refused())
        self.assertIn("not another checkout", self.refused("--into", side, "--drop", "build", "local"))
        code, out = self.clear("--into", home, "--keep", "local", "--drop", "build")
        self.assertEqual(code, 0, out)
        self.assertTrue(os.path.isfile(os.path.join(home, "local/notes.md")))
        self.assertNotIn("t002", subprocess.check_output(["git", "-C", self.root, "branch"]).decode())

    def test_identical_copies_and_an_empty_list_need_no_answer(self):
        self.merge()
        self.write(self.root, "local/notes.md", "measured\n")
        shutil.rmtree(os.path.join(self.tree, "build"))
        code, out = self.clear()
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(self.tree))

    def test_one_file_can_be_kept_out_of_a_dropped_folder(self):
        self.merge()
        self.write(self.tree, "build/report.txt", "slow\n")
        code, out = self.clear("--drop", "build", "local", "--keep", "build/report.txt")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("build/report.txt"), "slow\n")
        self.assertFalse(os.path.exists(os.path.join(self.root, "build/cache.bin")))

    def test_refuses_unmerged_changed_and_main_and_unknown_paths(self):
        self.assertIn("not in", self.clear("--drop", "build", "local")[1])
        self.merge()
        self.assertIn("nothing outside git is at: locals", self.clear("--keep", "locals")[1])
        self.write(self.tree, "app.py", "2\n")
        code, out = self.clear("--drop", "build", "local")
        self.assertEqual(code, 2)
        self.assertIn("uncommitted", out)
        self.assertTrue(os.path.isdir(self.tree))
        self.tree = self.root
        self.assertIn("main checkout", self.clear()[1])

    def test_untracked_files_and_big_folders_are_listed(self):
        self.merge()
        self.write(self.tree, "draft notes.txt", "1\n")
        for number in range(12):
            self.write(self.tree, "build/%d.o" % number, "x")
        code, out = self.clear()
        self.assertEqual(code, 1)
        self.assertIn("decide  draft notes.txt  1 file", out)
        self.assertIn("decide  build/  13 files", out)


if __name__ == "__main__":
    unittest.main()
