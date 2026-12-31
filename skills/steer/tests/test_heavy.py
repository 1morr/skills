"""Tests for scripts/heavy.py: the line every heavy command on this machine waits in.

usage: python3 -m unittest discover -s skills/steer/tests
Each test gets its own state folder, so nothing here waits behind real work.
"""
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HEAVY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "heavy.py")


class HeavyTests(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="heavy-test-")
        self.log = os.path.join(self.base, "log.txt")
        self.env = dict(os.environ, STEER_HEAVY_DIR=os.path.join(self.base, "state"), STEER_HEAVY_POLL="0.1", STEER_HEAVY_MIN_FREE="0", STEER_HEAVY_MIN_DISK="0")
        self.env.pop("STEER_HEAVY_HELD", None)
        self.env.pop("STEER_HEAVY_SLOTS", None)
        self.started = []

    def tearDown(self):
        for process in self.started:
            if process.poll() is None:
                process.kill()
            process.wait()
            for stream in (process.stdout, process.stderr):
                if stream:
                    stream.close()
        shutil.rmtree(self.base, ignore_errors=True)

    def heavy(self, *args, **more):
        return subprocess.run([sys.executable, HEAVY] + list(args), env=dict(self.env, **more), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)

    def start(self, label, shell, **more):
        process = subprocess.Popen([sys.executable, HEAVY, "run", label, "--", "sh", "-c", shell], env=dict(self.env, **more),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.started.append(process)
        return process

    def note(self, word):
        return "echo %s >> '%s'" % (word, self.log)

    def lines(self):
        try:
            with open(self.log) as handle:
                return handle.read().split()
        except OSError:
            return []

    def status(self):
        return json.loads(self.heavy("status", "--json").stdout.decode("utf-8"))

    def until(self, check, what, seconds=15):
        end = time.time() + seconds
        while time.time() < end:
            if check():
                return
            time.sleep(0.05)
        self.fail("never happened: " + what)

    def test_runs_the_command_and_hands_back_its_exit_code(self):
        done = self.heavy("run", "a job", "--", "sh", "-c", self.note("ran") + "; exit 7")
        self.assertEqual(done.returncode, 7)
        self.assertEqual(self.lines(), ["ran"])
        self.assertEqual(self.heavy("run", "missing", "--", "no-such-command-anywhere").returncode, 127)

    def test_the_second_waits_until_the_first_is_done(self):
        first = self.start("first job", self.note("a-start") + "; sleep 1.2; " + self.note("a-end"))
        self.until(lambda: self.lines() == ["a-start"], "the first job starting")
        second = self.start("second job", self.note("b"))
        self.until(lambda: len(self.status()["waiting"]) == 1, "the second job standing in line")
        now = self.status()
        self.assertEqual([row["label"] for row in now["running"]], ["first job"])
        self.assertEqual([row["label"] for row in now["waiting"]], ["second job"])
        self.assertEqual(now["running"][0]["cwd"], os.getcwd())
        self.assertEqual((first.wait(), second.wait()), (0, 0))
        self.assertEqual(self.lines(), ["a-start", "a-end", "b"])
        self.assertIn(b"waiting for: first job", second.stderr.read())
        self.assertEqual((self.status()["running"], self.status()["waiting"]), ([], []))

    def test_the_line_moves_in_the_order_people_joined_it(self):
        first = self.start("first", "sleep 1")
        self.until(lambda: len(self.status()["running"]) == 1, "the first job starting")
        second = self.start("second", self.note("second"))
        self.until(lambda: len(self.status()["waiting"]) == 1, "the second joining")
        third = self.start("third", self.note("third"))
        self.until(lambda: len(self.status()["waiting"]) == 2, "the third joining")
        self.assertEqual([row["label"] for row in self.status()["waiting"]], ["second", "third"])
        for process in (first, second, third):
            process.wait()
        self.assertEqual(self.lines(), ["second", "third"])

    def test_more_slots_let_that_many_run_together(self):
        self.assertEqual(self.heavy("slots", "2").stdout.decode().strip(), "slots: 2")
        first = self.start("first", "sleep 1; " + self.note("slow"))
        self.until(lambda: len(self.status()["running"]) == 1, "the first job starting")
        second = self.start("second", self.note("quick"))
        self.assertEqual((second.wait(), first.wait()), (0, 0))
        self.assertEqual(self.lines(), ["quick", "slow"], "the second did not wait for the first")
        self.assertEqual(self.status()["slots"], 2)

    def test_a_job_that_dies_gives_its_place_back(self):
        first = self.start("doomed", "sleep 30")
        self.until(lambda: len(self.status()["running"]) == 1, "the first job starting")
        first.send_signal(signal.SIGKILL)
        first.wait()
        self.until(lambda: self.status()["running"] == [], "the dead job leaving the list", 5)
        self.assertEqual(self.heavy("run", "next", "--", "true").returncode, 0)

    def test_stopping_the_runner_stops_what_it_started(self):
        first = self.start("to be stopped", "sleep 30 & echo $! >> '%s'; wait" % self.log)
        self.until(lambda: len(self.lines()) == 1, "the job starting its own child")
        child = int(self.lines()[0])
        first.terminate()
        self.assertEqual(first.wait(), 128 + signal.SIGTERM)

        def gone():
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                return True
            return False
        self.until(gone, "the child of the stopped job going away", 5)
        self.assertEqual(self.status()["running"], [])

    def test_a_job_inside_a_job_does_not_wait_for_itself(self):
        inner = "'%s' '%s' run inner -- sh -c \"%s\"" % (sys.executable, HEAVY, self.note("inner"))
        done = self.heavy("run", "outer", "--", "sh", "-c", inner)
        self.assertEqual((done.returncode, self.lines()), (0, ["inner"]))

    def test_status_tells_what_is_left_on_the_machine(self):
        box = self.status()["machine"]
        self.assertGreater(box["disk_free_gb"], 0)
        self.assertTrue(box["memory_free_percent"] is None or 0 <= box["memory_free_percent"] <= 100)
        text = self.heavy("status").stdout.decode()
        self.assertIn("running:\n  (none)\nwaiting:\n  (none)\nmachine: disk free", text)

    def test_low_memory_holds_a_job_back_and_says_so(self):
        held = self.start("big job", self.note("ran"), STEER_HEAVY_MIN_FREE="101")
        self.until(lambda: len(self.status()["running"]) + len(self.status()["waiting"]) == 1, "the job taking its turn")
        time.sleep(0.6)
        self.assertEqual(self.lines(), [], "it must not start while memory is short")
        held.terminate()
        held.wait()
        if self.status()["machine"]["memory_free_percent"] is not None:
            self.assertIn(b"waiting for: memory", held.stderr.read())

    def test_gives_up_when_the_line_does_not_move_in_time(self):
        first = self.start("long job", "sleep 5")
        self.until(lambda: len(self.status()["running"]) == 1, "the first job starting")
        late = self.heavy("run", "impatient", "--wait", "0.01", "--", "sh", "-c", self.note("ran"))
        self.assertEqual((late.returncode, self.lines()), (75, []))
        self.assertIn(b"gave up after 0.01 min", late.stderr)
        self.assertEqual(self.status()["waiting"], [], "it left the line")
        first.terminate()

    def test_whoever_holds_a_place_signs_it_for_the_others_to_read(self):
        first = self.start("signed job", "sleep 5")
        self.until(lambda: len(self.status()["running"]) == 1, "the job starting")
        with open(os.path.join(self.env["STEER_HEAVY_DIR"], "slot-0.lock"), encoding="utf-8") as lock:
            self.assertEqual(json.load(lock)["label"], "signed job")
        first.terminate()

    def load(self):
        spec = importlib.util.spec_from_file_location("heavy_under_test", HEAVY)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_too_little_disk_refuses_before_joining_the_line(self):
        done = self.heavy("run", "big build", "--", "sh", "-c", self.note("ran"), STEER_HEAVY_MIN_DISK="99999999")
        self.assertEqual((done.returncode, self.lines()), (74, []))
        self.assertIn(b"disk low:", done.stderr)
        self.assertIn(b"was not run", done.stderr)
        self.assertEqual(self.status()["waiting"], [], "it never joined the line")

    def test_the_disk_is_looked_at_again_when_its_turn_comes(self):
        module = self.load()
        looks = []

        def short_the_second_time():
            looks.append(1)
            return (1.0, 10.0, "/somewhere") if len(looks) > 1 else None

        handlers = [(number, signal.getsignal(number)) for number in (signal.SIGTERM, signal.SIGINT)]
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(module, "disk_short", short_the_second_time):
                code = module.run("filled meanwhile", ["sh", "-c", self.note("ran")])
        finally:
            for number, handler in handlers:
                signal.signal(number, handler)
        self.assertEqual((code, self.lines(), len(looks)), (74, [], 2))
        self.assertEqual(self.status()["running"], [], "it gave the place back")

    def test_a_line_it_may_not_write_says_so_and_does_not_run(self):
        blocker = os.path.join(self.base, "a-file")
        with open(blocker, "w") as handle:
            handle.write("not a folder")
        done = self.heavy("run", "sandboxed", "--", "sh", "-c", self.note("ran"), STEER_HEAVY_DIR=os.path.join(blocker, "state"))
        self.assertEqual((done.returncode, self.lines()), (73, []))
        self.assertIn(b"cannot join the line:", done.stderr)
        self.assertNotIn(b"Traceback", done.stderr)

    def test_status_works_where_the_line_is_read_only(self):
        first = self.start("visible job", "sleep 5")
        self.until(lambda: len(self.status()["running"]) == 1, "the job starting")
        folder = self.env["STEER_HEAVY_DIR"]
        lock = os.path.join(folder, "slot-0.lock")
        os.chmod(lock, 0o400)
        os.chmod(folder, 0o500)
        try:
            self.assertEqual([row["label"] for row in self.status()["running"]], ["visible job"])
        finally:
            os.chmod(folder, 0o700)
            os.chmod(lock, 0o600)
        first.terminate()

    def test_the_line_lives_where_a_sandboxed_session_can_write(self):
        module = self.load()
        env = dict((key, value) for key, value in os.environ.items() if key != "STEER_HEAVY_DIR")
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(module.os, "makedirs") as made:
            where = module.state_dir()
        self.assertEqual(where, "/tmp/steer-heavy-%d" % os.getuid())
        self.assertEqual(made.call_args[0][0], where)

    def test_anything_else_prints_the_usage(self):
        for args in ([], ["run", "label"], ["run", "label", "true"], ["run", "label", "--wait", "soon", "--", "true"], ["slots", "0"], ["status", "--loud"]):
            self.assertEqual(self.heavy(*args).returncode, 2, args)


if __name__ == "__main__":
    unittest.main()
