# Git

Hooks that git runs in every repository on the machine, not only in this one. There is one:
[hooks/strip-ai-coauthor](hooks/strip-ai-coauthor) takes the `Co-authored-by` trailers that
name an AI tool out of a commit message.

## Install

`python install.py` installs them. On a machine that is already installed, where a plain
install would reset the desktop's state, install them on their own:

```bash
python helper/git_hooks.py
```

That links each hook into `~/.config/git/hooks/` and names it in `~/.gitconfig`:

```ini
[hook "strip-ai-coauthor"]
	command = ~/.config/git/hooks/strip-ai-coauthor
	event = prepare-commit-msg
	event = commit-msg
```

`git hook list --show-scope commit-msg` shows what git will run. It is safe to run again,
and it needs a git that runs hooks named in its configuration; the installer says so if this
one does not.

The hooks are named in the configuration rather than collected in a directory that a global
`core.hooksPath` points at. That setting is one directory for every hook: set globally, it
takes each repository's own `.git/hooks` away, and a repository that sets its own — this
one does, for [its gates](../../CONTRIBUTING.md#the-gate) — never looks at the global one. A
hook the configuration names runs beside whatever the repository has, before it.

## What Counts as an AI Tool

A co-author is an AI tool when the trailer carries either of:

- an address one of the tools signs with — `noreply@anthropic.com`, `copilot@github.com`,
  `cursoragent@cursor.com`; the whole list is at the top of the hook;
- a tool's name on a no-reply address, as in `Windsurf <noreply@windsurf.com>`.

A name alone decides nothing, because Claude, Devin, Cody and Jules are also people:
`Claude Monet <claude@monet.fr>` stays. A tool the hook misses is one line added to either
list in the hook, and nothing has to be installed again — the installed hook is a link to
that file.

Only a trailer is taken out — a line that begins with `Co-authored-by:`. One quoted in the
body of a message stays as long as it is indented. The other co-authors, and every other
trailer, are left as they were.

## When It Runs

On `commit-msg`, which sees the message as it is about to be committed, after an editor.
`git commit --no-verify` skips that event, so the hook is on `prepare-commit-msg` as well,
which nothing skips and which sees the whole of a message given with `-m` or `-F` — how a
tool gives one. What gets past both is a trailer typed into the editor of a `--no-verify`
commit.

It applies to every commit this machine writes, and git writes a commit again when it is
rebased, cherry-picked or amended — so those lose the trailer too, whoever wrote them
first. A commit that is only fetched, merged or pushed is not written again and keeps what
it has.

## Switching It Off

In one repository, where the trailer is wanted:

```bash
git config hook.strip-ai-coauthor.enabled false
```

On the whole machine:

```bash
git config --global --remove-section hook.strip-ai-coauthor
rm ~/.config/git/hooks/strip-ai-coauthor
```
