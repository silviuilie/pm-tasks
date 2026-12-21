"""Tests for `tasks ui`: the board's logic, and the real thing on a pseudo-terminal."""

import fcntl
import importlib.machinery
import importlib.util
import os
import pty
import re
import select
import struct
import subprocess
import sys
import tempfile
import termios
import textwrap
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "tasks")
_loader = importlib.machinery.SourceFileLoader("tasks_cli_ui", SCRIPT)
_spec = importlib.util.spec_from_loader("tasks_cli_ui", _loader)
tc = importlib.util.module_from_spec(_spec)
_loader.exec_module(tc)

BASE = textwrap.dedent("""\
    ## Active

    - [ ] **T-001 Passes**
      - verify: repo: true

    - [ ] **T-002 Fails**
      - verify: repo: echo the reason; false

    - [ ] **T-003 By hand**
      - blocked-by: T-002 - needs it
      - verify: manual: look at the page

    ## Done

    - [x] ~~**T-004 Broke**~~ (2026-11-01)
      - verify: repo: false
    """)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "TASKS.md")
        self.write(BASE)

    def tearDown(self):
        self.dir.cleanup()

    def write(self, text):
        with open(self.path, "w") as f:
            f.write(text)

    def text(self):
        with open(self.path) as f:
            return f.read()

    def wait(self, cond, what):
        end = time.time() + 15
        while not cond():
            self.assertLess(time.time(), end, "timed out: %s" % what)
            time.sleep(0.02)


class BoardTest(Base):
    def setUp(self):
        super().setUp()
        self.b = tc.Board(self.path)
        self.addCleanup(self.b.stop)

    def settle(self):
        def idle():
            self.b.pump()
            return not (self.b.check_job or self.b.edit_job)
        self.wait(idle, "job to finish")

    def states(self):
        return {t.id: self.b.state(t) for t in self.b.every}

    def test_check_fills_in_without_blocking(self):
        self.write(BASE.replace("repo: true", "repo: sleep 1"))
        self.b.pump()
        self.assertEqual(self.states()["T-001"], ("", "-"))
        began = time.time()
        self.b.check()
        self.b.pump()
        self.assertLess(time.time() - began, 0.8)
        self.assertEqual(self.states()["T-001"], ("", "..."))
        self.assertEqual(self.states()["T-003"], ("ok", "manual"))
        self.settle()
        self.assertEqual(self.states(), {"T-001": ("OPEN-BUT-PASSING", "pass"), "T-002": ("ok", "fail"),
                                         "T-003": ("ok", "manual"), "T-004": ("DONE-BUT-FAILING", "fail")})
        self.assertIn("    | the reason", self.b.details(self.b.tasks[1]))

    def test_changed_verify_line_drops_the_result(self):
        self.b.check()
        self.settle()
        self.write(BASE.replace("repo: true", "repo: test -d /"))
        self.b.pump()
        self.assertEqual(self.states()["T-001"], ("", "-"))
        self.assertEqual(self.states()["T-002"], ("ok", "fail"))

    def test_close_passes_and_refuses(self):
        self.b.close(self.b.tasks[1])
        self.settle()
        self.assertTrue(self.b.bad)
        self.assertIn("verify fails, not closing", self.b.message[0])
        self.assertEqual(self.states()["T-002"], ("ok", "fail"))
        self.b.close(self.b.tasks[0])
        self.settle()
        self.assertIn("closed T-001 Passes", self.b.message)
        self.assertEqual(self.states()["T-001"], ("ok", "pass"))
        self.assertEqual(self.b.cursor, 0)                           # doesn't follow it down to Done
        self.b.close(self.b.tasks[1])                                # manual, not confirmed
        self.settle()
        self.assertIn("not confirmed", self.b.message[0])

    def test_start_reopen_add(self):
        self.b.start(self.b.tasks[2])
        self.settle()
        self.assertIn("blocked by T-002", self.b.message[0])
        self.b.start(self.b.tasks[0])
        self.settle()
        self.assertEqual(self.b.tasks[0].status, "in-progress")
        self.b.reopen(self.b.every[3], "--it broke")
        self.settle()
        self.assertIn("was done 2026-11-01: --it broke", self.text())
        self.b.add("--odd title", ["manual: look"])
        self.settle()
        self.assertEqual((self.b.current().id, self.b.current().title), ("T-005", "odd title"), self.b.message)
        self.b.add("Bad", ["repo: rm -rf x"])
        self.settle()
        self.assertIn("unsafe verify", self.b.message[0])

    def test_edit_during_close_is_not_lost(self):
        self.write(BASE.replace("repo: true", "repo: sleep 1"))
        self.b.pump()
        self.b.close(self.b.tasks[0])
        time.sleep(0.5)
        edited = self.text().replace("needs it", "someone else's edit")
        self.write(edited)
        self.settle()
        self.assertEqual(self.text(), edited)
        self.assertIn("changed meanwhile", self.b.message[0])

    def test_views(self):
        ids = lambda: [t.id for t in self.b.tasks]
        self.assertEqual(ids(), ["T-001", "T-002", "T-003"])         # unfinished; T-004 not checked yet
        self.b.check()
        self.settle()
        self.assertEqual(ids(), ["T-001", "T-002", "T-003", "T-004"])    # done but failing: always shown
        self.b.select("T-003")
        self.b.next_view()
        self.assertEqual((self.b.view, ids()), ("ready", ["T-001", "T-002", "T-004"]))   # T-003 is blocked
        self.b.check()
        self.b.pump()
        self.assertIn("T-004", ids())                                # still there while checking again
        self.settle()
        self.b.next_view()
        self.assertEqual((self.b.view, len(ids())), ("all", 4))
        self.b.next_view()
        self.b.select("T-001")
        self.b.close(self.b.current())
        self.settle()
        self.assertEqual((self.b.view, ids()), ("unfinished", ["T-002", "T-003", "T-004"]))
        self.assertEqual(self.b.current().id, "T-002")

    def test_lint_problem_is_shown(self):
        self.write(BASE.replace("repo: true", "repo: sudo true"))
        self.b.pump()
        self.b.check()
        self.settle()
        self.assertTrue(self.b.bad)
        self.assertIn("unsafe verify", self.b.message[0])

    def test_stop_during_close_writes_nothing(self):
        text = BASE.replace("repo: true", "repo: sleep 2")
        self.write(text)
        self.b.pump()
        self.b.close(self.b.tasks[0])
        time.sleep(0.5)
        began = time.time()
        self.b.stop()
        self.assertLess(time.time() - began, 1)
        time.sleep(2)
        self.assertEqual(self.text(), text)
        self.assertEqual(os.listdir(self.dir.name), ["TASKS.md"])


