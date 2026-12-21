# The demo GIF

`demo.gif` is the recording in the main README's Usage section. It isn't edited
by hand: [VHS](https://github.com/charmbracelet/vhs) types the commands in
`demo.tape` into a terminal and records it.

## Generate it again

```bash
brew install vhs            # once
vhs docs/misc/demo.tape     # from the repository's root, not from this folder
open -a Safari docs/misc/demo.gif    # watch it
```

This overwrites `demo.gif`. Commit it together with `demo.tape`.

## Change it

Edit `demo.tape`: `Type` types text, `Enter` presses return, `Sleep` waits, and
`Set` changes the size, font and typing speed. Lines between `Hide` and `Show`
run without being recorded. If you change the commands, change them in the main
README's Usage section too.

The demo runs in a temporary folder that it deletes at the end. It never goes
online or touches a real `TASKS.md`.
