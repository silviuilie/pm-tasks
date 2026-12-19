"""The Claude Code plugin files: names agree, commands run, the hook only speaks when it should."""

import json
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def load(name):
    with open(os.path.join(ROOT, ".claude-plugin", name)) as f:
        return json.load(f)


class PluginTest(unittest.TestCase):
    def test_names_agree(self):
        entry, = load("marketplace.json")["plugins"]
        self.assertEqual((entry["name"], entry["source"]), (load("plugin.json")["name"], "./"))
        self.assertNotIn("hooks", load("plugin.json"))       # would also run for a linked skill folder

    def test_commands(self):
        for name in ("tasks", "pm-tasks"):
            r = subprocess.run([os.path.join(ROOT, "bin", name), "list", "--help"], capture_output=True, text=True)
            self.assertIn("usage: tasks list", r.stdout, r.stderr)

    def test_hook(self):
        group, = load("marketplace.json")["plugins"][0]["hooks"]["SessionStart"]
        command = group["hooks"][0]["command"]
        with tempfile.TemporaryDirectory() as d:
            def run():
                r = subprocess.run(["sh", "-c", command], env=dict(os.environ, CLAUDE_PROJECT_DIR=d),
                                   capture_output=True, text=True)
                self.assertEqual((r.returncode, r.stderr), (0, ""))
                return r.stdout
            self.assertEqual(run(), "")
            with open(os.path.join(d, "TASKS.md"), "w") as f:
                f.write("SECRET")
            self.assertIn("pm-tasks:tasks skill", run())
            self.assertNotIn("SECRET", run())                # never the file's own text


if __name__ == "__main__":
    unittest.main()