class TextTest(unittest.TestCase):
    def test_clip_wrap_clean(self):
        self.assertEqual(tc.clip("日本語", 5), "日本")
        self.assertEqual(tc.wrap("one two three", 8), ["one two", "three"])
        self.assertEqual(tc.wrap("abcdefgh", 3), ["abc", "def", "gh"])
        self.assertEqual(tc.wrap("", 5), [""])
        self.assertEqual(tc.clean("a\x1b[31m\x9bb\nc"), "a[31mb c")


    def test_edit_line(self):
        def typed(text, at, *keys):
            for k in keys:
                text, at = tc.edit_line(text, at, k)
            return text[:at] + "|" + text[at:]
        self.assertEqual(typed("", 0, "left", "backspace", "delete", "a", "c", "left", "b"), "ab|c")
        self.assertEqual(typed("one two  three", 14, "word-left", "word-left"), "one |two  three")
        self.assertEqual(typed("one two  three", 0, "word-right", "word-right"), "one two|  three")
        self.assertEqual(typed("one two", 7, "del-word"), "one |")
        self.assertEqual(typed("one two", 4, "del-before"), "|two")
        self.assertEqual(typed("one two", 3, "del-after", "right"), "one|")
        self.assertEqual(typed("ab", 1, "delete", "home", "x", "end"), "xa|")
        self.assertEqual(typed("ab", 1, None, 410, "\x1b", "\t"), "a|b")       # nothing to type


