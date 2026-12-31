"""Tests for scripts/docs_check.py. Run: python3 -m unittest discover -s skills/steer/tests"""

import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import docs_check  # noqa: E402

STATUS = """# Status

## Next
Build the next ticket.
> do the phase 1 tickets

## Waiting on you
- [002] Sign-in or not? Suggested: no sign-in.

## Unverified
- Dragging on a real phone.
"""

ROADMAP = """# Roadmap

## Phase 1: Two friends can pick a time
The narrowest path.

## Phase 2: Sharing
"""

ISSUE = """## {number}: The bar flickers
- status: {status}
- from: {who}
{extra}
> it flickers when I drag the window
"""

TICKET = """---
status: {status}
phase: 1
{extra}---
# Pick a time

## Request
> I want a small tool to pick a time with friends

## Done when
- {done}

## Evidence
{evidence}
"""


def ticket(status="todo", extra="", done="Two people see the overlap", evidence=""):
    return TICKET.format(status=status, extra=extra, done=done, evidence=evidence)


def issue(number=1, status="open", who="you", ticket=None):
    return ISSUE.format(number=number, status=status, who=who, extra="- ticket: %s\n" % ticket if ticket else "")


class Repo(object):
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="docs-check-")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Test")
        self.git("config", "commit.gpgsign", "false")
        self.clock = 1700000000

    def git(self, *args):
        env = dict(os.environ)
        stamp = "%d +0000" % getattr(self, "clock", 1700000000)
        env["GIT_AUTHOR_DATE"] = stamp
        env["GIT_COMMITTER_DATE"] = stamp
        done = subprocess.run(["git", "-C", self.root] + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=env, check=True)
        return done.stdout.decode("utf-8").strip()

    def write(self, relative, text):
        path = os.path.join(self.root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)

    def commit(self, message, *extra):
        self.clock += 60
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message, *extra)
        return self.git("rev-parse", "HEAD")

    def base(self):
        self.write("docs/STATUS.md", STATUS)
        self.write("docs/ROADMAP.md", ROADMAP)
        self.write("docs/ISSUES.md", "# Issues\n")
        self.write("docs/WORKFLOW.md", "# Workflow\n")
        self.write("docs/tickets/002-sign-in.md", ticket())

    def codes(self, level=None):
        project = docs_check.Project(self.root)
        return sorted(f.code for f in project.findings if level is None or f.level == level)

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.close)
        self.repo.base()


