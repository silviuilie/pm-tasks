# The demo GIF for the README: add two tasks, then close both in `tasks ui`.
#
#   brew install vhs              https://github.com/charmbracelet/vhs
#   vhs docs/misc/demo.tape       from the repository's root; writes docs/misc/demo.gif
#
# Everything happens in a temporary folder: a small git project that has already
# been pushed to two local stand-ins for GitLab and GitHub. So the checks are
# real and pass, nothing goes online, and no real TASKS.md is touched.

Output docs/misc/demo.gif

Require git
Require python3

Set Shell "bash"
Set FontSize 18
Set Width 1200
Set Height 520
Set Padding 20
Set TypingSpeed 45ms

# ---- setup, not recorded ----
Hide
Type@1ms `export PATH="$PWD/bin:$PATH" TASKS_BY=you TEMPLATE="$PWD/assets/TASKS.template.md"`
Enter
Type@1ms `DEMO=$(mktemp -d /tmp/demo.XXXX) && cd "$DEMO" && git init -q --bare gitlab.git && git init -q --bare github.git`
Enter
Type@1ms `git init -q -b main my-project && cd my-project && cp "$TEMPLATE" TASKS.md && git add .`
Enter
Type@1ms `git -c user.name=demo -c user.email=demo commit -qm "First version"`
Enter
Type@1ms `for r in gitlab github; do git remote add $r ../$r.git; git push -q $r main; done`
Enter
Sleep 2s
Type@1ms `clear`
Enter
Sleep 500ms
Show

# ---- add two tasks, each with a check ----
Type `tasks add "Push to GitLab" --verify "repo: git branch -r | grep -q gitlab/main"`
Sleep 300ms
Enter
Sleep 1500ms
Type `tasks add "Mirror with GitHub" --verify "repo: git branch -r | grep -q github/main"`
Sleep 300ms
Enter
Sleep 1500ms

# ---- close both on the board: x runs the task's check, then closes it ----
Type `tasks ui`
Enter
Sleep 3s
Type `x`
Sleep 2500ms
Type `x`
Sleep 3s
Type `q`
Sleep 500ms
Type `tasks list --all`
Enter
Sleep 3s

# ---- clean up, not recorded ----
Hide
Type@1ms `cd / && rm -rf "$DEMO"`
Enter
Sleep 500ms
