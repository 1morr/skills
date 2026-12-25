"""Check that every skill under skills/ keeps the format AGENTS.md asks for.

usage: python3 -m unittest discover -s tests
Each failure names the skill and the file. Python 3.9, standard library only.
"""
import re
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "skills"
MODEL_INVOKED = {"before-after"}  # the model may load these on its own; every other skill is manual-only
MAX_BODY_BYTES = 18000


def split(text):
    """Return (frontmatter lines, body) of a SKILL.md."""
    found = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    return (found.group(1).split("\n"), found.group(2)) if found else ([], text)


class FormatTest(unittest.TestCase):
    def each(self, check):
        """Run check(skill folder) for every skill, reporting each skill's failure on its own."""
        skills = sorted(d for d in SKILLS.iterdir() if d.is_dir())
        self.assertTrue(skills, "no skills found under %s" % SKILLS)
        for skill in skills:
            with self.subTest(skill=skill.name):
                check(skill)

    def test_frontmatter(self):
        def check(skill):
            front, _ = split((skill / "SKILL.md").read_text(encoding="utf-8"))
            keys = dict(line.split(":", 1) for line in front if re.match(r"[\w-]+:", line))
            self.assertEqual(len(keys), len(front), "frontmatter has a line that is not `key: value` (multi-line description?)")
            self.assertEqual(keys.get("name", "").strip(), skill.name, "name must equal the folder name")
            self.assertTrue(keys.get("description", "").strip(), "description is missing or empty")
            manual = keys.get("disable-model-invocation", "").strip() == "true"
            self.assertEqual(manual, skill.name not in MODEL_INVOKED,
                             "disable-model-invocation: true belongs on every skill except %s" % sorted(MODEL_INVOKED))

        self.each(check)

    def test_codex_policy_matches(self):
        def check(skill):
            text = (skill / "agents" / "openai.yaml").read_text(encoding="utf-8")
            found = re.search(r"^\s*allow_implicit_invocation:\s*(true|false)\s*$", text, re.M)
            self.assertTrue(found, "agents/openai.yaml needs policy.allow_implicit_invocation")
            self.assertEqual(found.group(1) == "true", skill.name in MODEL_INVOKED)

        self.each(check)

    def test_entry_file_stays_short(self):
        def check(skill):
            _, body = split((skill / "SKILL.md").read_text(encoding="utf-8"))
            size = len(body.encode("utf-8"))
            self.assertLessEqual(size, MAX_BODY_BYTES, "SKILL.md body is %d bytes" % size)

        self.each(check)

    def test_links_stay_inside_the_skill(self):
        def check(skill):
            for page in sorted(skill.rglob("*.md")):
                for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", page.read_text(encoding="utf-8")):
                    if re.match(r"[a-z][a-z0-9+.-]*:", target):
                        continue  # a URL
                    where = (page.parent / target).resolve()
                    name = "%s links to %s" % (page.relative_to(SKILLS), target)
                    self.assertIn(skill.resolve(), [where] + list(where.parents), name + ", outside the skill")
                    self.assertTrue(where.exists(), name + ", which does not exist")

        self.each(check)

    def test_scripts_come_with_tests(self):
        def check(skill):
            if list((skill / "scripts").glob("*.py")):
                self.assertTrue(list((skill / "tests").glob("test_*.py")), "has scripts but no tests/test_*.py")

        self.each(check)


if __name__ == "__main__":
    unittest.main()