class ScreenTest(Base):
    """Keys in, file and screen out."""

    def open(self, rows=24, cols=100):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.environ.update(TERM="xterm", TASKS_BY="tester", LC_ALL="en_US.UTF-8")
            time.sleep(0.2)                                          # until the size is set
            os.execv(sys.executable, [sys.executable, SCRIPT, "ui", "-f", self.path])
        self.size(rows, cols)
        self.seen = ""
        self.status = None
        self.addCleanup(self.finish)

    def size(self, rows, cols):
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def finish(self):
        if self.status is None:
            os.kill(self.pid, 9)
            os.waitpid(self.pid, 0)
        try:
            os.close(self.fd)
        except OSError:                      # closed by the test
            pass

    def read(self):
        while select.select([self.fd], [], [], 0.05)[0]:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                return
            if not data:
                return
            self.seen += data.decode("utf-8", "replace")

    def expect(self, text):
        def there():
            self.read()
            return text in re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", self.seen)
        self.wait(there, "%r on screen" % text)
        self.seen = ""

    def send(self, keys):
        os.write(self.fd, keys.encode())

    def quit(self):
        self.send("q")

        def ended():
            self.read()
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.status = status
            return pid
        self.wait(ended, "the board to quit")
        self.assertEqual(self.status, 0)

    def test_session(self):
        self.open()
        self.expect("DONE-BUT-FAILING")
        self.send("jj")
        self.send("x")
        self.expect("did you check the above?")
        self.send("n")
        self.expect("not confirmed")
        self.assertEqual(self.text(), BASE)
        self.send("x")
        self.expect("did you check the above?")
        self.send("y")
        self.expect("closed T-003")
        self.assertIn("confirmed: manual by tester", self.text())
        self.send("a")
        self.expect("title:")
        self.send("Née\r")
        self.expect("How to check")
        self.send("look at it\r")
        self.expect("Not added: --verify needs")
        self.send("manual:look\r")
        self.expect("Press enter to save the task")
        self.send("\r")
        self.expect("added T-005")
        self.assertRegex(self.text(), r"\*\*T-005 Née\*\*\n  - verify: manual: look\n  - added: \S+ by tester\n")
        self.quit()

    def test_moving_while_typing(self):
        self.open()
        self.expect("DONE-BUT-FAILING")
        self.send("a")
        self.expect("title:")
        self.send("one three")
        for word_left in ("\x1b[1;5D", "\x1b[1;3D", "\x1bb", "\x1b[5D"):      # ctrl, alt, option: all the same
            self.send(word_left)
            time.sleep(0.1)
        for key in ("\x1b[1;5C", "\x1bOC", "two ", "\x1bOD", "\x1bOD", "\x7f", "W", "\x1b[1;2P"):
            self.send(key)                                           # the last one is unknown: ignored
            time.sleep(0.1)
        self.send("\r")
        self.expect("How to check")
        self.send("\r")
        self.expect("added T-005")
        self.assertIn("**T-005 one tWo three**", self.text())
        for home in ("\x1b[H", "\x1bOH", "\x1b[1~"):
            self.send("a")
            self.expect("title:")
            self.send("bc")
            self.send(home)
            time.sleep(0.1)
            self.send("a\r")
            self.expect("How to check")
            self.send("\r")
            self.expect("added T-")
        self.assertEqual(self.text().count(" abc**"), 3)
        self.send("a")
        self.expect("title:")
        self.send("\x1b")                                            # esc alone still cancels
        time.sleep(0.3)
        self.quit()                                                  # else q would be typed

    def test_edit_and_view_keys(self):
        ed = os.path.join(self.dir.name, "ed.sh")
        with open(ed, "w") as f:
            f.write("#!/bin/sh\nsed 's/Passes/Renamed here/' \"$1\" > \"$1.x\" && mv \"$1.x\" \"$1\"\n")
        os.chmod(ed, 0o755)
        os.environ["EDITOR"] = ed
        os.environ.pop("VISUAL", None)
        self.addCleanup(os.environ.pop, "EDITOR", None)
        self.open()
        self.expect("DONE-BUT-FAILING")
        self.send("e")
        self.expect("edited T-001 Renamed here")
        self.assertEqual(self.text(), BASE.replace("Passes", "Renamed here"))
        self.send("f")
        self.expect("[ready]")
        self.quit()

    def test_added_column_needs_room(self):
        self.open(cols=120)
        self.expect("ADDED")
        self.quit()
        os.close(self.fd)
        self.open(cols=100)
        self.expect("DONE-BUT-FAILING")
        self.assertNotIn("ADDED", self.seen)
        self.quit()

    def test_small_terminal(self):
        self.open(rows=3, cols=20)

        def drawn():
            self.read()
            return self.seen
        self.wait(drawn, "the first screen")     # keys sent before it would be lost
        self.send("j\rjjq")                       # q, not esc: esc could join the next key
        self.size(1, 5)
        time.sleep(0.5)
        self.quit()

    def test_needs_a_terminal(self):
        r = subprocess.run([sys.executable, SCRIPT, "ui", "-f", self.path], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 2)
        self.assertIn("needs a terminal", r.stderr)


if __name__ == "__main__":
    unittest.main()
