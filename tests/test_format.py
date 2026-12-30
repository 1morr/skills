"""Check that every skill under skills/ keeps the format AGENTS.md asks for.

usage: python3 -m unittest discover -s tests
Each failure names the skill and the file. Python 3.9, standard library only.
Set SKILLS_DIR to check another folder of skills (the tests of this file do).
"""
import os
import re
import unittest
from pathlib import Path

SKILLS = Path(os.environ.get("SKILLS_DIR") or Path(__file__).resolve().parent.parent / "skills").resolve()
MODEL_INVOKED = {"before-after", "bakeoff"}  # the model may load these on its own; every other skill is manual-only
MAX_BODY_BYTES = 18000
FRONT = re.compile(rb"---\r?\n(.*?)\r?\n---\r?\n", re.S)
INLINE_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'(][^)]*)?\)")
REFERENCE_LINK = re.compile(r"^ {0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s|$)", re.M)


def split(raw):
    """Return (frontmatter lines, body bytes) of a SKILL.md read as bytes."""
    found = FRONT.match(raw)
    if not found:
        return [], raw
    return found.group(1).decode("utf-8").replace("\r\n", "\n").split("\n"), raw[found.end():]


def policy(text):
    """The lines nested under the top-level `policy:` key of an openai.yaml."""
    lines, inside, out = text.replace("\r\n", "\n").split("\n"), False, []
    for line in lines:
        if re.match(r"\S", line):
            inside = line.split("#")[0].strip() == "policy:"
        elif inside:
            out.append(line)
    return "\n".join(out)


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
            front, _ = split((skill / "SKILL.md").read_bytes())
            keys = dict(line.split(":", 1) for line in front if re.match(r"[\w-]+:", line))
            self.assertEqual(len(keys), len(front), "frontmatter has a line that is not `key: value` (multi-line description?)")
            self.assertEqual(keys.get("name", "").strip(), skill.name, "name must equal the folder name")
            described = keys.get("description", "").strip()
            self.assertTrue(described and described[0] not in ">|", "description is missing, empty or a block scalar")
            if skill.name in MODEL_INVOKED:
                self.assertNotIn("disable-model-invocation", keys, "a model-invoked skill leaves this key out")
            else:
                self.assertEqual(keys.get("disable-model-invocation", "").strip(), "true",
                                 "every skill except %s is manual-only" % sorted(MODEL_INVOKED))

        self.each(check)

    def test_codex_policy_matches(self):
        def check(skill):
            block = policy((skill / "agents" / "openai.yaml").read_text(encoding="utf-8"))
            found = re.search(r"^\s+allow_implicit_invocation:\s*(true|false)\s*$", block, re.M)
            self.assertTrue(found, "agents/openai.yaml needs allow_implicit_invocation under `policy:`")
            self.assertEqual(found.group(1) == "true", skill.name in MODEL_INVOKED)

        self.each(check)

    def test_entry_file_stays_short(self):
        def check(skill):
            _, body = split((skill / "SKILL.md").read_bytes())
            self.assertLessEqual(len(body), MAX_BODY_BYTES, "SKILL.md body is %d bytes" % len(body))

        self.each(check)

    def test_links_stay_inside_the_skill(self):
        def check(skill):
            for page in sorted(skill.rglob("*.md")):
                text = page.read_text(encoding="utf-8")
                for target in INLINE_LINK.findall(text) + REFERENCE_LINK.findall(text):
                    target = target.split("#")[0]
                    if not target or re.match(r"[a-z][a-z0-9+.-]*:", target):
                        continue  # an anchor on the same page, or a URL
                    where = (page.parent / target).resolve()
                    name = "%s links to %s" % (page.relative_to(SKILLS), target)
                    self.assertIn(skill.resolve(), [where] + list(where.parents), name + ", outside the skill")
                    self.assertTrue(where.exists(), name + ", which does not exist")

        self.each(check)

    def test_scripts_come_with_tests(self):
        def check(skill):
            scripts = [f for f in (skill / "scripts").rglob("*") if f.suffix in (".py", ".sh")]
            if scripts:
                self.assertTrue(list((skill / "tests").glob("test_*.py")), "has scripts but no tests/test_*.py")

        self.each(check)


if __name__ == "__main__":
    unittest.main()
