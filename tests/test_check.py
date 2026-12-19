"""Tests for scripts/todo-check. Run: python3 -m unittest discover -s tests"""

import importlib.machinery
import importlib.util
import io
import json
import os
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout, redirect_stderr

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "tasks")
_loader = importlib.machinery.SourceFileLoader("tasks_cli", SCRIPT)
_spec = importlib.util.spec_from_loader("tasks_cli", _loader)
tc = importlib.util.module_from_spec(_spec)
_loader.exec_module(tc)

GOOD = textwrap.dedent("""\
    # Tasks

    > tasks-md format.

    ## Active
    - [ ] **T-001 Open and still failing** - infra
      - verify: repo: false
    - [ ] **T-002 Open but already passing** - reader
      - verify: repo: true
      - verify: remote: test -d /
    - [ ] **T-003 Manual only** - infra
      - verify: manual: a person looks
    - [ ] **T-006 No verify at all**
      - Anthropic-style free sub-bullet

    ## Waiting On
    - [ ] **T-004 Waiting, passing** - since 2026-11-01
      - blocked-by: T-001
      - verify: remote: true

    ## Someday

    ## Done
    - [x] ~~**T-005 Done and passing**~~ (2026-11-21)
      - verify: repo: test -f TASKS.md
      - notes: a long note
        that continues here
    - [x] ~~**T-007 Done but failing**~~ (2026-11-20)
      - verify: repo: test -f no-such-file
    - [ ] ~~**T-008 Dropped idea**~~ (dropped 2026-11-19)
      - verify: repo: false

    ## Runners
    - remote: bash -s
    """)


def run(content, *args):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "TASKS.md")
        with open(p, "w") as f:
            f.write(content)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = tc.main([p] + list(args))
        return rc, out.getvalue(), err.getvalue()


class ParseTest(unittest.TestCase):
    def test_fields_and_status(self):
        tasks, runners, problems = tc.parse(GOOD)
        by = {t.id: t for t in tasks}
        self.assertEqual(runners, {"remote": "bash -s"})
        self.assertEqual(problems, [])
        self.assertEqual(by["T-001"].status, "open")
        self.assertEqual(by["T-004"].status, "waiting")
        self.assertEqual(by["T-005"].status, "done")
        self.assertEqual(by["T-005"].date, "2026-11-21")
        self.assertEqual(by["T-008"].status, "dropped")
        self.assertEqual(by["T-005"].title, "Done and passing")
        self.assertIn("that continues here", by["T-005"].values("notes")[0])
        self.assertEqual(by["T-002"].checks(), [("repo", "true"), ("remote", "test -d /")])
        self.assertEqual(by["T-006"].values("notes"), ["Anthropic-style free sub-bullet"])

    def test_anthropic_plain_file_parses(self):
        plain = "# Tasks\n\n## Active\n- [ ] **Send report** - for Ana, due Friday\n\n## Waiting On\n\n## Someday\n\n## Done\n- [x] ~~Old thing~~ (2026-11-02)\n"
        tasks, _, _ = tc.parse(plain)
        self.assertEqual([t.status for t in tasks], ["open", "done"])


