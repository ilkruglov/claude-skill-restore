# claude-skill-restore

The repository of `skill-restore`, a Claude Code plugin that keeps a long session usable through a context
compaction. It has no skills of its own: two hooks and one script.

- Before a compaction (`PreCompact`) it asks the summary to keep five things under their own headings: exact
  commands, long materials, what was done and not checked, what waits on the user, the user's standing corrections.
  With the user's own `/compact <instructions>` it prints nothing.
- After a compaction (`SessionStart`, source `compact`) it reads the session log and lists up to five skills loaded
  last, each with the path of its current file - the installed version - so that the agent reads in full, before its
  next step, the ones the work in hand uses: those the plan or the summary names and those for the kind of work it is
  about to do.

The pair for Codex is `codex-skill-restore`, a separate repository.

## Layout

- `plugins/skill-restore/` - the plugin (a plugin's name may not start with `claude-`): `.claude-plugin/plugin.json`,
  `hooks/hooks.json`, `scripts/restore.py` (the only code; standard library, Python 3.12+).
- `.claude-plugin/marketplace.json` - the marketplace `claude-skill-restore` with this one plugin.
- `tests/` - pytest; the hook runs as a subprocess on made-up events and session logs.
- `docs/README.md` - the index of the documents; `docs/decisions.md` - the owner's local decision log, kept out of git
  (`.gitignore`): where it exists, read it before changing what the plugin is named, what it restores or which files
  it knows.

## Run and check

From the repository root, with `uv` installed; each ends without an error:

```bash
uv run --locked pytest -q
uv run --locked ruff check
uv run --locked ruff format --check
claude plugin validate plugins/skill-restore
claude plugin validate .
```

## Limits

- The script only reads files, calls no model and never fails a session: a line of the log or a skill it cannot read
  it leaves out, and on any other problem it prints nothing.
- Its output stays under 9500 UTF-16 units: above 10,000 Claude Code moves a hook's output to a file.
- A fix starts with a test that fails on the bug itself; a test is kept only if it fails without the code it tests.
- The version stands in `plugin.json`, `marketplace.json` and `pyproject.toml`: change all three together.
- Everything in the repository is in English, `README.ru.md` aside.
- Commit, push, release and install only on the owner's command.
