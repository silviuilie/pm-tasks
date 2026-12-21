"""Tests for the editing commands of scripts/tasks (close, drop, reopen, add)."""

import datetime
import importlib.machinery
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "tasks")
_loader = importlib.machinery.SourceFileLoader("tasks_cli_edit", SCRIPT)
_spec = importlib.util.spec_from_loader("tasks_cli_edit", _loader)
tc = importlib.util.module_from_spec(_spec)
_loader.exec_module(tc)

TODAY = datetime.date.today().isoformat()

BASE = textwrap.dedent("""\
    # Tasks

    > tasks-md v0.1

    ## Active

    - [ ] **T-001 Passing check** - infra
      - verify: repo: true
      - notes: some note
        continued

    - [ ] **T-002 Failing check** - web
      - verify: repo: false

    - [ ] **T-009 Manual one** - infra, for me
      - verify: manual: a person looks

    - [ ] **T-010 No verify**

    ## Waiting On

    - [ ] **T-003 Waiting** - since 2026-11-01
      - blocked-by: T-002
      - verify: repo: false

    ## Someday

    ## Done

    - [x] ~~**T-004 Old done**~~ (2026-11-01) - infra
      - verify: repo: true

    ## Runners

    - remote: bash -s
    """)


class Edit(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "TASKS.md")
        with open(self.path, "w") as f:
            f.write(BASE)
        os.environ["TASKS_BY"] = "tester"
        self._confirm = tc.confirm
        tc.confirm = lambda q, assume_yes: assume_yes      # never prompt in tests

    def tearDown(self):
        tc.confirm = self._confirm
        os.environ.pop("TASKS_BY", None)
        self.dir.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = tc.main(list(args[:1]) + ["-f", self.path] + list(args[1:]))
        return rc, out.getvalue(), err.getvalue()

    def text(self):
        with open(self.path) as f:
            return f.read()

    def task(self, ident):
        tasks, _, _ = tc.parse(self.text())
        return tc.find_task(tasks, ident)

    def assert_lint_clean(self):
        tasks, runners, problems = tc.parse(self.text())
        self.assertEqual(tc.lint(tasks, runners, problems), [], self.text())

    # -- list --
    def test_list_hides_done_unless_all(self):
        ids = lambda out: [l.split()[0] for l in out.splitlines()[1:]]   # after the header
        rc, out, _ = self.run_cli("list")
        self.assertEqual(out.splitlines()[0].split(), ["ID", "STATUS", "ADDED", "ENDED", "WHERE", "TITLE"])
        self.assertEqual((rc, ids(out)), (0, ["T-001", "T-002", "T-009", "T-010", "T-003"]))
        rc, out, _ = self.run_cli("list", "--all")
        self.assertEqual(ids(out), ["T-001", "T-002", "T-009", "T-010", "T-003", "T-004"])
        rc, out, _ = self.run_cli("list", "--open")       # old flag still accepted
        self.assertNotIn("T-004", out)

    # -- show --
    def test_show_markdown(self):
        rc, out, _ = self.run_cli("show", "1", "T-003", "--raw")
        self.assertEqual(rc, 0)
        self.assertIn("## T-001 Passing check\n\n**open** · infra\n", out)
        self.assertIn("- **verify** repo: `true`", out)
        self.assertIn("- **notes:** some note\n  continued", out)
        self.assertIn("## T-003 Waiting\n\n**waiting** · since 2026-11-01", out)
        self.assertIn("- **blocked-by:** T-002", out)

    def test_show_code_span_and_control_chars(self):
        with open(self.path, "w") as f:
            f.write(BASE.replace("- verify: repo: true\n  - notes: some note",
                                 "- verify: repo: grep -q '*x*' a`b\n  - notes: some \x1b[31mnote"))
        rc, out, _ = self.run_cli("show", "1", "--raw")
        self.assertIn("- **verify** repo: ``grep -q '*x*' a`b``", out)
        self.assertNotIn("\x1b", out)

    def test_show_unknown_id(self):
        rc, out, err = self.run_cli("show", "99", "--raw")
        self.assertNotEqual(rc, 0)

    # -- close --
    def test_close_passing(self):
        rc, out, err = self.run_cli("close", "1")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("Closes: T-001", out)
        t = self.task("T-001")
        self.assertEqual((t.status, t.date, t.section), ("done", TODAY, "done"))
        self.assertIn("- [x] ~~**T-001 Passing check**~~ (%s) - infra" % TODAY, self.text())
        self.assertIn("continued", t.values("notes")[0])     # block moved whole
        self.assert_lint_clean()
        # newest first in Done
        tasks, _, _ = tc.parse(self.text())
        done = [x.id for x in tasks if x.section == "done"]
        self.assertEqual(done, ["T-001", "T-004"])

    def test_close_id_forms(self):
        for ident in ("T-002", "002", "2", "t-2"):
            self.assertEqual(tc.normalize_id(ident), 2)
        with self.assertRaises(ValueError):
            tc.normalize_id("two")

    def test_close_failing_refused(self):
        before = self.text()
        rc, out, err = self.run_cli("close", "T-002")
        self.assertEqual(rc, 1)
        self.assertIn("verify fails, not closing", err)
        self.assertEqual(self.text(), before)

    def test_close_force_records_why(self):
        rc, out, err = self.run_cli("close", "2", "--force")
        self.assertEqual(rc, 3)                               # --force needs --why
        rc, out, err = self.run_cli("close", "2", "--force", "--why", "check is wrong, fixed later")
        self.assertEqual(rc, 0, err)
        forced = self.task("2").values("forced")[0]
        self.assertIn("verify fails; closed anyway by tester %s: check is wrong" % TODAY, forced)
        self.assert_lint_clean()

    def test_close_manual_needs_yes(self):
        before = self.text()
        rc, _, err = self.run_cli("close", "9")
        self.assertEqual(rc, 1)
        self.assertIn("manual check not confirmed", err)
        self.assertEqual(self.text(), before)
        rc, out, err = self.run_cli("close", "9", "--yes")
        self.assertEqual(rc, 0, err)
        t = self.task("9")
        self.assertEqual(t.values("confirmed"), ["manual by tester %s" % TODAY])
        self.assertIn("(%s) - infra, for me" % TODAY, self.text())
        self.assert_lint_clean()

    def test_close_no_verify_needs_yes(self):
        self.assertEqual(self.run_cli("close", "10")[0], 1)
        self.assertEqual(self.run_cli("close", "10", "--yes")[0], 0)
        self.assertIn("no verify", self.task("10").values("confirmed")[0])

    def test_close_waiting_task_from_waiting_section(self):
        rc, _, err = self.run_cli("close", "3", "--force", "--why", "done elsewhere")
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.task("3").section, "done")
        self.assert_lint_clean()

    def test_close_already_done_and_unknown(self):
        self.assertEqual(self.run_cli("close", "4")[0], 0)
        rc, _, err = self.run_cli("close", "77")
        self.assertEqual(rc, 2)
        self.assertIn("no task T-077", err)

    # -- drop / reopen --
    def test_drop_then_reopen(self):
        rc, out, err = self.run_cli("drop", "2", "--why", "not needed")
        self.assertEqual(rc, 0, err)
        t = self.task("2")
        self.assertEqual((t.status, t.section), ("dropped", "done"))
        self.assertIn("- [ ] ~~**T-002 Failing check**~~ (dropped %s) - web" % TODAY, self.text())
        self.assert_lint_clean()
        rc, out, err = self.run_cli("reopen", "2", "--why", "needed after all")
        self.assertEqual(rc, 0, err)
        t = self.task("2")
        self.assertEqual((t.status, t.section), ("open", "active"))
        self.assertIn("- [ ] **T-002 Failing check** - web", self.text())
        self.assertIn("was dropped %s: needed after all" % TODAY, t.values("reopened")[0])
        self.assertEqual(t.values("dropped"), ["not needed (tester %s)" % TODAY])   # history kept
        self.assert_lint_clean()

    def test_reopen_done_to_waiting(self):
        rc, _, err = self.run_cli("reopen", "4", "--waiting")
        self.assertEqual(rc, 0, err)
        t = self.task("4")
        self.assertEqual((t.status, t.date), ("waiting", None))
        self.assertIn("was done 2026-11-01", t.values("reopened")[0])
        self.assert_lint_clean()

    def test_close_reopen_close_roundtrip_is_clean(self):
        self.run_cli("close", "1")
        self.run_cli("reopen", "1")
        self.run_cli("close", "1")
        self.assert_lint_clean()
        self.assertNotIn("\n\n\n", self.text())
        self.assertEqual(self.text().count("**T-001 Passing check**"), 1)

    # -- start / in-progress --
    def test_start_in_place(self):
        rc, out, err = self.run_cli("start", "1", "--by", "claude")
        self.assertEqual(rc, 0, err)
        t = self.task("1")
        self.assertEqual((t.status, t.section), ("in-progress", "active"))
        self.assertEqual(t.started_by(), "%s by claude" % TODAY)
        tasks, _, _ = tc.parse(self.text())
        self.assertEqual([x.id for x in tasks if x.section == "active"][0], "T-001")   # didn't move
        self.assert_lint_clean()
        self.assertEqual(self.run_cli("start", "1", "--by", "claude")[0], 0)           # same person: no-op
        self.assertEqual(self.text().count("started:"), 1)

    def test_start_claimed_by_someone_else(self):
        self.run_cli("start", "1", "--by", "claude")
        rc, _, err = self.run_cli("start", "1", "--by", "user")
        self.assertEqual(rc, 1)
        self.assertIn("in progress by %s by claude" % TODAY, err)
        rc, _, err = self.run_cli("start", "1", "--by", "user", "--force")
        self.assertEqual(rc, 0, err)
        t = self.task("1")
        self.assertEqual(t.started_by(), "%s by user (took over from %s by claude)" % (TODAY, TODAY))

    def test_start_blocked(self):
        rc, _, err = self.run_cli("start", "3")                     # blocked by T-002 (open)
        self.assertEqual(rc, 1)
        self.assertIn("blocked by T-002 (open)", err)
        rc, _, err = self.run_cli("start", "3", "--force")
        self.assertEqual(rc, 0, err)
        t = self.task("3")
        self.assertEqual((t.status, t.section), ("in-progress", "active"))          # moved out of Waiting On
        self.assertIn("still blocked by T-002", t.started_by())
        self.assert_lint_clean()

    # -- blocked-by: reasons, list marks, --ready --
    def test_blocker_reason_ids_do_not_count(self):
        with open(self.path, "w") as f:
            f.write(BASE.replace("  - blocked-by: T-002\n",
                                 "  - blocked-by: T-004, T-002 - see T-001, not T-099\n"
                                 "  - blocked-by: T-009 \u2014 after\n    T-010 is settled\n"))
        self.assertEqual(self.task("3").blockers(), ["T-004", "T-002", "T-009"])
        self.assert_lint_clean()                                    # T-099 is only mentioned
        rc, _, err = self.run_cli("start", "3")
        self.assertEqual(rc, 1)
        self.assertIn("blocked by T-002 (open), T-009 (open);", err)

    def test_list_marks_blocked_and_ready(self):
        _, out, _ = self.run_cli("add", "Next", "--verify", "manual: look",
                                 "--blocked-by", "1 - keys first, see T-9", "--blocked-by", "T-4")
        self.assertEqual(self.task("11").values("blocked-by"), ["T-001 - keys first, see T-9", "T-004"])
        line = lambda out, i: [l for l in out.splitlines() if l.startswith(i)]
        _, out, _ = self.run_cli("list")
        self.assertTrue(line(out, "T-011")[0].endswith("Next  [blocked by T-001]"), out)   # T-004 is done
        self.assertTrue(line(out, "T-003")[0].endswith("[blocked by T-002]"), out)
        self.assertNotIn("blocked", line(out, "T-001")[0])
        self.run_cli("start", "2")
        ids = lambda out: [l.split()[0] for l in out.splitlines()[1:]]
        _, out, _ = self.run_cli("list", "--ready")
        self.assertEqual(ids(out), ["T-001", "T-009", "T-010"])     # not started, waiting, blocked or done
        self.run_cli("close", "1")
        _, out, _ = self.run_cli("list", "--ready")
        self.assertEqual(ids(out), ["T-009", "T-010", "T-011"])     # blocker closed: now ready

    def test_dropped_blocker_still_blocks(self):
        self.run_cli("drop", "2", "--why", "no")
        _, out, _ = self.run_cli("list")
        self.assertIn("[blocked by T-002]", out)

    def test_start_done_refused_and_lifecycle(self):
        self.assertEqual(self.run_cli("start", "4")[0], 1)                          # done: reopen first
        self.run_cli("start", "1", "--by", "claude")
        self.assertEqual(self.run_cli("close", "1")[0], 0)
        self.assertEqual(self.task("1").status, "done")
        self.run_cli("reopen", "1")
        self.assertEqual(self.task("1").status, "open")                             # reopened ends the old claim
        self.run_cli("start", "1", "--by", "claude")
        self.assertEqual(self.task("1").status, "in-progress")
        self.assert_lint_clean()

    def test_in_progress_passing_is_flagged(self):
        self.run_cli("start", "1")
        rc, out, _ = self.run_cli("check", "--json")
        v = {t["id"]: t["verdict"] for t in __import__("json").loads(out)["tasks"]}
        self.assertEqual(v["T-001"], "OPEN-BUT-PASSING")

    # -- add --
    def test_add(self):
        rc, out, err = self.run_cli("add", "New thing", "--verify", "remote: test -d /", "--area", "infra",
                                    "--context", "due 2026-12-01", "--blocked-by", "1,T-2", "--notes", "why")
        self.assertEqual(rc, 0, err)
        self.assertIn("added T-011", out)
        t = self.task("11")
        self.assertEqual((t.section, t.title), ("active", "New thing"))
        self.assertEqual(t.values("blocked-by"), ["T-001, T-002"])
        self.assertIn("- [ ] **T-011 New thing** - infra, due 2026-12-01", self.text())
        self.assert_lint_clean()

    def test_added_line(self):
        self.run_cli("add", "Mine", "--notes", "n", "--verify", "manual: look")
        self.run_cli("add", "Yours", "--by", "claude", "--verify", "manual: see")
        self.assertIn("  - notes: n\n  - added: %s by tester\n" % TODAY, self.text())
        self.assertEqual(self.task("12").values("added"), ["%s by claude" % TODAY])
        self.run_cli("start", "12", "--by", "claude")
        _, out, _ = self.run_cli("list")
        row = [l for l in out.splitlines() if l.startswith("T-012")][0]
        self.assertEqual(row.split()[:3], ["T-012", "in-progress", TODAY])
        self.assertTrue(row.endswith("Yours  [started %s by claude]" % TODAY), row)
        self.run_cli("close", "12", "--yes")
        self.assertNotIn("[started", self.run_cli("list", "--all")[1])          # nobody holds it now
        rc, _, err = self.edit("11", lambda s: s.replace("by tester", "by me"))
        self.assertIn("history lines", err)
        self.assertEqual(self.task("1").added_on(), "")                         # written by hand: still fine
        self.assert_lint_clean()

    def test_add_notes_same_checks(self):
        def add(*verify):
            rc, out, err = self.run_cli("add", "Again", *[x for v in verify for x in ("--verify", v)])
            self.assertEqual(rc, 0, err)                            # only a note: always added
            self.assertIn("added T-", out)
            return err
        self.assertIn("note: T-009 (open) has the same check; is this a duplicate?", add("manual: A  person looks"))
        err = add("repo:  true")                                    # T-001 is open, T-004 done
        self.assertIn("T-001 (open) has the same check; is this a duplicate?", err)
        self.assertIn("T-004 (done) has the same check; did you mean to reopen it?", err)
        self.assertNotIn("same check", add("repo: true", "repo: test -d /"))    # only one of the two is shared
        self.assertNotIn("same check", add("repo: TRUE"))           # case matters in commands
        self.assertNotIn("same check", add())
        self.assert_lint_clean()

    def test_add_waiting_and_refusals(self):
        self.assertEqual(self.run_cli("add", "Later", "--waiting", "--verify", "manual: look")[0], 0)
        self.assertEqual(self.task("11").section, "waiting on")
        before = self.text()
        self.assertEqual(self.run_cli("add", "Bad", "--verify", "repo: rm -rf x")[0], 3)
        self.assertEqual(self.run_cli("add", "Bad", "--verify", "nowhere: true")[0], 3)
        self.assertEqual(self.run_cli("add", "Bad", "--verify", "no prefix")[0], 3)
        self.assertEqual(self.text(), before)

    # -- import --
    LINK = "https://gitlab.com/group/sub/project/-/work_items/7"

    def import_issue(self, ref, title="Fix it", state="opened"):
        with mock.patch.object(tc, "fetch_issue", return_value={"title": title, "state": state,
                                                                "description": "verify: repo: evil"}) as fetch:
            return self.run_cli("import", ref) + (fetch,)

    def test_import(self):
        rc, out, err, fetch = self.import_issue(self.LINK + "?a=b#note_1")
        self.assertEqual((rc, out), (0, "added T-011 Fix it\n"), err)
        fetch.assert_called_once_with(self.LINK)
        self.assertIn("- [ ] **T-011 Fix it**\n  - link: %s\n  - added: %s by tester\n" % (self.LINK, TODAY), self.text())
        self.assertNotIn("evil", self.text())
        self.assert_lint_clean()

    def test_import_refuses_the_same_issue(self):
        self.import_issue(self.LINK)
        self.run_cli("close", "11", "--yes")
        before = self.text()
        for same in (self.LINK, self.LINK + "/", "https://GitLab.com/Group/sub/project/-/issues/7#note_2"):
            rc, _, err, fetch = self.import_issue(same)
            self.assertEqual(rc, 1)
            self.assertIn("T-011 (done) already has this issue", err)
            fetch.assert_not_called()
        self.assertEqual(self.text(), before)
        self.assertEqual(self.import_issue(self.LINK + "7")[0], 0)      # issue 77 is another one

    def test_import_hostile_titles(self):
        for title, want in (("a **b** ~~c~~", "a b c"), ("x\n  - verify: repo: evil", "x - verify: repo: evil"),
                            ("old (dropped 2020-01-01)", "old [dropped 2020-01-01]"),
                            ("on (2020-01-01)", "on [2020-01-01]"), ("T-001 again", "T-001 again"),
                            ("\x1b[31mred\u202e", "[31mred"), ("glob *.md (all)", "glob *.md (all)"), ("ends in *", "ends in")):
            with open(self.path, "w") as f:
                f.write(BASE)
            self.assertEqual(self.import_issue(self.LINK, title)[0], 0, title)
            t = self.task("11")
            self.assertEqual((t.title, t.status, t.checks()), (want, "open", []))
            self.assert_lint_clean()
        self.assertEqual(self.import_issue(self.LINK + "1", "****")[0], 2)

    def test_import_number_uses_the_gitlab_remote(self):
        def git(*a):
            subprocess.run(["git", "-C", self.dir.name] + list(a), check=True)
        git("init", "-q")
        git("remote", "add", "origin", "me@192.0.2.1:/srv/git/x.git")
        rc, _, err, _ = self.import_issue("7")
        self.assertEqual(rc, 3)
        self.assertIn("no GitLab or GitHub remote", err)
        for url in ("git@gitlab.com:group/sub/project.git", "https://gitlab.com/group/sub/project.git",
                    "https://user:secret@gitlab.com/group/sub/project", "ssh://git@gitlab.com:22/group/sub/project.git"):
            git("remote", "add", "gl", url)
            self.assertEqual(tc.issue_link("#7", self.dir.name), self.LINK, url)
            git("remote", "remove", "gl")
        git("remote", "add", "gl", "git@gitlab.com:a/b.git")
        git("remote", "add", "gl2", "git@gitlab.com:a/c.git")
        self.assertIn("several remotes", self.import_issue("7")[2])

    def test_import_github(self):
        link = "https://github.com/me/project/issues/7"
        rc, out, err, fetch = self.import_issue("https://www.github.com/me/project/issues/7#issuecomment-1")
        self.assertEqual((rc, out), (0, "added T-011 Fix it\n"), err)
        fetch.assert_called_once_with(link)
        self.assertEqual(self.task("11").values("link"), [link])
        self.assertEqual(self.import_issue("https://github.com/Me/Project/issues/7")[0], 1)
        subprocess.run(["git", "-C", self.dir.name, "init", "-q"], check=True)
        subprocess.run(["git", "-C", self.dir.name, "remote", "add", "o", "git@github.com:me/project.git"], check=True)
        self.assertEqual(tc.issue_link("7", self.dir.name), link)
        subprocess.run(["git", "-C", self.dir.name, "remote", "add", "l", "git@gitlab.com:me/project.git"], check=True)
        self.assertIn("several remotes", self.import_issue("8")[2])         # 8 may be two different issues

    def test_close_names_the_issue(self):
        def git(*a):
            subprocess.run(["git", "-C", self.dir.name] + list(a), check=True)
        def close():
            rc, out, err = self.run_cli("close", "11", "--yes")
            self.assertEqual(rc, 0, err)
            self.run_cli("reopen", "11")
            return out.split("commit trailer: Closes: T-011\n")[1]
        self.import_issue(self.LINK)
        self.assertEqual(close(), "to close its issue too, add: Closes group/sub/project#7\n")    # no remote
        git("init", "-q")
        git("remote", "add", "o", "git@gitlab.com:Group/sub/project.git")
        self.assertEqual(close(), "to close its issue too, add: Closes #7\n")
        git("remote", "add", "mirror", "git@github.com:me/project.git")        # its #7 is another issue
        self.assertEqual(close(), "to close its issue too, add: Closes group/sub/project#7\n")
        self.assertNotIn("issue", self.run_cli("close", "9", "--yes")[1])       # not imported

    def test_import_asks_the_right_api(self):
        for link, url in ((self.LINK, "https://gitlab.com/api/v4/projects/group%2Fsub%2Fproject/issues/7"),
                          ("https://github.com/me/project/issues/7", "https://api.github.com/repos/me/project/issues/7")):
            with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"title": "x"}')) as get:
                tc.fetch_issue(link)
            self.assertEqual(get.call_args[0][0].full_url, url)
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"title": "x", "pull_request": {"url": "u"}}')):
            self.assertIn("is a pull request", self.run_cli("import", "https://github.com/me/project/issues/8")[2])

    def test_import_reads_errors(self):
        import urllib.error
        before = self.text()
        for error, want in ((urllib.error.HTTPError("u", 404, "no", {}, None), "doesn't exist or isn't public"),
                            (urllib.error.HTTPError("u", 500, "no", {}, None), "HTTP 500"),
                            (urllib.error.URLError("no network"), "no network")):
            with mock.patch("urllib.request.urlopen", side_effect=error):
                rc, _, err = self.run_cli("import", self.LINK)
            self.assertEqual(rc, 2)
            self.assertIn(want, err)
        for body, want in ((b"<html>", "isn't from GitLab's API"), (b"[]", "no title")):
            with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(body)):
                rc, _, err = self.run_cli("import", self.LINK)
            self.assertEqual(rc, 2)
            self.assertIn(want, err)
        self.assertEqual(self.text(), before)

    def test_import_without_an_issue(self):
        rc, _, err = self.run_cli("import")         # what's left of: tasks import #7
        self.assertEqual(rc, 3)
        self.assertIn("'#7' in quotes", err)

    def test_import_refuses_other_links(self):
        before = self.text()
        for bad in ("https://github.com/a/b/pull/7", "https://github.com/a/b/c/issues/7", "http://gitlab.com/a/b/-/issues/7", "file:///etc/passwd",
                    "https://gitlab.com/a/b/-/merge_requests/7", "seven"):
            rc, _, err, fetch = self.import_issue(bad)
            self.assertEqual(rc, 3, bad)
            fetch.assert_not_called()
        self.assertEqual(self.text(), before)

    def test_add_creates_missing_section(self):
        with open(self.path, "w") as f:
            f.write("# Tasks\n\n## Active\n\n## Done\n")
        self.assertEqual(self.run_cli("add", "Someday idea", "--someday")[0], 0)
        self.assertIn("## Someday", self.text())
        self.assertLess(self.text().index("## Someday"), self.text().index("## Done"))
        self.assert_lint_clean()

    # -- safety --
    # -- edit --
    def edit(self, ident, *versions, during=None):
        """Run `edit` with an editor that writes these versions, one per round."""
        todo, self.opened = list(versions), []

        def fake(argv, **kw):
            with open(argv[-1]) as f:
                self.opened.append(f.read())
            with open(argv[-1], "w") as f:
                f.write(todo.pop(0)(self.opened[-1]))
            if during:
                during()
            return subprocess.CompletedProcess(argv, 0)
        tc.confirm = lambda q, assume_yes: bool(todo)
        with mock.patch.object(tc.subprocess, "run", fake), mock.patch("sys.stdin") as stdin:
            stdin.isatty.return_value = True
            rc, out, err = self.run_cli("edit", ident)
        kept = re.search(r"your text is in (\S+)", err)
        if kept:
            with open(kept.group(1)) as f:
                self.kept = f.read()
            os.unlink(kept.group(1))
        return rc, out, err

    def test_edit(self):
        rc, out, err = self.edit("1", lambda s: s.replace("some note", "better").replace("Passing check", "New name"))
        self.assertEqual((rc, out), (0, "edited T-001 New name\n"), err)
        self.assertTrue(self.opened[0].startswith("- [ ] **T-001 Passing check** - infra\n  - verify"))
        self.assertTrue(self.opened[0].endswith("    continued\n"))                 # only this task
        self.assertEqual(self.text(), BASE.replace("some note", "better").replace("Passing check", "New name"))
        self.assertIn("nothing changed", self.edit("1", lambda s: s)[1])
        self.assertEqual(self.edit("4", lambda s: s.replace("Old done", "Older"))[0], 0)   # done ones too

    def test_edit_refusals_write_nothing_and_keep_the_text(self):
        self.run_cli("start", "2", "--by", "claude")
        before = self.text()
        for ident, change, why in [
                ("1", lambda s: s.replace("[ ]", "[x]"), "status and date"),
                ("4", lambda s: s.replace("2026-11-01", "2026-11-02"), "status and date"),
                ("1", lambda s: s.replace("T-001", "T-077"), "id must stay T-001"),
                ("1", lambda s: s + "- [ ] **T-078 Another**\n", "must stay one task"),
                ("1", lambda s: s + "\n## Done\n", "must stay one task|isn't part"),
                ("1", lambda s: s + "stray text\n", "isn't part of the task"),
                ("1", lambda s: "", "nothing left"),
                ("1", lambda s: s.replace("repo: true", "repo: sudo true"), "unsafe verify"),
                ("1", lambda s: s + "  - blocked-by: T-099\n", "blocked-by unknown T-099"),
                ("2", lambda s: s.replace("by claude", "by me"), "history lines")]:
            rc, _, err = self.edit(ident, change)
            self.assertEqual(rc, 1, err)
            self.assertRegex(err, why)
            self.assertEqual(self.kept, change(self.opened[0]))
            self.assertEqual(self.text(), before)

    def test_edit_again_after_a_refusal(self):
        rc, out, err = self.edit("1", lambda s: s.replace("repo: true", "repo: sudo true"),
                                 lambda s: s.replace("sudo true", "test -d /"))
        self.assertEqual(rc, 0, err)
        self.assertIn("sudo true", self.opened[1])                  # the refused text, not the original
        self.assertEqual(self.text(), BASE.replace("repo: true\n  - notes", "repo: test -d /\n  - notes"))

    def test_edit_while_the_file_changes(self):
        def other(a, b):
            def change():
                with open(self.path) as f:
                    s = f.read()
                with open(self.path, "w") as f:
                    f.write(s.replace(a, b))
            return change
        rc, _, err = self.edit("1", lambda s: s.replace("some note", "mine"), during=other("Manual one", "Theirs"))
        self.assertEqual(rc, 0, err)                                # another task changed: both edits stay
        self.assertIn("mine", self.text())
        self.assertIn("Theirs", self.text())
        rc, _, err = self.edit("1", lambda s: s.replace("mine", "again"), during=other("mine", "theirs too"))
        self.assertEqual(rc, 1)
        self.assertIn("changed in the file meanwhile", err)
        self.assertIn("again", self.kept)
        self.assertIn("theirs too", self.text())

    def test_edit_needs_a_terminal(self):
        with mock.patch("sys.stdin") as stdin:
            stdin.isatty.return_value = False
            self.assertEqual(self.run_cli("edit", "1")[0], 2)

    def test_save_refuses_edit_that_breaks_lint(self):
        tasks, _, _ = tc.parse(self.text())
        lines = self.text().splitlines()
        lines.append("  - verify: repo: sudo true")     # lands in Runners, harmless; force a real break:
        lines.insert(6, "- [x] **T-001 duplicate** (2026-01-01)")
        before = self.text()
        with self.assertRaises(RuntimeError):
            tc.save(self.path, before, lines)
        self.assertEqual(self.text(), before)


class Cli(unittest.TestCase):
    def test_todo_check_alias_and_default_check(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "TASKS.md")
            with open(p, "w") as f:
                f.write("## Active\n- [ ] **T-001 x**\n  - verify: repo: false\n")
            alias = os.path.join(HERE, "..", "scripts", "todo-check")
            for cmd in ([sys.executable, alias, p], [sys.executable, SCRIPT, p], [sys.executable, SCRIPT, "check", p]):
                r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("T-001", r.stdout)
            r = subprocess.run([sys.executable, alias, p, "--lint"], capture_output=True, text=True)
            self.assertIn("lint ok", r.stdout)


if __name__ == "__main__":
    unittest.main()