class RunTest(unittest.TestCase):
    def test_verdicts(self):
        rc, out, err = run(GOOD, "--json")
        self.assertEqual(rc, 1, out + err)
        v = {t["id"]: (t["verdict"], t["checks"]) for t in json.loads(out)["tasks"]}
        self.assertEqual(v["T-001"], ("ok", "fail"))
        self.assertEqual(v["T-002"], ("OPEN-BUT-PASSING", "pass"))
        self.assertEqual(v["T-003"], ("ok", "manual"))
        self.assertEqual(v["T-004"], ("OPEN-BUT-PASSING", "pass"))
        self.assertEqual(v["T-005"], ("ok", "pass"))
        self.assertEqual(v["T-006"], ("ok", "no-verify"))
        self.assertEqual(v["T-007"], ("DONE-BUT-FAILING", "fail"))
        self.assertEqual(v["T-008"], ("ok", "skipped"))

    def test_header_names_the_columns(self):
        _, out, _ = run(GOOD, "--only", "T-001")
        self.assertEqual(out.splitlines()[0].split(), ["VERDICT", "ID", "STATUS", "CHECK", "TITLE"])
        _, out, _ = run(GOOD, "--only", "T-999")
        self.assertNotIn("VERDICT", out)

    def test_only_and_where(self):
        rc, out, _ = run(GOOD, "--only", "T-001,T-005")
        self.assertEqual(rc, 0, out)
        rc, out, _ = run(GOOD, "--where", "remote", "--json")
        v = {t["id"]: t["checks"] for t in json.loads(out)["tasks"]}
        self.assertEqual(v["T-004"], "pass")      # remote-only task ran
        self.assertEqual(v["T-001"], "filtered")  # its only check is repo:, filtered out

    def test_unreachable_runner_is_error(self):
        broken = GOOD.replace("- remote: bash -s", "- remote: /nonexistent/runner")
        rc, out, err = run(broken)
        self.assertEqual(rc, 2)
        self.assertIn("ERROR", out)
        self.assertIn("runner 'remote'", err)

    def test_checks_cannot_read_the_batch_script(self):
        content = "## Active\n- [ ] **T-001 stdin is empty**\n  - verify: repo: test -z \"$(cat)\"\n  - verify: repo: true\n"
        rc, out, _ = run(content, "--json")
        self.assertEqual(json.loads(out)["tasks"][0]["checks"], "pass", out)


class LintTest(unittest.TestCase):
    def test_clean(self):
        rc, out, _ = run(GOOD, "--lint")
        self.assertEqual(rc, 0, out)

    def test_problems(self):
        bad = textwrap.dedent("""\
            ## Active
            - [ ] **T-001 a**
              - verify: repo: sudo cat /etc/shadow
              - verify: nowhere: true
              - colour: blue
            - [ ] **T-001 duplicate**
              - blocked-by: T-099
            - [x] **T-002 checked outside done**
            - [ ] **no id**
            """)
        rc, out, _ = run(bad, "--lint")
        self.assertEqual(rc, 2)
        for needle in ("unsafe verify ('sudo')", "no runner for 'nowhere'", "unknown field 'colour'",
                       "duplicate id", "blocked-by unknown T-099", "checked but not in ## Done",
                       "without T-NNN id", "without (YYYY-MM-DD)"):
            self.assertIn(needle, out)

    def test_run_refuses_when_lint_fails(self):
        rc, _, err = run("## Active\n- [ ] **T-001 x**\n  - verify: repo: rm -rf /tmp/x\n")
        self.assertEqual(rc, 2)
        self.assertIn("fix the lint issues", err)


class GuardTest(unittest.TestCase):
    SAFE = [
        "grep -q '^ENABLED=yes' /etc/ufw/ufw.conf",
        "! systemctl is-active --quiet avahi-daemon.socket",
        "systemctl --user is-active shop-web.service",
        "curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:7001/health",
        "test \"$(grep -c ' device:' ~/.ssh/authorized_keys)\" -ge 2",
        "ss -ulnH | grep -q ':5353 ' 2>/dev/null",
        "git log --oneline -1 | grep -q x",
        "git ls-files | grep -q SomeClass",
        "nc -z -G 5 10.8.0.1 22 >/dev/null 2>&1",
        "wget -q -O - http://x | grep -q y",
    ]
    UNSAFE = [
        "sudo ufw status", "rm -f x", "echo hi > file", "echo hi >> /tmp/x", "cat x | tee y",
        "systemctl restart ssh", "systemctl --user stop shop-web", "git push", "git commit -m x",
        "sed -i s/a/b/ f", "curl -X POST http://x", "curl -d a=b http://x", "curl -o out http://x",
        "curl -O http://x/f", "wget http://x/f", "true; reboot", "ufw status",
    ]

    def test_safe(self):
        for c in self.SAFE:
            self.assertIsNone(tc.unsafe_reason(c), c)

    def test_unsafe(self):
        for c in self.UNSAFE:
            self.assertIsNotNone(tc.unsafe_reason(c), c)


class NextIdTest(unittest.TestCase):
    def test_next(self):
        rc, out, _ = run(GOOD, "--next-id")
        self.assertEqual(out.strip(), "T-009")


if __name__ == "__main__":
    unittest.main()
