# Similar projects

From each project's own documentation, read on 2026-12-19; none of them was
installed. For tasksmd/tasks.md and Anthropic's plugin we also read the source.
"Checks" = how a task is shown to be done.

| Project | Tasks live in | Checks | Also has |
|---|---|---|---|
| **tasks-md** (this) | one `TASKS.md` | `verify:` commands per task, here or on another machine; `tasks check` runs them for all tasks, done ones included | one Python script, no dependencies; terminal board, no web view |
| [taskmd](https://github.com/driangle/taskmd) | one file per task, YAML frontmatter | `verify` commands per task (exit code), plus assertions for an agent to judge; `taskmd verify ID` runs one task's | CLI, web board, dependency graph, MCP server, Claude Code plugins |
| [Backlog.md](https://github.com/MrLesk/Backlog.md) | one file per task | acceptance criteria and Definition of Done as checkboxes; closing with unticked ones needs `--force` | CLI, terminal and web boards; the most widely used of these |
| [tasksmd/tasks.md](https://github.com/tasksmd/tasks.md) | one `TASKS.md` by default, or GitHub issues, Jira | `Verification`, `Acceptance` and `Measurement` fields, with commands for the agent to run; its linter can require `Measurement`, but we found nothing in its tools that runs them | claiming that keeps several agents off the same task, priorities P0-P3, sync with GitHub, Jira and Linear, linter, skills; Node |
| [Anthropic's task-management](https://github.com/anthropics/knowledge-work-plugins) | one `TASKS.md` | none | dashboard; the format this project extends |
| [Cotask](https://github.com/wbopan/cotask) | one `TASKS.md` | acceptance criteria as text | web board that follows running Claude Code sessions; macOS only |
| [ShipSpec](https://github.com/jsegov/shipspec-claude-code-plugin) | `TASKS.json` per feature | an agent checks the acceptance criteria and repeats until they pass | requirements and design documents first, then tasks |
| [chriscalo's Task List](https://chriscalo.github.io/dev-skills/skills/prompt-engineering/tasklist) | one file per task | a list of commands, exit 0 = pass, plus manual checks and sign-offs | a template and a process, no tool |
| [mdproof](https://github.com/runkids/mdproof) | not a task list | runs the shell steps in a Markdown file and checks output and exit code | for tests and runbooks |

## taskmd, the closest

taskmd is the closest, and it does much more. What we didn't find in its
documentation, or in the others', is what this project is for:

- **Finished tasks keep being checked.** `tasks check` compares every task's
  status with reality and reports `DONE-BUT-FAILING` (it broke again) and
  `OPEN-BUT-PASSING` (probably done, nobody closed it).
- **Checks on other machines**, through a runner such as `ssh`, so server
  configuration can be a task too.
- **Checks meant to be read-only**: commands with sudo, writes or restarts are
  refused, so it's reasonable to run them all, often. This is a guard against
  mistakes, not a sandbox.

## tasksmd/tasks.md, the closest in name

Source read at `9370d2e`. The two are easy to mix up: it also uses a `TASKS.md`,
its command is also called `tasks`, and its npm packages are `@tasks-md/...`. The files aren't compatible:
it wants `## P0`-`## P3` headings and deletes finished tasks (git log is the
history), while here they stay in `## Done` and keep being checked. It's built
for agents working through a queue; this is built for knowing whether what was
done still holds.

## Anthropic's task-management, where the format comes from

Source read at `cda82fc` on 2026-12-21. It's part of a productivity plugin for a
person's workday: emails, meetings, promises to people. This is for a project
whose tasks can be checked.

| | Anthropic's task-management | tasks-md |
|---|---|---|
| How it works | instructions; Claude edits the file | a `tasks` command that refuses broken edits |
| Task IDs | none, found by title | `T-NNN`, also used in commits |
| "Done" means | someone said so | its check passes, or a person confirmed it |
| Finished tasks | cleared after about a week | kept, and checked again |
| Blockers | a "Waiting On" section | also `blocked-by`, with a reason |
| Board | in the browser, drag and drop | in the terminal |
| Other tools | chat, email, calendar, Asana, Linear, Jira, GitHub issues | none, on purpose |

It's better at finding tasks in messages and meetings, and it flags overdue tasks
and ones open for 30 days or more; this doesn't.

**Don't edit a tasks-md file in its dashboard.** Saving there rewrites the file
and keeps only titles, the text after them and checkbox sub-items. We ran its
load and save code on this project's `TASKS.md`: every `verify:`, `blocked-by:`
and `notes:` line was gone. It saves by itself after any change.

## When to pick another one

For a web board, a dependency graph, many people, hundreds of tasks, or several
agents taking tasks from one queue: a single file gets long and conflicts in
merges.
