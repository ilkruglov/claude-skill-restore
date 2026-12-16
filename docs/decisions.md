# Decisions

- 2026-12-16. The plugin is named `skill-restore`; the repository and the marketplace are `claude-skill-restore`, the
  pair of `codex-skill-restore`. `claude plugin validate` refuses a third party's plugin whose name starts with
  `claude-`; a marketplace may carry it. It installs as `skill-restore@claude-skill-restore`. Plan:
  `claude-skill-restore.md` in duck-factory's `docs/plans/`.
- 2026-12-16. The plugin restores skills and steers the summary, and does not restore pictures or keep a journal of
  decisions. In Codex both were built and measured the same day: with and without the journal the agent's first
  answers after two compactions were equally right (45 of 45) at twice the time, and with and without pinned pictures
  the choices on real frames were equally right (12 of 12) at twice the input - the agent reopened the reference by
  itself. In Claude Code the summary can be read and steered by a hook, which Codex's cannot.
- 2026-12-16. The plugin names no plan, handoff file or review. Their formats belong to the plugins that write them
  (duck-factory), and several plugins' hooks on one event add up, so each plugin restores its own.