class FormatTests(Base):
    def test_clean_project_has_no_findings(self):
        self.repo.write("docs/tickets/001-pick-a-time.md", ticket())
        self.repo.write("docs/decisions/0001-use-sqlite.md",
                        "---\nstatus: accepted\ndecided-by: agent\nticket: 001\n---\n# Use SQLite\n\nWhy.\n")
        self.repo.commit("docs: plan")
        self.assertEqual(self.repo.codes(), [])

    def test_needs_names_tickets_that_must_come_first(self):
        self.repo.write("docs/tickets/001-pick-a-time.md", ticket())
        self.repo.write("docs/tickets/003-share.md", ticket(extra="needs: [001, 2]\n"))
        project = docs_check.Project(self.repo.root)
        third = [doc for doc in project.tickets if doc.number == "003"][0]
        self.assertEqual(docs_check.needs_of(third), ["001", "002"])
        self.assertEqual(self.repo.codes(), [])
        self.repo.write("docs/tickets/003-share.md", ticket(extra="needs: 003, 009\n"))
        project = docs_check.Project(self.repo.root)
        self.assertEqual(sorted(f.message for f in project.findings),
                         ["needs 009, which is not a ticket", "needs names the ticket itself"])
        self.assertEqual(self.repo.codes("error"), [], "a wrong number is missing data, not an unreadable file")

    def test_a_finished_spike_needs_a_decision_that_names_it(self):
        self.repo.write("docs/tickets/001-pick-a-time.md", ticket(extra="kind: spike\n"))
        self.assertEqual(self.repo.codes(), [], "an open spike owes nothing yet")
        self.repo.write("docs/tickets/001-pick-a-time.md", ticket(status="done", extra="kind: spike\nreviewed: no\n"))
        self.assertIn("answer-missing", self.repo.codes("warn"))
        self.repo.write("docs/decisions/0001-use-rules.md",
                        "---\nstatus: accepted\ndecided-by: together\nticket: 1\n---\n# Use rules\n\nWhy.\n")
        self.assertNotIn("answer-missing", self.repo.codes())
        self.repo.write("docs/tickets/003-share.md", ticket(status="done", extra="reviewed: no\n"))
        self.assertNotIn("answer-missing", self.repo.codes(), "an ordinary ticket owes no decision")

    def test_a_ticket_sent_back_twice_asks_for_a_look_back(self):
        review = "\n## Review\n- 第一輪打回：少一行。\n- 第二輪打回：日期算錯。\n- 第三輪：前兩輪打回的都修好，核准。\n"
        done = ticket(status="done", extra="reviewed: no\n", evidence="x") + review
        self.repo.write("docs/tickets/003-b.md", done)
        self.assertIn("retro-due", self.repo.codes())
        self.repo.write("docs/tickets/003-b.md", done.replace("- 第二輪打回：日期算錯。\n", ""))
        self.assertNotIn("retro-due", self.repo.codes(), "once is ordinary")
        self.repo.write("docs/tickets/003-b.md", done.replace("reviewed: no", "reviewed: no\nretro: no"))
        self.assertNotIn("retro-due", self.repo.codes(), "the owner declined")
        self.repo.write("docs/tickets/003-b.md", done)
        self.repo.write("docs/retros/2030-01-02-dates.md", "# Dates\n\n票 003 的兩次打回都是日期。\n")
        self.assertNotIn("retro-due", self.repo.codes())

    def test_unknown_kind_warns_with_its_line(self):
        self.repo.write("docs/tickets/001-pick-a-time.md", ticket(extra="kind: research\n"))
        project = docs_check.Project(self.repo.root)
        self.assertEqual([(f.level, f.code, f.line) for f in project.findings], [("warn", "ticket-kind", 4)])

    def test_unknown_status_is_an_error_with_its_line(self):
        self.repo.write("docs/tickets/001-pick-a-time.md", ticket(status="wip"))
        project = docs_check.Project(self.repo.root)
        errors = project.errors()
        self.assertEqual([e.code for e in errors], ["ticket-status"])
        self.assertEqual(errors[0].line, 2)

    def test_broken_front_matter_missing_sections_and_bad_name(self):
        self.repo.write("docs/tickets/001-a.md", "---\nstatus todo\n---\n# T\n\n## Request\nx\n\n## Done when\ny\n")
        self.repo.write("docs/tickets/003-b.md", "---\nstatus: todo\nphase: 1\n---\n# T\n\n## Request\nx\n")
        self.repo.write("docs/tickets/Four.md", ticket())
        self.repo.write("docs/tickets/005-no-front.md", "# T\n\n## Request\nx\n\n## Done when\ny\n")
        codes = self.repo.codes("error")
        self.assertIn("front-matter", codes)
        self.assertIn("ticket-section", codes)
        self.assertIn("ticket-name", codes)
        self.assertEqual(codes.count("front-matter"), 2)

    def test_headings_inside_code_fences_are_not_sections(self):
        body = ticket().replace("- Two people see the overlap", "```\n## Evidence\nnot a heading\n```")
        doc = docs_check.Doc("x", body)
        self.assertEqual([name for name, _ in doc.sections], ["Request", "Done when", "Evidence"])
        self.assertIn("not a heading", doc.section("Done when"))

    def test_duplicate_ticket_number(self):
        self.repo.write("docs/tickets/002-other.md", ticket())
        self.assertIn("ticket-duplicate", self.repo.codes("error"))

    def test_status_file_needs_its_three_headings(self):
        self.repo.write("docs/STATUS.md", "# Status\n\n## Next\nx\n> say this\n")
        self.assertEqual(self.repo.codes("error"), ["status-section", "status-section"])
        os.remove(os.path.join(self.repo.root, "docs/STATUS.md"))
        self.assertEqual(self.repo.codes("error"), ["status-missing"])

    def test_next_without_a_sentence_to_say_and_unknown_refs_warn(self):
        self.repo.write("docs/STATUS.md", STATUS.replace("> do the phase 1 tickets\n", "").replace("[002]", "[009]"))
        self.assertEqual(self.repo.codes("warn"), ["next-say", "ref"])

    def test_next_that_grew_into_a_log_warns(self):
        self.repo.write("docs/STATUS.md", STATUS.replace("Build the next ticket.", "001 is merged. " * 20))
        self.assertEqual(self.repo.codes(), ["next-long"])

    def test_project_without_an_issue_list_is_told(self):
        os.remove(os.path.join(self.repo.root, "docs/ISSUES.md"))
        self.assertEqual(self.repo.codes("warn"), ["issues-missing"])

    def test_issues_are_read_with_their_fields_and_words(self):
        self.repo.write("docs/ISSUES.md", "# Issues\n\n" + issue(ticket="002") + "\n" + issue(2, who="agent"))
        project = docs_check.Project(self.repo.root)
        self.assertEqual(project.findings, [])
        first = project.issues[0]
        self.assertEqual((first["number"], first["title"], first["status"], first["from"], first["ticket"], first["fix"]),
                         (1, "The bar flickers", "open", "you", "002", None))
        self.assertEqual(first["text"], "> it flickers when I drag the window")

    def test_closed_issues_moved_to_their_own_file_are_still_known(self):
        self.repo.write("docs/ISSUES.md", "# Issues\n\n" + issue(3, who="agent"))
        self.repo.write("docs/ISSUES-closed.md", "# Closed issues\n\n" + issue(1, "closed", "agent") + "\n" + issue(2, "closed", "agent"))
        project = docs_check.Project(self.repo.root)
        self.assertEqual([(i["number"], i["status"]) for i in project.issues], [(3, "open"), (1, "closed"), (2, "closed")])
        self.assertEqual(self.repo.codes(), [])
        self.repo.write("docs/ISSUES-closed.md", "# Closed issues\n\n" + issue(3, "closed", "agent") + "\n" + issue(4, who="agent"))
        self.assertEqual(sorted(self.repo.codes()), ["issue-archive", "issue-duplicate"], "the same number in both files, and one that is not closed")

    def test_one_try_item_can_name_several_tickets_and_issues(self):
        status = STATUS + "\n## Try\n- [002][問題 98][issue 7] Open it on the phone.\n- [問題 5] Press twice.\n- Just look.\n"
        rows = docs_check.waiting_items(docs_check.Doc("docs/STATUS.md", status), "Try")
        self.assertEqual([(r["ref"], r["refs"], r["issues"], r["text"]) for r in rows],
                         [("002", ["002"], [98, 7], "Open it on the phone."), (None, [], [5], "Press twice."), (None, [], [], "Just look.")])

    def test_fixed_issues_nobody_can_try_are_told_in_one_line(self):
        self.repo.write("docs/tickets/001-pick-a-time.md", ticket())
        old = issue(4, "fixed", "agent") + "\n試法：按兩次。\n"
        self.repo.write("docs/ISSUES.md", "# Issues\n\n" + "\n".join(
            [issue(1, "fixed", "agent"), issue(2, "fixed", "agent"), issue(3, "fixed", "agent", "001"), old, issue(5, "closed", "agent"), issue(6, who="agent")]))
        self.repo.write("docs/STATUS.md", STATUS + "\n## Try\n- [001][問題 2] Pick a time.\n")
        told = [f.message for f in docs_check.Project(self.repo.root).findings if f.code == "issue-untried"]
        self.assertEqual(len(told), 1)
        self.assertTrue(told[0].endswith(": 1"), "2 and 3 are covered by the item, 4 keeps its old wording: " + told[0])

    def test_try_item_naming_an_unknown_or_closed_issue_warns(self):
        self.repo.write("docs/ISSUES.md", "# Issues\n\n" + issue(5, "closed", "agent"))
        self.repo.write("docs/STATUS.md", STATUS + "\n## Try\n- [問題 5][問題 9] Press twice.\n")
        self.assertEqual(self.repo.codes(), ["ref", "try-closed"])

    def test_unreadable_issues_are_errors_with_their_line(self):
        self.repo.write("docs/ISSUES.md", "# Issues\n\n## No number\n\n" + issue(1, status="done") + "\n" + issue(1, who="qa"))
        project = docs_check.Project(self.repo.root)
        self.assertEqual(sorted((f.code, f.line) for f in project.errors()),
                         [("issue-duplicate", 11), ("issue-from", 11), ("issue-heading", 3), ("issue-status", 5)])

    def test_issue_from_the_owner_keeps_their_words_and_a_real_ticket(self):
        self.repo.write("docs/ISSUES.md", issue(ticket="009").replace("> it", "it"))
        self.assertEqual(self.repo.codes(), ["issue-quote", "ref"])

    def test_decision_fields(self):
        self.repo.write("docs/decisions/0001-a.md", "---\nstatus: maybe\ndecided-by: me\nratified: sure\n---\n# A\n")
        self.repo.write("docs/decisions/0002-b.md", "---\nstatus: superseded\ndecided-by: you\n---\n# B\n")
        self.repo.write("docs/decisions/note.md", "# stray\n")
        self.assertEqual(self.repo.codes("error"),
                         ["decision-name", "decision-ratified", "decision-status", "decision-who"])
        self.assertEqual(self.repo.codes("warn"), ["ref"])

    def test_phase_must_exist_in_roadmap(self):
        self.repo.write("docs/tickets/001-a.md", ticket().replace("phase: 1", "phase: 7"))
        self.assertEqual(self.repo.codes(), ["ticket-phase"])

    def test_pending_ratification_lists_only_unratified_agent_decisions(self):
        self.repo.write("docs/decisions/0001-a.md", "---\nstatus: accepted\ndecided-by: agent\n---\n# A\n")
        self.repo.write("docs/decisions/0002-b.md", "---\nstatus: accepted\ndecided-by: agent\nratified: yes\n---\n# B\n")
        self.repo.write("docs/decisions/0003-c.md", "---\nstatus: accepted\ndecided-by: you\n---\n# C\n")
        project = docs_check.Project(self.repo.root)
        self.assertEqual([d.number for d in project.pending_ratification()], ["0001"])

    def test_waiting_items_and_say_line(self):
        doc = docs_check.Doc("docs/STATUS.md", STATUS)
        self.assertEqual(docs_check.say_line(doc.section("Next")), "do the phase 1 tickets")
        items = docs_check.waiting_items(doc)
        self.assertEqual(items[0]["ref"], "002")
        self.assertTrue(items[0]["text"].startswith("Sign-in or not?"))


