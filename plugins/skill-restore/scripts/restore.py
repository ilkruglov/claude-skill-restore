"""Hooks around a compaction of a Claude Code session: keep what a summary loses, and the skills in use.

- PreCompact: what the script prints becomes instructions for the summary. It asks to keep what real sessions went
  back to the transcript for after a compaction. With the user's own instructions for the compaction it prints nothing.
- SessionStart after a compaction: what it prints is added to the context. After a compaction Claude Code brings back
  the text of a skill cut at about 19,900 characters, from the folder it was loaded from - which may hold an older
  version of its plugin - or not at all, and which of these it does cannot be told from the session's log. The hook
  reads the log and lists the skills loaded last with their current files, to read in full, before the next step,
  the ones the work in hand uses.

The script only reads files and never fails the session: a line of the log or a skill it cannot read it leaves out,
and on any other problem it prints nothing.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
from pathlib import Path

# Claude Code moves hook output over 10,000 UTF-16 units to a file and shows only its start.
LIMIT = 9500
MAX_SKILLS = 5  # the skills loaded last, newest first: older ones are likely done with
LOADED = "Base directory for this skill: "  # the first line of a skill's text in a session log of Claude Code
SKILLS_INTRO = (
    "Skills loaded in this session, newest first. After the compaction their text in your context may be missing, cut "
    "short or from an older version than the file below, and a summary that says you read one does not bring its text "
    "back. Before your next step, read in full with Read the file of each skill below that the plan or the summary "
    "names for the work in hand, and of each skill below for the kind of work you are about to do. Reading is not a "
    "new run of the skill: go on from where the work stands, and take paths inside the file as relative to its folder. "
    "Do not call the Skill tool for this: it may answer that the skill is already loaded and give no text."
)
SUMMARY = """In the summary, also keep the following, each under its own heading; write "none" where there is nothing:
- Exact commands: the full command lines that produced results still in use (builds, renders, exports, deploys) \
and that started what is still running, with ids and paths - word for word, not described.
- Long materials: texts the user pasted, reports of sub-agents and long tool outputs the work still needs - \
for each, the file it is saved in, or a phrase that finds it in the transcript.
- Done, not checked: what was changed or claimed with no test, command or measurement behind it, and how far \
any long pass (a reading, a migration, a batch) has got.
- Waiting on the user: open questions, and what the user has and has not agreed to so far.
- Standing corrections: what the user said about how to work, as rules still in force, in the user's words, \
with how many times each had to be repeated.
"""


def units(text: str) -> int:
    """The length as Claude Code counts it: UTF-16 units."""
    return len(text.encode("utf-16-le", errors="replace")) // 2


def moment(stamp: object) -> float:
    """The time of a log line, or 0 when it has none Python can read or turn into a day."""
    try:
        at = datetime.datetime.fromisoformat(stamp).timestamp() if isinstance(stamp, str) and stamp else 0.0
        datetime.date.fromtimestamp(at)  # a time at the edge of the range has no day here; before 1970 on Windows
    except (ValueError, OverflowError, OSError):
        return 0.0
    return at


def loaded_when(at: float) -> str:
    """The day a skill was last loaded and how many calendar days ago it was."""
    today = datetime.date.today()
    day = min(datetime.date.fromtimestamp(at), today)  # a clock ahead of this one is not the future
    days = (today - day).days
    return f"last loaded {day.isoformat()}, " + (
        "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"
    )


def in_cache(folder: Path, cache: Path) -> tuple[str, str, Path] | None:
    """For a skill of a plugin in Claude Code's cache: the market, the plugin and the skill's place inside the version."""
    try:
        parts = folder.relative_to(cache).parts
    except ValueError:
        return None
    return (parts[0], parts[1], Path(*parts[3:])) if len(parts) >= 3 else None


def skill_calls(log: Path, cache: Path) -> list[tuple[str, Path, float]]:
    """The skills loaded in a session of Claude Code, the newest first, one per skill: its name, the folder it was
    loaded from and when. A skill's text is a line of Claude Code's own (isMeta) that starts with LOADED: after a Skill
    call or a slash command; a message that only quotes such a text is not one."""
    names: dict[str, str] = {}
    found: dict[str, tuple[str, Path, float]] = {}
    loaded = LOADED.encode()
    with log.open("rb") as file:
        for raw in file:
            if b'"Skill"' not in raw and loaded not in raw:
                continue  # most lines of a long session: skipped without being parsed
            try:
                line = json.loads(raw)
                content = line["message"]["content"]
                parts = content if isinstance(content, list) else [{"type": "text", "text": content}]
                for part in parts:
                    if not isinstance(part, dict):
                        continue
                    if (
                        part.get("type") == "tool_use"
                        and part.get("name") == "Skill"
                        and isinstance(part.get("id"), str)
                    ):
                        names[part["id"]] = str(part["input"]["skill"])
                    text = part.get("text")
                    if line.get("type") != "user" or line.get("isMeta") is not True or not isinstance(text, str):
                        continue
                    if not text.startswith(LOADED):
                        continue
                    folder = Path(text[len(LOADED) :].split("\n", 1)[0].strip())
                    if not folder.is_absolute():
                        continue  # an empty or cut line: under the folder the hook runs in it would name another file
                    plugin = in_cache(folder, cache)
                    named = f"{plugin[1]}:{plugin[2].name or plugin[1]}" if plugin else folder.name
                    key = f"{plugin[0]}/{plugin[1]}/{plugin[2].as_posix()}" if plugin else str(folder)  # any version
                    found.pop(key, None)  # a later load of the same skill moves it to the end
                    call = line.get("sourceToolUseID")
                    name = names.get(call, "") if isinstance(call, str) else ""
                    found[key] = (name or named, folder, moment(line.get("timestamp")))
            except (ValueError, LookupError, TypeError, AttributeError, RecursionError):
                continue  # a line of another shape: not a call or a skill's text this hook knows
    return list(reversed(found.values()))


def install_for(installs: object, cwd: Path) -> Path | None:
    """The folder of the plugin this project uses: its own install before the user's, and of two for one project the
    local one before the project's - as Claude Code lets the local setting override the project's."""
    best, rank = None, (-1, False)
    for entry in installs if isinstance(installs, list) else []:
        path = entry.get("installPath") if isinstance(entry, dict) else None
        if not isinstance(path, str) or not Path(path).is_absolute():
            continue
        project = entry.get("projectPath")
        if project and not (isinstance(project, str) and cwd.is_relative_to(project)):
            continue  # another project's install
        found = (len(Path(project).parts) if project else 0, entry.get("scope") == "local")
        if found > rank:
            best, rank = Path(path), found
    return best


def current_folder(folder: Path, cache: Path, plugins: dict, cwd: Path) -> Path:
    """Where the skill lives now: a plugin's skill in the version of its plugin this project uses, any other where it
    was."""
    found = in_cache(folder, cache)
    install = install_for(plugins.get(f"{found[1]}@{found[0]}"), cwd) if found else None
    return install / found[2] if found and install else folder


def skills_to_reread(log: Path, cwd: Path) -> str:
    """The skills loaded last, up to MAX_SKILLS that still have a file, each with its current file, the newest first;
    with the intro they stay within LIMIT."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    cache = home / "plugins" / "cache"
    try:
        plugins = json.loads((home / "plugins" / "installed_plugins.json").read_text(encoding="utf-8")).get(
            "plugins", {}
        )
    except (OSError, ValueError, AttributeError, RecursionError):
        plugins = {}
    if not isinstance(plugins, dict):
        plugins = {}
    out = [SKILLS_INTRO]
    for name, folder, at in skill_calls(log, cache):
        path = current_folder(folder, cache, plugins, cwd) / "SKILL.md"
        try:
            if not path.is_file():  # removed, never on this disk, a folder - or a named pipe, which would never end
                continue
            size = len(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):  # no path a file can have, or no right to read it: nothing to read
            continue
        line = f"- {name}: {path} ({size} characters" + (f", {loaded_when(at)})" if at else ")")
        if units("\n".join([*out, line]) + "\n") > LIMIT:
            break  # very long paths: an older skill gives way
        out.append(line)
        if len(out) > MAX_SKILLS:
            break
    return "\n".join(out) + "\n" if len(out) > 1 else ""


def emit(text: str) -> None:
    """UTF-8 whatever the console's encoding: on Windows it may have no Cyrillic, and Claude Code reads UTF-8."""
    try:
        sys.stdout.buffer.write(text.encode("utf-8", errors="replace"))  # a file name may not be UTF-8
        sys.stdout.buffer.flush()
    except BrokenPipeError:  # nobody reads: without this Python fails once more at exit, with code 120
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def main() -> None:
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        kind = event.get("hook_event_name")
        if kind == "PreCompact":
            # The user's own instructions for a compaction come first: do not compete with them.
            if not event.get("custom_instructions"):
                emit(SUMMARY)
        elif kind == "SessionStart" and event.get("source") == "compact":  # only a compaction loses a skill's text
            log = event.get("transcript_path")
            transcript = Path(log) if isinstance(log, str) and log else None
            if transcript and transcript.is_file():
                emit(skills_to_reread(transcript, Path(event["cwd"])))
    except Exception:  # noqa: BLE001 - a reminder must never break a compaction or the start of a session
        return


if __name__ == "__main__":
    main()
