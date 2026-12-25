"""Break a copy of skills/ one way at a time and confirm test_format.py fails on it.

usage: python3 -m unittest discover -s tests
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent / "skills"


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text, "%s no longer contains %r" % (path, old)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def append(path, text):
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


def crlf_over_the_limit(copy):
    page = copy / "bakeoff" / "SKILL.md"
    lines = page.read_text(encoding="utf-8") + "x\n" * 6001  # 12,002 bytes with LF, 18,003 with CRLF
    page.write_bytes(lines.replace("\n", "\r\n").encode("utf-8"))


def shell_script_without_tests(copy):
    shutil.rmtree(copy / "bakeoff" / "tests")
    shutil.rmtree(copy / "bakeoff" / "scripts")
    (copy / "bakeoff" / "scripts" / "sub").mkdir(parents=True)
    (copy / "bakeoff" / "scripts" / "sub" / "run.sh").write_text("#!/bin/bash\n")


BREAKS = {
    "name differs from the folder": (
        "test_frontmatter", lambda c: edit(c / "bakeoff" / "SKILL.md", "name: bakeoff", "name: bake-off")),
    "manual-only skill without the key": (
        "test_frontmatter", lambda c: edit(c / "steer" / "SKILL.md", "disable-model-invocation: true\n", "")),
    "model-invoked skill with the key set to false": (
        "test_frontmatter", lambda c: edit(c / "before-after" / "SKILL.md", "\n---\n\n", "\ndisable-model-invocation: false\n---\n\n")),
    "description is an empty block scalar": (
        "test_frontmatter", lambda c: edit(c / "bakeoff" / "SKILL.md", "description: ", "description: >-\nx: ")),
    "policy value under another key": (
        "test_codex_policy_matches", lambda c: edit(c / "steer" / "agents" / "openai.yaml", "policy:", "unrelated:")),
    "policy value flipped": (
        "test_codex_policy_matches",
        lambda c: edit(c / "before-after" / "agents" / "openai.yaml", "allow_implicit_invocation: true", "allow_implicit_invocation: false")),
    "body over the limit only when counted in raw bytes": ("test_entry_file_stays_short", crlf_over_the_limit),
    "inline link out of the skill": (
        "test_links_stay_inside_the_skill", lambda c: append(c / "steer" / "retro.md", "\n見 [規則](../../AGENTS.md)\n")),
    "titled link out of the skill": (
        "test_links_stay_inside_the_skill", lambda c: append(c / "steer" / "retro.md", '\n見 [規則](../../AGENTS.md "rules")\n')),
    "reference link out of the skill": (
        "test_links_stay_inside_the_skill", lambda c: append(c / "steer" / "retro.md", "\n見 [規則][r]\n\n[r]: ../../AGENTS.md\n")),
    "link to a file that is not there": (
        "test_links_stay_inside_the_skill", lambda c: append(c / "steer" / "retro.md", "\n見 [沒有](nope.md)\n")),
    "shell script in a subfolder and no tests": ("test_scripts_come_with_tests", shell_script_without_tests),
}


class CatchesTest(unittest.TestCase):
    def run_format(self, skills):
        done = subprocess.run([sys.executable, "-m", "unittest", "test_format"], cwd=str(HERE),
                              env=dict(os.environ, SKILLS_DIR=str(skills)), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def test_each_break_fails_the_check_it_belongs_to(self):
        for name, (expected, break_it) in BREAKS.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                copy = Path(tmp) / "skills"
                shutil.copytree(str(SKILLS), str(copy), ignore=shutil.ignore_patterns("__pycache__"))
                break_it(copy)
                code, out = self.run_format(copy)
                self.assertNotEqual(code, 0, "not caught:\n" + out)
                self.assertIn("FAIL: %s " % expected, out)

    def test_an_untouched_copy_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "skills"
            shutil.copytree(str(SKILLS), str(copy), ignore=shutil.ignore_patterns("__pycache__"))
            code, out = self.run_format(copy)
            self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