class HistoryTests(Base):
    def finish_ticket(self, reviewed_tip=True):
        repo = self.repo
        repo.write("docs/tickets/001-pick.md", ticket(status="doing"))
        repo.commit("docs: start ticket 001")
        repo.git("checkout", "-q", "-b", "ticket/001-pick")
        repo.write("app.py", "print('hi')\n")
        work = repo.commit("feat: pick a time")
        repo.git("checkout", "-q", "main")
        repo.clock += 60
        repo.git("merge", "-q", "--no-ff", "ticket/001-pick", "-m", "merge: ticket 001 pick a time", "-m", "Ticket: 001")
        reviewed = work if reviewed_tip else repo.git("rev-parse", "HEAD~1")
        repo.write("docs/tickets/001-pick.md",
                   ticket(status="done", extra="reviewed: %s\n" % reviewed[:10],
                          evidence="- `python3 app.py` printed hi at %s" % work[:8]))
        repo.commit("docs: finish ticket 001")
        return work

    def test_finished_ticket_with_review_evidence_and_merge_is_clean(self):
        self.finish_ticket()
        self.assertEqual(self.repo.codes(), [])

    def test_issue_is_fixed_by_its_ticket_or_by_a_commit_that_names_it(self):
        self.finish_ticket()
        repo = self.repo
        repo.write("docs/ISSUES.md", "# Issues\n\n" + issue(1, "fixed", ticket="001") + "\n" + issue(2, "fixed", "agent"))
        self.assertEqual(repo.codes(), ["issue-unproven", "issue-untried"])
        repo.write("docs/STATUS.md", STATUS + "\n## Try\n- [001][問題 2] Pick a time.\n")
        self.assertEqual(repo.codes(), ["issue-unproven"])
        repo.write("app.py", "print('hello')\n")
        fix = repo.commit("fix: stop the flicker", "-m", "Evidence: python3 app.py -> hello\nReviewed: no\nIssue: 2")
        project = docs_check.Project(repo.root)
        self.assertEqual(project.findings, [])
        self.assertEqual(project.issues[0]["fix"]["subject"], "merge: ticket 001 pick a time")
        self.assertEqual((project.issues[1]["fix"]["sha"], project.issues[1]["fix"]["time"]), (fix, repo.clock))

    def test_issue_left_open_after_its_ticket_is_done_warns(self):
        self.finish_ticket()
        self.repo.write("docs/ISSUES.md", issue(1, ticket="001"))
        self.assertEqual(self.repo.codes(), ["issue-stale"])

    def test_records_written_inside_the_merge_commit_are_read(self):
        repo = self.repo
        repo.write("docs/tickets/001-pick.md", ticket(status="doing"))
        repo.commit("docs: start ticket 001")
        repo.git("checkout", "-q", "-b", "ticket/001-pick")
        repo.write("app.py", "print('hi')\n")
        work = repo.commit("feat: pick a time")
        repo.git("checkout", "-q", "main")
        repo.git("merge", "-q", "--no-ff", "--no-commit", "ticket/001-pick")
        done = ticket(status="done", extra="reviewed: %s\n" % work[:10], evidence="- ran at %s" % work[:8])
        repo.write("docs/tickets/001-pick.md", done)
        repo.commit("merge: ticket 001 pick a time", "-m", "Ticket: 001")
        self.assertEqual(len(repo.git("rev-list", "--parents", "-1", "HEAD").split()), 3)
        self.assertEqual(self.repo.codes(), [])
        repo.write("docs/tickets/001-pick.md", done.replace("Two people", "Four people"))
        repo.commit("docs: change what done means")
        self.assertEqual(self.repo.codes(), ["evidence-stale"])

    def test_done_without_evidence_review_or_merge_warns(self):
        self.repo.write("docs/tickets/001-pick.md", ticket(status="doing"))
        self.repo.commit("docs: start")
        self.repo.write("docs/tickets/001-pick.md", ticket(status="done"))
        self.repo.commit("docs: finish")
        self.assertEqual(self.repo.codes("warn"), ["evidence-missing", "merge-missing", "review-missing"])
        self.assertEqual(self.repo.codes("error"), [])

    def test_review_of_another_commit_than_the_merged_one_is_stale(self):
        self.finish_ticket(reviewed_tip=False)
        self.assertEqual(self.repo.codes(), ["review-stale"])

    def test_records_added_after_the_review_do_not_make_it_stale(self):
        repo = self.repo
        repo.commit("docs: plan")
        repo.git("checkout", "-q", "-b", "ticket/001-pick")
        repo.write("app.py", "print('hi')\n")
        reviewed = repo.commit("feat: pick a time")
        repo.write("docs/evidence/001/out.txt", "hi\n")
        repo.write("docs/tickets/001-pick.md", ticket(status="review", evidence="- ran at %s" % reviewed[:8]))
        repo.commit("docs: evidence and review")
        done = ticket(status="done", extra="reviewed: %s\n" % reviewed[:10], evidence="- ran at %s" % reviewed[:8])

        def merge():
            repo.git("checkout", "-q", "main")
            repo.git("merge", "-q", "--no-ff", "--no-commit", "ticket/001-pick")
            repo.write("docs/tickets/001-pick.md", done)
            repo.commit("merge: ticket 001 pick", "-m", "Ticket: 001")
            return repo.codes()

        self.assertEqual(merge(), [])
        repo.git("reset", "-q", "--hard", "HEAD~1")
        repo.git("checkout", "-q", "ticket/001-pick")
        repo.write("app.py", "print('bye')\n")
        repo.commit("fix: one more thing")
        self.assertEqual(merge(), ["review-stale"])

    def test_reviewed_no_is_reported_as_unreviewed(self):
        work = self.finish_ticket()
        text = ticket(status="done", extra="reviewed: no\n", evidence="- ran at %s" % work[:8])
        self.repo.write("docs/tickets/001-pick.md", text)
        self.repo.commit("docs: say it was not reviewed")
        self.assertEqual(self.repo.codes(), ["review-none"])

    def test_done_when_changed_after_evidence_marks_evidence_stale(self):
        work = self.finish_ticket()
        fresh = ticket(status="done", extra="reviewed: %s\n" % work[:10], done="Three people see the overlap",
                       evidence="- `python3 app.py` printed hi at %s" % work[:8])
        self.repo.write("docs/tickets/001-pick.md", fresh)
        self.assertEqual(self.repo.codes(), ["evidence-stale"], "uncommitted change counts")
        self.repo.commit("docs: change what done means")
        self.assertEqual(self.repo.codes(), ["evidence-stale"])
        self.repo.write("docs/tickets/001-pick.md", fresh.replace("printed hi", "printed hi again"))
        self.repo.commit("docs: redo the evidence")
        self.assertEqual(self.repo.codes(), [])

    def test_ticket_recorded_after_the_fact_is_not_chased_for_review(self):
        self.repo.write("docs/tickets/001-old.md", ticket(status="done", evidence="(nothing kept from the old flow)"))
        self.repo.commit("docs: import old tickets")
        project = docs_check.Project(self.repo.root)
        self.assertEqual([f.code for f in project.findings], [])
        self.assertIn("after-the-fact", project.tickets[0].flags)

    def test_evidence_naming_an_unknown_commit_warns(self):
        work = self.finish_ticket()
        text = ticket(status="done", extra="reviewed: %s\n" % work[:10], evidence="- ran at abc1234, on 20261222")
        self.repo.write("docs/tickets/001-pick.md", text)
        self.repo.commit("docs: wrong sha")
        self.assertEqual(self.repo.codes(), ["evidence-commit", "evidence-commit"])


