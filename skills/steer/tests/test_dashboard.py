"""Tests for scripts/dashboard.py. Run: python3 -m unittest discover -s skills/steer/tests"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import dashboard  # noqa: E402

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\x1d\x1b\x00\x00\x00\x00IEND\xaeB`\x82")

STATUS = """# Status

## Next
Build the next ticket.
> do ticket 002

## Waiting on you
- [002] Sign-in or not? Suggested: no sign-in.

## Unverified
- Dragging on a real phone.

## Try
- [001] Open the page and pick a time; the overlap shows up.
"""

ISSUES = """# Issues

## 1: The overlap is hard to see
- status: open
- from: you
- ticket: 002

> I cannot see where it overlaps

## 2: Picking twice loses the first pick
- status: fixed
- from: agent
- ticket: 001

Pick two times; both stay.
"""

TICKET = """---
status: {status}
phase: 1
{extra}---
# {title}

## Request
> I want a small tool to pick a time with friends

## Done when
- Two people see the overlap

## Evidence
{evidence}
"""


class Repo(object):
    def __init__(self, name="pick-a-time"):
        self.base = tempfile.mkdtemp(prefix="dash-")
        self.root = os.path.join(self.base, name)
        os.makedirs(self.root)
        self.clock = 1700000000
        self.git("init", "-q", "-b", "main")
        for key, value in (("user.email", "test@example.invalid"), ("user.name", "Test"), ("commit.gpgsign", "false")):
            self.git("config", key, value)

    def git(self, *args):
        env = dict(os.environ)
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = "%d +0000" % self.clock
        done = subprocess.run(["git", "-C", self.root] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, check=True)
        return done.stdout.decode("utf-8").strip()

    def write(self, relative, text, mode="w"):
        path = os.path.join(self.root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, mode) as handle:
            handle.write(text)

    def commit(self, message, *extra):
        self.clock += 60
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message, *extra)
        return self.git("rev-parse", "HEAD")

    def build(self):
        """A project with one merged ticket, one waiting ticket, one direct commit and one open branch."""
        self.write("README.md", "# Pick a time\n\nFor friends who can never agree on a time.\n\n## Run\n\nopen it\n")
        self.write("CHANGELOG.md", "# Changelog\n\n## [Unreleased]\n\n- Pick a time (001)\n")
        self.write("docs/STATUS.md", STATUS)
        self.write("docs/ISSUES.md", ISSUES)
        self.write("docs/ROADMAP.md", "# Roadmap\n\n## Phase 1: Two friends\n")
        self.write("docs/ARCHITECTURE.md", "# Architecture\n\n```mermaid\nflowchart LR\n  a[Page] --> b[(Store)]\n```\n\nTwo parts.\n")
        self.write("docs/decisions/0001-one-file.md", "---\nstatus: accepted\ndecided-by: agent\n---\n# One file\n\nSimple.\n")
        self.write("docs/tickets/001-pick.md", TICKET.format(status="doing", extra="", title="Pick", evidence=""))
        self.write("docs/tickets/002-sign-in.md", TICKET.format(status="todo", extra="", title="Sign in", evidence=""))
        first = self.commit("docs: plan", "-m", "Reconciled: start")
        self.git("checkout", "-q", "-b", "ticket-001")
        self.write("app.py", "print('hi')\n")
        self.write("docs/evidence/001/after.png", PNG, "wb")
        work = self.commit("feat: pick a time")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-commit", "ticket-001")
        self.write("docs/tickets/001-pick.md", TICKET.format(
            status="done", extra="reviewed: %s\n" % work[:10], title="Pick",
            evidence="- ran at %s\n  - [after](docs/evidence/001/after.png)\n" % work[:8]))
        merge = self.commit("merge: ticket 001 pick", "-m", "Ticket: 001")
        self.write("extra.py", "1\n")
        direct = self.commit("add something on my own")
        self.git("checkout", "-q", "-b", "1morr/ticket-002")
        self.write("login.py", "1\n")
        branch = self.commit("feat: sign in, half done")
        self.git("checkout", "-q", "main")
        return {"first": first, "work": work, "merge": merge, "direct": direct, "branch": branch}

    def push_elsewhere(self):
        """Give the project a remote (a bare repo beside it) and push the main line there."""
        bare = os.path.join(self.base, "elsewhere.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        self.git("remote", "add", "origin", bare)
        self.git("push", "-q", "origin", "main")

    def close(self):
        shutil.rmtree(self.base, ignore_errors=True)


class RenderTests(unittest.TestCase):
    def test_nested_lists_tables_code_and_escaping(self):
        out = dashboard.render("- one\n  - inner `x<y`\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```\n<script>\n```\n\n<b>raw</b>")
        self.assertIn("<ul><li>one<ul><li>inner <code>x&lt;y</code></li></ul></li><li>two</li></ul>", out)
        self.assertIn("<th>a</th>", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertIn("&lt;b&gt;raw&lt;/b&gt;", out)
        self.assertNotIn("<script>", out)

    def test_links_only_where_they_lead_somewhere_safe(self):
        link = lambda target: "/blob/k/" + target if target.startswith("docs/") else None
        out = dashboard.render("[shot](docs/evidence/001/a.png) [site](https://example.org/x) [bad](javascript:alert(1)) [gone](../x.md)", link)
        self.assertIn('<figure><a href="/blob/k/docs/evidence/001/a.png" target="_blank" rel="noopener"><img alt="shot" src="/blob/k/docs/evidence/001/a.png"', out)
        self.assertIn('href="https://example.org/x" rel="noopener noreferrer"', out)
        self.assertNotIn("javascript:", out.split("</a>")[-1].split("gone")[0].replace('class="path">javascript:alert(1', ""))
        self.assertNotIn('href="javascript', out)
        self.assertNotIn('href="../x.md"', out)


class StateTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.close)
        self.shas = self.repo.build()
        self.state = dashboard.project_state("pick-a-time", self.repo.root)

    def ticket(self, number):
        return [t for t in self.state["tickets"] if t["number"] == number][0]

    def test_reads_what_the_page_needs(self):
        state = self.state
        self.assertEqual(state["name"], "Pick a time")
        self.assertIn("never agree", state["intro"])
        self.assertEqual(state["say"], "do ticket 002")
        self.assertEqual([w["refs"] for w in state["waiting"]], [["002"]])
        self.assertEqual(len(state["unverified"]), 1)
        self.assertEqual(state["paused"], [])
        self.repo.write("docs/STATUS.md", STATUS + "\n## Paused\n- The import stopped at row 40.\n  Run `python3 load.py 40`.\n")
        paused = dashboard.project_state("pick-a-time", self.repo.root)["paused"]
        self.assertEqual(len(paused), 1)
        self.assertIn("<code>python3 load.py 40</code>", paused[0])
        self.repo.write("docs/STATUS.md", STATUS)
        self.assertEqual([(t["refs"], "pick a time" in t["html"]) for t in state["try"]], [(["001"], True)])
        self.repo.write("docs/STATUS.md", STATUS + "- [001][問題 2] Pick two times.\n")
        both = dashboard.project_state("pick-a-time", self.repo.root)["try"][1]
        self.assertEqual((both["refs"], both["issues"], both["html"]), (["001"], [2], "Pick two times."))
        self.repo.write("docs/STATUS.md", STATUS)
        self.assertIsNone(state["workflow"], "no workflow file yet")
        self.repo.write("docs/WORKFLOW.md", "# Workflow\n\n```mermaid\nflowchart LR\n  a[Ticket] --> b[Play it]\n```\n\nPlay every change.\n")
        flow = dashboard.project_state("pick-a-time", self.repo.root)["workflow"]
        self.assertEqual(flow["diagrams"], ["flowchart LR\n  a[Ticket] --> b[Play it]\n"])
        self.assertIn("Play every change.", flow["html"])
        self.assertNotIn("flowchart", flow["html"])
        self.assertEqual(state["phases"][0]["name"], "Two friends")
        self.assertIsNone(state["product"], "no product file yet")
        self.repo.write("PRODUCT.md", "# Product\n\n<!-- tool:schema 1 -->\n\n## Users\n\nFriends in one chat group.\n")
        product = dashboard.project_state("pick-a-time", self.repo.root)["product"]
        self.assertIn("Friends in one chat group.", product)
        self.assertNotIn("schema", product)
        self.assertIsNone(state["glossary"], "no glossary file yet")
        self.repo.write("GLOSSARY.md", "# Glossary\n\n**Slot**: one hour a friend can pick. In scheduling tools this is a time slot.\n")
        self.assertIn("time slot", dashboard.project_state("pick-a-time", self.repo.root)["glossary"])
        self.assertIsNone(state["research"], "no research file yet")
        self.assertEqual(state["terms"], [], "no glossary, no words to hint at")
        self.assertIn("html", state["phases"][0])
        self.repo.write("docs/RESEARCH.md", "# Research\n\n- [Other pickers](https://example.com/pickers) all ask friends to sign up.\n")
        self.assertIn("ask friends to sign up", dashboard.project_state("pick-a-time", self.repo.root)["research"])
        self.assertEqual(state["architecture"]["diagrams"], ["flowchart LR\n  a[Page] --> b[(Store)]\n"])
        self.assertEqual(state["decisions"][0]["by"], "agent")
        self.assertFalse(state["decisions"][0]["ratified"])
        self.assertEqual([f["code"] for f in state["findings"]], ["workflow-missing"])
        link = dashboard.linker("pick-a-time", self.repo.root, "docs/tickets")
        self.assertEqual(link("../decisions/0001-one-file.md"), "#/p/pick-a-time/decisions")

    def test_glossary_words_are_found_in_both_ways_of_writing_an_entry(self):
        text = ("# Glossary\n\nWords used here.\n\n"
                "## 全文檢索（Full-Text Search / BM25）\n按字詞出現的次數排名。\n不要用的別名：關鍵字引擎。\n\n"
                "**lattice**：一串字母的所有可能切法。不要叫：格子。\n\n"
                "**月記**\uff1a按月份一篇的筆記。\n")
        terms = dashboard.glossary_terms(text)
        self.assertEqual([t["names"] for t in terms], [[u"全文檢索", "Full-Text Search", "BM25"], ["lattice"], [u"月記"]])
        self.assertEqual(terms[0]["text"], u"按字詞出現的次數排名。")
        self.assertEqual(terms[1]["text"], u"一串字母的所有可能切法。")
        self.repo.write("GLOSSARY.md", text)
        self.assertEqual(len(dashboard.project_state("pick-a-time", self.repo.root)["terms"]), 3)

    def test_glossary_written_as_a_list_or_a_table_is_found_too(self):
        as_list = ("# Glossary\n\n- **粵拼**：用拉丁字母拼粵語。不要用：廣東話拼音。\n"
                   "- **beam search**（集束搜尋）：每一步只留下分數最高的幾條路。\n")
        self.assertEqual([t["names"] for t in dashboard.glossary_terms(as_list)], [[u"粵拼"], ["beam search", u"集束搜尋"]])
        self.assertEqual(dashboard.glossary_terms(as_list)[0]["text"], u"用拉丁字母拼粵語。")
        as_table = ("| 叫法 | 意思 | 不要用 |\n|---|:---|---|\n"
                    "| **速成** | 只打首尾兩碼的倉頡 | 簡易 |\n| n-gram | 看前幾個字猜下一個字 | |\n")
        terms = dashboard.glossary_terms(as_table)
        self.assertEqual([t["names"] for t in terms], [[u"速成"], ["n-gram"]])
        self.assertEqual(terms[1]["text"], u"看前幾個字猜下一個字")
        under_heading = "## 使費\n一筆花費。\n\n- **不要用**：帳單、交易\n"
        self.assertEqual([t["names"] for t in dashboard.glossary_terms(under_heading)], [[u"使費"]])

    def test_ticket_knows_its_commits_evidence_and_branch(self):
        done, waiting = self.ticket("001"), self.ticket("002")
        self.assertEqual(done["commits"], [self.shas["merge"], self.shas["work"]])
        self.assertIn('src="/blob/pick-a-time/docs/evidence/001/after.png"', done["evidence"])
        self.assertEqual(done["reviewed"], self.shas["work"][:10])
        self.assertTrue(waiting["waiting"])
        self.assertEqual(waiting["branch"], "1morr/ticket-002")
        self.assertEqual(waiting["commits"], [self.shas["branch"]])
        self.assertIsNotNone(waiting["last"])

    def test_ticket_says_what_it_is_for_what_it_needs_and_what_to_watch(self):
        plain = self.ticket("001")
        self.assertEqual((plain["lead"], plain["needs"], plain["risk"], plain["spike"]), ("", [], None, False))
        text = TICKET.format(status="todo", extra="needs: 001\nrisk: changes how saved times are stored; old ones must survive\n",
                             title="Sign in", evidence="")
        self.repo.write("docs/tickets/002-sign-in.md", text.replace("# Sign in\n", "# Sign in\n\nAfter this, friends keep their picks.\n"))
        second = [t for t in dashboard.project_state("pick-a-time", self.repo.root)["tickets"] if t["number"] == "002"][0]
        self.assertIn("friends keep their picks", second["lead"])
        self.assertEqual(second["needs"], ["001"])
        self.assertIn("old ones must survive", second["risk"])
        self.repo.write("docs/tickets/002-sign-in.md", text.replace("needs: 001\n", "needs: 001\nkind: spike\n"))
        spike = [t for t in dashboard.project_state("pick-a-time", self.repo.root)["tickets"] if t["number"] == "002"][0]
        self.assertTrue(spike["spike"])
        self.assertIn("small tool", second["request"], "the lead is not part of the request")

    def test_ticket_says_what_it_is_built_with(self):
        self.assertFalse(self.ticket("001")["approach"], "tickets written before the section have none")
        text = TICKET.format(status="todo", extra="needs: 001\n", title="Sign in", evidence="")
        self.repo.write("docs/tickets/002-sign-in.md", text + "\n## Approach\nA magic link by email, no passwords.\n\n## References\n- [Magic links](https://example.com/magic): what to guard against.\n\n## Notes\nKeep the old links working.\n")
        ticket = [t for t in dashboard.project_state("pick-a-time", self.repo.root)["tickets"] if t["number"] == "002"][0]
        self.assertIn("magic link", ticket["approach"])
        self.assertIn('href="https://example.com/magic"', ticket["references"])
        self.assertEqual([m["name"] for m in ticket["more"]], ["Notes"], "the approach has its own row, not a spare one")

    def test_a_ticket_in_progress_is_read_from_its_branch_not_the_main_line(self):
        self.repo.write("docs/tickets/003-share.md", TICKET.format(status="todo", extra="feature: Sharing\n", title="Share", evidence=""))
        self.repo.commit("docs: add ticket 003")
        ticket = lambda: [t for t in dashboard.project_state("pick-a-time", self.repo.root)["tickets"] if t["number"] == "003"][0]
        self.assertEqual((ticket()["status"], ticket()["feature"]), ("todo", "Sharing"))
        self.repo.git("checkout", "-q", "-b", "1morr/t003-share")
        self.repo.write("share.py", "1\n")
        self.repo.commit("feat: share")
        self.repo.git("checkout", "-q", "main")
        self.assertEqual(ticket()["status"], "doing", "a branch for the ticket means someone is on it")
        self.repo.git("checkout", "-q", "1morr/t003-share")
        self.repo.write("docs/tickets/003-share.md", TICKET.format(status="review", extra="feature: Sharing\n", title="Share", evidence=""))
        self.repo.commit("docs: mark ticket 003 as review")
        self.repo.git("checkout", "-q", "main")
        self.assertEqual(ticket()["status"], "review")
        self.assertIn("status: todo", open(os.path.join(self.repo.root, "docs/tickets/003-share.md")).read(), "the main line was never touched")

    def test_a_ticket_says_who_built_it_and_who_reviews_it(self):
        self.repo.write("docs/tickets/003-share.md", TICKET.format(status="todo", extra="", title="Share", evidence=""))
        self.repo.commit("docs: add ticket 003")
        ticket = lambda: [t for t in dashboard.project_state("pick-a-time", self.repo.root)["tickets"] if t["number"] == "003"][0]
        self.assertEqual((ticket()["worker"], ticket()["reviewer"]), (None, None), "nobody is named before the work is handed in")
        self.repo.git("checkout", "-q", "-b", "1morr/t003-share")
        self.repo.write("docs/tickets/003-share.md", TICKET.format(
            status="review", extra="worker: Claude Code, Sonnet 5.6\nreviewer: [Codex GPT-6 Luna, Claude Code Opus 5.6]\n", title="Share", evidence=""))
        self.repo.commit("docs: mark ticket 003 as review")
        self.repo.git("checkout", "-q", "main")
        self.assertEqual(ticket()["worker"], "Claude Code, Sonnet 5.6", "read from the branch while the main line still says todo")
        self.assertEqual(ticket()["reviewer"], "Codex GPT-6 Luna、Claude Code Opus 5.6", "several reviewers are joined into one line")
        self.repo.git("merge", "-q", "--no-ff", "--no-commit", "1morr/t003-share")
        self.repo.write("docs/tickets/003-share.md", TICKET.format(
            status="done", extra="worker: Claude Code, Sonnet 5.6\nreviewer: Codex GPT-6 Luna\n", title="Share", evidence=""))
        self.repo.commit("merge: ticket 003 share", "-m", "Ticket: 003")
        self.repo.git("branch", "-q", "-D", "1morr/t003-share")
        self.assertEqual((ticket()["status"], ticket()["worker"], ticket()["reviewer"]), ("done", "Claude Code, Sonnet 5.6", "Codex GPT-6 Luna"),
                         "after the merge the names stay with the ticket")

    def test_lists_the_other_checkouts_where_work_is_going_on(self):
        self.assertEqual(self.state["worktrees"], [], "the main checkout is not listed")
        side = os.path.join(self.repo.base, "side-002")
        self.repo.git("worktree", "add", "-q", side, "1morr/ticket-002")
        with open(os.path.join(side, "login.py"), "w") as handle:
            handle.write("2\n")
        index = os.path.join(self.repo.root, ".git", "worktrees", "side-002", "index")
        before = os.stat(index).st_mtime_ns
        rows = dashboard.project_state("pick-a-time", self.repo.root)["worktrees"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(os.path.realpath(rows[0]["path"]), os.path.realpath(side))
        self.assertEqual((rows[0]["branch"], rows[0]["ticket"], rows[0]["dirty"]), ("1morr/ticket-002", "002", 1))
        self.assertEqual(rows[0]["sha"], self.shas["branch"])
        self.assertGreater(rows[0]["time"], 0)
        self.assertEqual(os.stat(index).st_mtime_ns, before, "counting uncommitted files must not refresh that checkout's index")

    def test_a_checkout_left_behind_after_its_merge_is_told_from_a_new_one(self):
        for name, args in (("side-001", ["ticket-001"]), ("side-003", ["-b", "ticket-003"])):
            self.repo.git("worktree", "add", "-q", os.path.join(self.repo.base, name), *args)
        state = dashboard.project_state("pick-a-time", self.repo.root)
        self.assertEqual(dict((w["ticket"], w["merged"]) for w in state["worktrees"]), {"001": True, "003": False})

    def test_says_whether_the_project_exists_off_this_machine(self):
        every = int(self.repo.git("rev-list", "--count", "HEAD"))
        self.assertEqual(self.state["backup"], {"remote": False, "unpushed": every})
        before = dashboard.fingerprint(self.repo.root)
        self.repo.push_elsewhere()
        self.assertNotEqual(dashboard.fingerprint(self.repo.root), before, "the page must notice the new remote")
        self.assertEqual(dashboard.off_machine(self.repo.root), {"remote": True, "unpushed": 0})
        self.repo.write("later.py", "1\n")
        self.repo.commit("add something later")
        self.assertEqual(dashboard.project_state("pick-a-time", self.repo.root)["backup"], {"remote": True, "unpushed": 1})

    def test_known_problems_say_who_found_them_and_when_they_were_fixed(self):
        first, second = self.state["issues"]
        self.assertEqual((first["number"], first["status"], first["from"], first["ticket"], first["fix"]), (1, "open", "you", "002", None))
        self.assertIn("<blockquote>I cannot see where it overlaps</blockquote>", first["html"])
        self.assertEqual(second["fix"]["sha"], self.shas["merge"])
        self.assertEqual(second["fix"]["time"], [t for t in self.state["tickets"] if t["number"] == "001"][0]["merged"])
        os.remove(os.path.join(self.repo.root, "docs/ISSUES.md"))
        self.assertIsNone(dashboard.project_state("pick-a-time", self.repo.root)["issues"], "no list is not an empty list")

    def test_graph_marks_ticket_and_direct_commits(self):
        by_sha = dict((c["sha"], c) for c in self.state["commits"])
        self.assertEqual(by_sha[self.shas["merge"]]["ticket"], "001")
        self.assertEqual(len(by_sha[self.shas["merge"]]["parents"]), 2)
        self.assertTrue(by_sha[self.shas["direct"]]["direct"])
        self.assertFalse(by_sha[self.shas["work"]]["direct"])
        self.assertEqual(self.state["direct"], [self.shas["direct"]])
        self.assertIn(self.shas["branch"], by_sha, "commits on unmerged branches are drawn too")

    def test_unreadable_files_are_kept_verbatim(self):
        self.repo.write("docs/tickets/Notes on login.md", "- [ ] not a ticket\n")
        self.repo.write("docs/tickets/002-sign-in.md", "---\nstatus: nearly\n---\n# Sign in\n")
        state = dashboard.project_state("pick-a-time", self.repo.root)
        self.assertEqual([u["path"] for u in state["unread"]], ["docs/tickets/Notes on login.md"])
        self.assertIn("not a ticket", state["unread"][0]["text"])
        broken = [t for t in state["tickets"] if t["number"] == "002"][0]
        self.assertIn("status: nearly", broken["raw"])
        self.assertIn("ticket-status", [f["code"] for f in broken["findings"]])
        self.assertEqual(len(state["tickets"]), 2, "a checklist in a stray file is not a ticket")

    def test_commit_detail_compares_a_merge_with_the_main_line(self):
        detail = dashboard.commit_detail(self.repo.root, self.shas["merge"][:10])
        paths = [f["path"] for f in detail["files"]]
        self.assertIn("app.py", paths)
        self.assertIn("docs/tickets/001-pick.md", paths)
        app = [f for f in detail["files"] if f["path"] == "app.py"][0]
        self.assertEqual((app["add"], app["del"]), (1, 0))
        self.assertIn("+print('hi')", app["patch"])
        image = [f for f in detail["files"] if f["path"].endswith(".png")][0]
        self.assertTrue(image["binary"])
        self.assertIsNone(dashboard.commit_detail(self.repo.root, "not-a-sha; rm -rf"))
        self.assertIsNone(dashboard.commit_detail(self.repo.root, "0000000"))


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.close)
        self.repo.build()
        self.other = Repo()
        self.addCleanup(self.other.close)
        self.other.write("README.md", "# No docs here\n")
        self.other.commit("init")
        os.environ["STEER_DASHBOARD_ORCA"] = "off"
        dashboard.State.extra = [self.repo.root, self.other.root]
        dashboard.State.start_repo = None
        dashboard.State.cache = {}
        dashboard.State.last = None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever)
        thread.daemon = True
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path, headers=None):
        request = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:
                return reply.status, reply.read(), reply.headers
        except urllib.error.HTTPError as error:
            return error.code, error.read(), error.headers

    def test_serves_the_page_and_the_data(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        status, body, _ = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"/assets/dashboard.js", body)
        for name in ("dashboard.css", "dashboard.js"):
            self.assertEqual(self.get("/assets/" + name)[0], 200)
        self.assertEqual(self.get("/assets/../scripts/dashboard.py")[0], 404)
        status, body, headers = self.get("/api/state")
        data = json.loads(body.decode("utf-8"))
        self.assertEqual([p["key"] for p in data["projects"]], ["pick-a-time"], "only repos with docs/STATUS.md are listed")
        self.assertEqual(self.get("/api/state", {"If-None-Match": headers["ETag"]})[0], 304)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])

    def test_ping_says_what_is_shown_and_which_copy_serves_it(self):
        info = json.loads(self.get("/api/ping")[1].decode("utf-8"))
        self.assertEqual(info["app"], dashboard.APP)
        self.assertEqual(info["repos"], [self.repo.root, self.other.root])
        self.assertEqual(info["source"], dashboard.SOURCE_HASH)
        self.assertEqual(info["home"], dashboard.HERE)
        self.assertFalse(dashboard.stale(info))
        self.assertTrue(dashboard.stale(dict(info, home=None, source="an-older-server")), "a server from before it said where it runs")

    def test_refuses_requests_that_are_not_local(self):
        self.assertEqual(self.get("/api/state", {"Host": "evil.example"})[0], 403)
        self.assertEqual(self.get("/api/state", {"Host": "evil.example:%d" % self.port})[0], 403)
        self.assertEqual(self.get("/api/state", {"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.get("/api/state", {"Host": "localhost:%d" % self.port})[0], 200)

    def test_blob_serves_evidence_and_nothing_else(self):
        status, body, headers = self.get("/blob/pick-a-time/docs/evidence/001/after.png")
        self.assertEqual((status, headers["Content-Type"], body), (200, "image/png", dashboard_png()))
        for path in ("/blob/pick-a-time/docs/STATUS.md", "/blob/pick-a-time/app.py", "/blob/pick-a-time/docs/evidence/../../app.py",
                     "/blob/pick-a-time/docs/%2e%2e/app.py", "/blob/unknown/docs/evidence/001/after.png"):
            self.assertEqual(self.get(path)[0], 404, path)

    def test_evidence_on_an_unmerged_branch_is_found(self):
        repo = self.repo
        repo.git("checkout", "-q", "1morr/ticket-002")
        repo.write("docs/evidence/002/login.png", PNG, "wb")
        repo.commit("test: evidence for sign in")
        repo.git("checkout", "-q", "main")
        self.assertFalse(os.path.exists(os.path.join(repo.root, "docs/evidence/002/login.png")))
        self.assertEqual(self.get("/blob/pick-a-time/docs/evidence/002/login.png")[0], 200)

    def test_reading_leaves_the_worktree_untouched(self):
        index = os.path.join(self.repo.root, ".git", "index")
        self.repo.write("app.py", "print('edited, not committed')\n")
        status = self.repo.git("status", "--porcelain")  # git's own status may rewrite the index, so take it first
        before = (os.stat(index).st_mtime_ns, sorted(os.listdir(os.path.join(self.repo.root, ".git"))))
        self.get("/api/state")
        self.get("/api/commit/pick-a-time/" + self.repo.git("rev-parse", "HEAD"))
        self.get("/blob/pick-a-time/docs/evidence/001/after.png")
        after = (os.stat(index).st_mtime_ns, sorted(os.listdir(os.path.join(self.repo.root, ".git"))))
        self.assertEqual(after, before)
        self.assertEqual(self.repo.git("status", "--porcelain"), status)

    def test_state_is_cached_until_something_changes(self):
        first = json.loads(self.get("/api/state")[1].decode("utf-8"))["projects"][0]["mark"]
        self.assertEqual(json.loads(self.get("/api/state")[1].decode("utf-8"))["projects"][0]["mark"], first)
        self.repo.write("docs/STATUS.md", STATUS.replace("do ticket 002", "do ticket 003"))
        data = json.loads(self.get("/api/state")[1].decode("utf-8"))["projects"][0]
        self.assertNotEqual(data["mark"], first)
        self.assertEqual(data["say"], "do ticket 003")

    def test_opening_the_page_shows_the_last_result_without_waiting_for_git(self):
        self.get("/api/state")
        self.repo.write("docs/STATUS.md", STATUS.replace("do ticket 002", "do ticket 003"))
        gate, real = threading.Event(), dashboard.project_state
        dashboard.project_state = lambda key, root: gate.wait(10) and real(key, root)
        self.addCleanup(setattr, dashboard, "project_state", real)
        self.addCleanup(gate.set)
        slow = threading.Thread(target=self.get, args=("/api/state",))
        slow.start()
        last = json.loads(self.get("/api/state?last=1")[1].decode("utf-8"))
        self.assertTrue(slow.is_alive())
        self.assertEqual(last["projects"][0]["say"], "do ticket 002")
        self.assertLess(abs(last["now"] - time.time()), 5)
        gate.set()
        slow.join()
        self.assertEqual(json.loads(self.get("/api/state")[1].decode("utf-8"))["projects"][0]["say"], "do ticket 003")

    def test_the_first_page_ever_waits_for_a_real_result(self):
        data = json.loads(self.get("/api/state?last=1")[1].decode("utf-8"))
        self.assertEqual([p["key"] for p in data["projects"]], ["pick-a-time"])

    def test_requests_that_arrive_together_share_one_reading(self):
        calls, real = [], dashboard.all_state

        def counted():
            calls.append(1)
            time.sleep(0.5)
            return real()
        dashboard.all_state = counted
        self.addCleanup(setattr, dashboard, "all_state", real)
        threads = [threading.Thread(target=self.get, args=("/api/state",)) for _ in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertLessEqual(len(calls), 2, "one that was under way, and one for everybody who arrived during it")

    def test_uncommitted_work_in_another_checkout_shows_up_without_any_commit(self):
        side = os.path.join(self.repo.base, "side-002")
        self.repo.git("worktree", "add", "-q", side, "1morr/ticket-002")
        first = json.loads(self.get("/api/state")[1].decode("utf-8"))["projects"][0]["worktrees"]
        self.assertEqual([w["dirty"] for w in first], [0])
        with open(os.path.join(side, "login.py"), "w") as handle:
            handle.write("2\n")
        again = json.loads(self.get("/api/state")[1].decode("utf-8"))["projects"][0]["worktrees"]
        self.assertEqual([w["dirty"] for w in again], [1])

    def test_machine_tells_what_is_left_and_who_is_in_line(self):
        line = tempfile.mkdtemp(prefix="dashboard-heavy-")
        self.addCleanup(shutil.rmtree, line, True)
        os.environ["STEER_HEAVY_DIR"] = line
        self.addCleanup(os.environ.pop, "STEER_HEAVY_DIR", None)
        dashboard.State.machine = (0.0, None)
        status, body, _ = self.get("/api/machine")
        seen = json.loads(body.decode("utf-8"))
        self.assertEqual((status, sorted(seen)), (200, ["machine", "running", "slots", "waiting"]))
        self.assertEqual((seen["running"], seen["waiting"], seen["slots"]), ([], [], 1))
        self.assertGreater(seen["machine"]["disk_free_gb"], 0)

    def test_the_local_network_may_read_but_not_add_projects(self):
        elsewhere = {"Host": "192.168.1.20:%d" % self.port}
        self.assertEqual(self.get("/api/ping", elsewhere)[0], 403, "closed to other devices unless it was opened")
        dashboard.State.lan = True
        self.addCleanup(setattr, dashboard.State, "lan", False)
        self.assertEqual(self.get("/api/ping", elsewhere)[0], 200)
        self.assertEqual(self.get("/api/state", elsewhere)[0], 200)
        self.assertEqual(self.get("/api/ping", dict(elsewhere, Origin="http://example.com"))[0], 403, "a page from another site is asking")
        request = urllib.request.Request("http://127.0.0.1:%d/api/watch?repo=%s" % (self.port, urllib.parse.quote(self.other.root)),
                                         headers=elsewhere, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(refused.exception.code, 403, "only this machine may add a project")
        refused.exception.close()

    def test_same_folder_name_gets_distinct_keys(self):
        twin = Repo()
        self.addCleanup(twin.close)
        twin.build()
        dashboard.State.extra.append(twin.root)
        keys = [key for key, _root in dashboard.discover()]
        self.assertEqual(len(keys), 2)
        self.assertEqual(len(set(keys)), 2)
        self.assertEqual(keys[0], "pick-a-time")


class EnsureTests(unittest.TestCase):
    """Two installed copies of the skill share one dashboard: whoever started it keeps it."""

    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.close)
        self.repo.build()
        self.base = tempfile.mkdtemp(prefix="dashboard-copies-")
        self.addCleanup(shutil.rmtree, self.base, True)
        skill = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        self.copies = {}
        for name in ("first", "second"):
            self.copies[name] = os.path.join(self.base, name)
            for part in ("scripts", "assets"):
                shutil.copytree(os.path.join(skill, part), os.path.join(self.copies[name], part),
                                ignore=shutil.ignore_patterns("__pycache__"))
        self.edit("second", "/* another version */")
        probe = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
        self.port = probe.server_address[1]
        probe.server_close()
        self.addCleanup(self.stop)

    def edit(self, name, text):
        with open(os.path.join(self.copies[name], "assets", "dashboard.js"), "a") as handle:
            handle.write("\n" + text + "\n")

    def ensure(self, name, *repos):
        env = dict(os.environ, STEER_DASHBOARD_ORCA="off", XDG_STATE_HOME=os.path.join(self.base, "state"))
        done = subprocess.run([sys.executable, os.path.join(self.copies[name], "scripts", "dashboard.py"), "ensure",
                               "--port", str(self.port)] + list(repos), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, cwd=self.base, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.said = done.stdout.decode("utf-8")
        return dashboard.ping(self.port)

    def stop(self):
        info = dashboard.ping(self.port)
        if info:
            try:
                os.kill(int(info["pid"]), 15)
            except OSError:
                pass

    def served_from(self, info):
        return os.path.realpath(info["home"])

    def test_another_copy_adds_its_repo_and_leaves_the_running_one_alone(self):
        first = self.ensure("first")
        other = Repo("second-project")
        self.addCleanup(other.close)
        other.build()
        after = self.ensure("second", other.root)
        self.assertEqual(after["pid"], first["pid"], "a different copy must not take the dashboard over")
        self.assertIn(os.path.realpath(other.root), [os.path.realpath(r) for r in after["repos"]])

    def test_the_running_copy_is_restarted_when_its_own_files_change(self):
        first = self.ensure("first", self.repo.root)
        self.edit("first", "/* updated in place */")
        after = self.ensure("second")
        self.assertNotEqual(after["pid"], first["pid"])
        self.assertEqual(self.served_from(after), os.path.realpath(os.path.join(self.copies["first"], "scripts")))
        self.assertIn(os.path.realpath(self.repo.root), [os.path.realpath(r) for r in after["repos"]], "keeps what it showed")

    def test_opening_it_to_the_local_network_restarts_it_and_gives_that_address(self):
        first = self.ensure("first", self.repo.root)
        self.assertFalse(first.get("lan"))
        self.assertNotIn("lan:", self.said)
        env = dict(os.environ, XDG_STATE_HOME=os.path.join(self.base, "state"))
        script = os.path.join(self.copies["first"], "scripts", "dashboard.py")
        subprocess.run([sys.executable, script, "lan", "on"], env=env, check=True, stdout=subprocess.PIPE, timeout=30)
        opened = self.ensure("first")
        self.assertTrue(opened["lan"])
        self.assertNotEqual(opened["pid"], first["pid"], "it has to start again to listen on the network")
        self.assertRegex(self.said, r"\nlan: http://\S+:%d/\n" % self.port)
        self.assertTrue(self.said.startswith("http://127.0.0.1:%d/\n" % self.port), "the first line stays the address on this machine")
        self.assertIn(os.path.realpath(self.repo.root), [os.path.realpath(r) for r in opened["repos"]], "keeps what it showed")
        subprocess.run([sys.executable, script, "lan", "off"], env=env, check=True, stdout=subprocess.PIPE, timeout=30)
        closed = self.ensure("first")
        self.assertFalse(closed["lan"])
        self.assertNotIn("lan:", self.said)

    def test_ensure_names_the_checkouts_a_merge_left_behind(self):
        side = os.path.join(self.repo.base, "side-001")
        self.repo.git("worktree", "add", "-q", side, "ticket-001")
        self.repo.git("worktree", "add", "-q", os.path.join(self.repo.base, "side-002"), "1morr/ticket-002")
        for _ in ("started", "already running"):
            self.ensure("first", self.repo.root)
            lines = [line for line in self.said.splitlines() if line.startswith("left over: ")]
            self.assertEqual(len(lines), 1, self.said)
            self.assertIn("side-001", lines[0])
            self.assertIn("--into", lines[0])
        job = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], cwd=side)
        self.addCleanup(lambda: (job.kill(), job.wait()))
        self.ensure("first", self.repo.root)
        line = [line for line in self.said.splitlines() if line.startswith("left over: ")][0]
        self.assertIn("still running", line)
        self.assertNotIn("--into", line, "no command to clear what is in use")

    def test_ensure_says_where_unfinished_work_stands(self):
        self.ensure("first", self.repo.root)
        self.assertIn("in progress: branch 1morr/ticket-002 (002 Sign in, todo; last commit ", self.said)
        side = os.path.join(self.repo.base, "side-002")
        self.repo.git("worktree", "add", "-q", side, "1morr/ticket-002")
        self.repo.git("worktree", "add", "-q", os.path.join(self.repo.base, "just-opened"), "-b", "idea")
        with open(os.path.join(side, "docs/tickets/002-sign-in.md"), "a") as handle:
            handle.write("\n## Review\n- Round 1 sent back: saving loses data\n")
        self.ensure("first", self.repo.root)
        lines = [line for line in self.said.splitlines() if line.startswith("in progress: ")]
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn("side-002 (002 Sign in", lines[0])
        self.assertIn("1 uncommitted file; last review: Round 1 sent back: saving loses data)", lines[0])

    def test_ensure_says_when_the_only_copy_is_on_this_machine(self):
        self.ensure("first", self.repo.root)
        lines = [line for line in self.said.splitlines() if line.startswith("not pushed: ")]
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn("pick-a-time (no remote: this machine holds the only copy)", lines[0])
        self.repo.push_elsewhere()
        self.ensure("first", self.repo.root)
        self.assertNotIn("not pushed: ", self.said)
        self.repo.write("later.py", "1\n")
        self.repo.commit("add something later")
        self.ensure("first", self.repo.root)
        self.assertIn("pick-a-time (1 commit is on no remote)", self.said)

    def test_projects_opened_at_the_same_moment_all_show_up(self):
        repos = []
        for name in ("one", "two", "three"):
            repo = Repo(name)
            self.addCleanup(repo.close)
            repo.build()
            repos.append(repo.root)
        env = dict(os.environ, STEER_DASHBOARD_ORCA="off", XDG_STATE_HOME=os.path.join(self.base, "state"))
        script = os.path.join(self.copies["first"], "scripts", "dashboard.py")
        runs = [subprocess.Popen([sys.executable, script, "ensure", "--port", str(self.port), root], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, env=env, cwd=self.base) for root in repos]
        for run in runs:
            run.communicate(timeout=60)
        wanted = set(os.path.realpath(root) for root in repos)
        self.assertLessEqual(wanted, set(os.path.realpath(r) for r in dashboard.ping(self.port)["repos"]))
        self.assertLessEqual(wanted, set(os.path.realpath(r) for r in dashboard.load_saved(
            os.path.join(self.base, "state", "steer-dashboard", "repos-%d.json" % self.port))))

    def test_projects_added_by_hand_are_still_there_after_the_server_dies(self):
        first = self.ensure("first")
        self.ensure("first", self.repo.root)
        os.kill(int(first["pid"]), 9)
        for _ in range(50):
            if not dashboard.port_busy(self.port):
                break
            time.sleep(0.1)
        after = self.ensure("first", self.base)
        self.assertNotEqual(after["pid"], first["pid"])
        self.assertIn(os.path.realpath(self.repo.root), [os.path.realpath(r) for r in after["repos"]])

    def test_page_survives_its_copy_being_deleted_and_the_next_ensure_takes_over(self):
        first = self.ensure("first", self.repo.root)
        shutil.rmtree(self.copies["first"])
        with urllib.request.urlopen("http://127.0.0.1:%d/assets/dashboard.js" % self.port, timeout=10) as reply:
            self.assertEqual(reply.status, 200, "the page keeps loading from what the server read at start")
        after = self.ensure("second")
        self.assertNotEqual(after["pid"], first["pid"])
        self.assertEqual(self.served_from(after), os.path.realpath(os.path.join(self.copies["second"], "scripts")))
        self.assertIn(os.path.realpath(self.repo.root), [os.path.realpath(r) for r in after["repos"]])


def dashboard_png():
    return PNG


if __name__ == "__main__":
    unittest.main()
