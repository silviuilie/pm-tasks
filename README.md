# tasks-md

Project tasks in one `TASKS.md`, with checks that prove whether each task is
done. For people, Claude, other models and agents. Status: early, in
daily use by its author. Published as `pm-tasks`.

- `references/spec.md` — the format (start here)
- `SKILL.md` — Agent Skills entry point (how an agent uses it)
- `scripts/tasks` — the client: check, list, close, drop, reopen, add, import, edit, lint;
  `tasks ui` is a full-screen terminal board
  (`scripts/todo-check` = `tasks check`, old name)
- `assets/TASKS.template.md` — empty file to start a project
- `upstream/` — the Anthropic skill this forks from, unmodified
- `SIMILAR-PROJECTS.md` — how it compares with other task projects

## Usage

Add two tasks, each with a check, then close them on the board:

![Two tasks added with tasks add, then closed in tasks ui](docs/misc/demo.gif)

```bash
tasks add "Push to GitLab" --verify "repo: git branch -r | grep -q gitlab/main"
tasks add "Mirror with GitHub" --verify "repo: git branch -r | grep -q github/main"
tasks ui            # x runs the selected task's check, then closes it; q quits
tasks list --all    # open and done tasks
```

Turn a public GitLab or GitHub issue into a task, with its title and link:

```bash
tasks import https://gitlab.com/mt4321138/tasks/-/work_items/1
tasks import https://github.com/silviuilie/pm-tasks/issues/1
tasks import 1      # in a repository with one GitLab or GitHub remote
```

When you close such a task, `tasks close` also prints `Closes #1`. Put it in the
commit message, and GitLab or GitHub closes the issue when the commit reaches
the default branch.

## Install as a Claude Code plugin

```bash
claude plugin marketplace add https://gitlab.com/mt4321138/tasks.git
claude plugin install pm-tasks@pm-tasks
```

Claude then has the skill and the `tasks` command (also as `pm-tasks`), and is
told at session start when a project has a `TASKS.md`. The plugin only sets up
Claude; to use `tasks` in your own terminal, link or copy `scripts/tasks` into a
folder on your PATH. It needs Python 3 and nothing else.

`.claude-plugin/` has no version on purpose: every commit is an update. The
session-start hook is in `marketplace.json`, not `plugin.json`, so that it
doesn't run when this folder is linked as a skill (below).

## Install from a local folder

With the repository in `~/Projects/AI/tasks-md`:

```bash
ln -s ~/Projects/AI/tasks-md ~/.claude/skills/tasks          # skill, all projects
ln -s ~/Projects/AI/tasks-md/scripts/tasks ~/.local/bin/tasks
ln -s ~/Projects/AI/tasks-md/scripts/todo-check ~/.local/bin/todo-check
```

## Test

```bash
python3 -m unittest discover -s tests
```

## Similar projects

The closest are [taskmd](https://github.com/driangle/taskmd) (one file per task,
a web board, more features) and
[Anthropic's task-management](https://github.com/anthropics/knowledge-work-plugins),
whose format this extends. What we didn't find elsewhere: finished tasks keep
being checked, checks can run on other machines, and checks are meant to be
read-only.

[SIMILAR-PROJECTS.md](SIMILAR-PROJECTS.md) compares it with eight other
projects and says when to pick another one.

## Upstream

Pinned at knowledge-work-plugins `2d6f7e22dd25`. To see what changed upstream:

```bash
curl -s https://raw.githubusercontent.com/anthropics/knowledge-work-plugins/main/productivity/skills/task-management/SKILL.md \
  | diff upstream/task-management.SKILL.md -
```

## License

Apache License 2.0, see `LICENSE`. `SKILL.md` is derived from Anthropic's skill
under the same license; `NOTICE` says what changed.