class DirectCommitTests(Base):
    def subjects(self):
        return [c["subject"] for c in docs_check.direct_commits(self.repo.root)]

    def test_trailers_count_wherever_they_stand_and_through_a_merge(self):
        repo = self.repo
        repo.base()
        repo.commit("docs: plan")
        repo.write("a.py", "1\n")
        repo.commit("fix: a", "-m", "Evidence: python3 a.py -> ok", "-m", "Co-Authored-By: Someone <s@example.invalid>")
        repo.git("checkout", "-q", "-b", "fix-b")
        repo.write("b.py", "1\n")
        fix = repo.commit("fix: b", "-m", "Evidence: python3 b.py -> ok\nIssue: 4\nReviewed: no")
        repo.git("checkout", "-q", "main")
        repo.git("merge", "-q", "--no-ff", "fix-b", "-m", "merge: b")
        self.assertEqual(self.subjects(), [])
        history = docs_check.History(repo.root)
        self.assertEqual(history.issue_fixes()[4]["subject"], "merge: b")
        self.assertEqual([c["subject"] for c in docs_check.review_unsaid(repo.root, history)], ["fix: a"])
        repo.git("checkout", "-q", "fix-b")
        repo.write("c.py", "1\n")
        repo.commit("feat: nobody asked")
        repo.git("checkout", "-q", "main")
        repo.git("merge", "-q", "--no-ff", "fix-b", "-m", "merge: more of b")
        self.assertEqual(self.subjects(), ["merge: more of b"])
        self.assertTrue(fix)

    def test_a_change_outside_a_ticket_says_whether_it_was_reviewed(self):
        repo = self.repo
        repo.base()
        first = repo.commit("docs: plan")
        for name, said in (("a", None), ("b", "no"), ("c", first), ("d", "yes"), ("e", "abcdef1")):
            repo.write(name + ".py", "1\n")
            repo.commit("fix: " + name, "-m", "Evidence: ran it -> ok" + ("\nReviewed: " + said if said else ""))
        repo.write("docs/notes.md", "x\n")
        repo.commit("docs: notes", "-m", "Evidence: read it -> ok")
        repo.write(".gitignore", "build/\n")
        repo.commit("chore: ignore build output", "-m", "Evidence: git status -> clean")
        found = [str(f) for f in docs_check.Project(repo.root).findings if f.code == "review-unsaid"]
        self.assertEqual(len(found), 1)
        self.assertIn("3 commits changed code", found[0])
        repo.commit("docs: reconcile", "-m", "Reconciled: %s" % repo.git("rev-parse", "HEAD"))
        self.assertNotIn("review-unsaid", repo.codes())

    def test_a_project_without_a_workflow_is_told(self):
        self.repo.base()
        os.remove(os.path.join(self.repo.root, "docs/WORKFLOW.md"))
        self.assertIn("workflow-missing", self.repo.codes("warn"))

    def test_lists_where_one_value_belongs_are_findings_not_a_crash(self):
        keys = ("status", "phase", "feature", "reviewed", "blocked", "needs", "risk", "kind", "retro")
        self.repo.base()
        for key in keys:
            self.repo.write("docs/tickets/003-x.md", ticket("done", "%s: [abc1234, def5678]\n" % key, evidence="ran at abc1234"))
            self.repo.commit("docs: %s" % key)
            self.repo.codes()
        for key in ("status", "decided-by", "ratified", "ticket", "feature", "superseded-by"):
            self.repo.write("docs/decisions/0001-x.md", "---\nstatus: superseded\ndecided-by: you\n%s: [001, 002]\n---\n# X\n" % key)
            self.repo.codes()

    def test_lists_code_commits_without_trailers_only(self):
        repo = self.repo
        first = repo.commit("docs: plan")
        repo.commit("docs: adopt", "-m", "Reconciled: %s" % first)
        repo.write("a.py", "1\n")
        repo.commit("feat: vibe one")
        repo.write("b.py", "1\n")
        repo.commit("fix: small thing", "-m", "Evidence: python3 b.py -> ok")
        repo.write("docs/notes.md", "x\n")
        repo.write("README.md", "x\n")
        repo.commit("docs: notes")
        repo.git("checkout", "-q", "-b", "ticket/003-x")
        repo.write("c.py", "1\n")
        repo.commit("feat: worker commit")
        repo.git("checkout", "-q", "main")
        repo.git("merge", "-q", "--no-ff", "ticket/003-x", "-m", "merge: ticket 003", "-m", "Ticket: 003")
        repo.git("checkout", "-q", "-b", "side")
        repo.write("d.py", "1\n")
        repo.commit("feat: someone else's branch")
        repo.git("checkout", "-q", "main")
        repo.git("merge", "-q", "--no-ff", "side", "-m", "Merge branch 'side'")
        self.assertEqual(self.subjects(), ["feat: vibe one", "Merge branch 'side'"])

    def test_reconciled_trailer_moves_the_watermark_to_the_named_commit(self):
        repo = self.repo
        repo.commit("docs: plan")
        repo.write("a.py", "1\n")
        seen = repo.commit("feat: vibe one")
        repo.write("b.py", "1\n")
        repo.commit("feat: vibe two")
        self.assertEqual(self.subjects(), ["feat: vibe one", "feat: vibe two"])
        repo.commit("chore: acknowledge direct commits", "-m", "Reconciled: %s" % seen[:9])
        self.assertEqual(self.subjects(), ["feat: vibe two"])

    def test_history_up_to_the_commit_that_set_the_project_up_is_not_listed(self):
        repo = self.repo
        for name in ("docs/STATUS.md", "docs/ROADMAP.md", "docs/tickets/002-sign-in.md"):
            os.remove(os.path.join(repo.root, name))  # this project has no plan yet
        repo.write("old.py", "1\n")
        repo.commit("feat: written before any ticket existed")
        self.assertEqual(self.subjects(), ["feat: written before any ticket existed"], "no plan yet: nothing to measure from")
        repo.write("docs/STATUS.md", "# Status\n\n## Next\nx\n\n## Waiting on you\n- none\n\n## Unverified\n- none\n")
        repo.write("scripts/docs_check.py", "# the checker, copied in\n")
        repo.write(".gitignore", "node_modules\n")
        repo.commit("docs: initialize project plan")
        self.assertEqual(self.subjects(), [], "the setup commit and what came before it need no ticket")
        repo.write("a.py", "1\n")
        repo.commit("feat: vibe after setup")
        self.assertEqual(self.subjects(), ["feat: vibe after setup"])

    def test_after_setup_every_code_commit_is_listed_until_a_watermark(self):
        self.repo.commit("docs: plan")
        self.repo.write("a.py", "1\n")
        self.repo.commit("feat: no ticket")
        self.assertEqual(self.subjects(), ["feat: no ticket"])


