# claude-skill-restore

[Русский](README.ru.md) · [MIT license](LICENSE)

`skill-restore` is a Claude Code plugin for long sessions. A context compaction replaces the conversation with a
summary; the plugin keeps two things from getting lost in it:

- **What a summary blurs.** Before a compaction it asks the summary to keep five things under their own headings:
  exact commands, long materials, what was done and not checked, what waits on you, and your standing corrections.
- **The skills in use.** After a compaction it lists the skills loaded last, each with the path of its current file,
  and asks the agent to read in full, before its next step, the ones the work in hand uses: those the plan or the
  summary names and those for the kind of work it is about to do.

For example: you load a review skill of 34,000 characters, work for hours, and the session is compacted. Claude Code
brings the skill's text back cut at about 19,900 characters, from the folder it was loaded from - which may hold an
older version of its plugin - or not at all. With the plugin the agent gets the path of the installed version and reads
the whole file before it goes on.

The pair for Codex is [codex-skill-restore](https://github.com/ilkruglov/codex-skill-restore).

## Install

Tested with Claude Code 2.1.348 on Linux under WSL. You need Python 3.12+ on `PATH` as `python3`; the plugin uses the
standard library only. Windows and macOS are not tested.

```bash
claude plugin marketplace add ilkruglov/claude-skill-restore
claude plugin install skill-restore@claude-skill-restore
```

The plugin is named `skill-restore`: Claude Code keeps plugin names that start with `claude-` for Anthropic's own.
Sessions already open get the plugin after `/reload-plugins` or a restart.

## Try it

1. Load a skill in a session, for example with `/<plugin>:<skill>`.
2. Run `/compact`.
3. The summary now has the headings `Exact commands`, `Long materials`, `Done, not checked`, `Waiting on the user` and
   `Standing corrections`, and the context holds a message that starts with `Skills loaded in this session, newest
   first.` Ask the agent which skills it was told to read again.

## What the hooks do

| Hook | What it prints | Where it goes |
|---|---|---|
| `PreCompact` | a request to keep five things under their own headings, `none` where there is nothing | into the instructions for the compaction summary |
| `SessionStart` after a compaction | up to five skills loaded last that still have a file, newest first: the name, the path of the current `SKILL.md`, its size and the day it was last loaded | into the context of the session |

What the summary is asked to keep:

- **Exact commands** that produced results still in use or started what is still running, word for word.
- **Long materials**: texts you pasted, reports of sub-agents, long tool outputs - with the file each is saved in, or a
  phrase that finds it in the transcript.
- **Done, not checked**: what was changed or claimed with no test, command or measurement behind it.
- **Waiting on the user**: open questions, and what you have and have not agreed to.
- **Standing corrections**: what you said about how to work, in your words, with how many times it had to be repeated.

How the list of skills is made:

- The hook reads the session log named in the event and takes the texts Claude Code itself wrote there after a `Skill`
  call or a slash command. A message that only quotes a skill is not a load.
- For a plugin's skill it names the file of the version this project uses, by `installed_plugins.json`: the project's
  own install before yours, a local one before a shared one. Any other skill is named where it was loaded from.
- A skill whose file is gone is left out. The whole output stays under 9,500 UTF-16 units; with very long paths the
  oldest skill gives way.

## Limits

- With your own instructions in `/compact <instructions>` the `PreCompact` hook prints nothing: yours come first.
- The list appears only after a compaction, not on a new or resumed session.
- The hook names files; it does not put their text into the context, and it does not check that the agent read
  them. Which skills the work in hand uses the agent decides itself: a skill the plan names wrongly may be left unread.
- It knows nothing about plans, handoff files or reviews: those belong to the plugins that write them. Several
  plugins may hook the same events - their outputs are added together (checked on 2.1.348).
- [duck-factory](https://github.com/ilkruglov/duck_factory) 0.6.7 and 0.6.8 print the same list themselves, with an
  older request that lets the agent skip a skill it takes for unused. With one of them installed the agent may get both
  requests: update duck-factory to 0.6.9 or later.
- The script only reads files and calls no model. A line of the log or a skill it cannot read it leaves out; on any
  other problem it prints nothing. Not handled: a record of plugins nested hundreds of thousands deep or replaced by
  a named pipe, and output to a full device.

## Remove

```bash
claude plugin uninstall skill-restore@claude-skill-restore
claude plugin marketplace remove claude-skill-restore
```

## Development

```bash
uv run --locked pytest -q
uv run --locked ruff check
uv run --locked ruff format --check
claude plugin validate plugins/skill-restore
claude plugin validate .
```

The tests run the hook as Claude Code does - a subprocess with the event on stdin - on made-up session logs. See
[CLAUDE.md](CLAUDE.md) for the layout and [docs/README.md](docs/README.md) for the other documents.