class CommandLineTests(Base):
    def run_main(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = docs_check.main([self.repo.root] + list(args))
        return code, out.getvalue()

    def test_exit_status_and_output(self):
        code, out = self.run_main()
        self.assertEqual((code, out), (0, "0 errors, 0 warnings\n"))
        self.repo.write("docs/tickets/001-a.md", ticket(status="wip").replace("phase: 1", "phase: 9"))
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn('error docs/tickets/001-a.md:2: status "wip" is not one of todo, doing, review, done, dropped', out)
        self.assertTrue(out.endswith("1 error, 1 warning\n"))

    def test_strict_fails_on_warnings(self):
        self.repo.write("docs/tickets/001-a.md", ticket().replace("phase: 1", "phase: 9"))
        self.assertEqual(self.run_main()[0], 0)
        self.assertEqual(self.run_main("--strict")[0], 1)

    def test_direct_prints_one_line_per_commit(self):
        self.repo.commit("docs: plan")
        self.repo.write("a.py", "1\n")
        self.repo.commit("feat: vibe one")
        code, out = self.run_main("--direct")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"^[0-9a-f]{7}\t\d{4}-\d\d-\d\d\tTest\tfeat: vibe one\n$")

    def test_an_older_copy_of_the_checker_in_the_project_is_reported(self):
        with open(docs_check.__file__, "rb") as handle:
            current = handle.read().decode("utf-8")
        self.repo.write("scripts/docs_check.py", current)
        self.repo.commit("chore: add the checker")
        self.assertEqual(self.run_main(), (0, "0 errors, 0 warnings\n"))
        self.repo.write("scripts/docs_check.py", current + "# an older copy\n")
        self.repo.commit("chore: checker drifts")
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("warn  scripts/docs_check.py: not the same as the checker that is running", out)
        self.assertTrue(out.endswith("0 errors, 1 warning\n"))
        self.assertEqual(self.run_main("--strict")[0], 1)
        shutil.rmtree(os.path.join(self.repo.root, ".git"))
        self.assertIn("warn  scripts/docs_check.py: not the same as the checker that is running", self.run_main()[1])

    def test_the_number_of_git_runs_does_not_grow_with_finished_tickets(self):
        def runs():
            calls, real = [], subprocess.run
            subprocess.run = lambda *args, **kwargs: calls.append(args) or real(*args, **kwargs)
            try:
                project = docs_check.Project(self.repo.root)
            finally:
                subprocess.run = real
            self.assertNotIn("evidence-commit", [f.code for f in project.findings])
            return len(calls)

        self.repo.write("a.py", "1\n")
        work = self.repo.commit("feat: a")
        done = ticket(status="done", extra="reviewed: %s\n" % work[:10], evidence="- ran at %s" % work[:8])
        self.repo.write("docs/tickets/011-b.md", done)
        self.repo.commit("docs: one done")
        few = runs()
        for number in range(12, 32):
            self.repo.write("docs/tickets/%03d-b.md" % number, done)
        self.repo.commit("docs: many done")
        self.assertEqual(runs(), few)

    def test_works_outside_git(self):
        shutil.rmtree(os.path.join(self.repo.root, ".git"))
        self.repo.write("docs/tickets/001-a.md", ticket(status="done", evidence="- ran at abc1234"))
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("review-missing", [f.code for f in docs_check.Project(self.repo.root).findings])


if __name__ == "__main__":
    unittest.main()
