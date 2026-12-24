"""The hooks of skill-restore, run as Claude Code runs them: a subprocess with the event on stdin."""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "skill-restore"
HOOK = PLUGIN / "scripts" / "restore.py"
INTRO = "Skills loaded in this session, newest first."
HEADINGS = ("Exact commands", "Long materials", "Done, not checked", "Waiting on the user", "Standing corrections")


def run_hook(
    raw: str | None = None, home: Path | None = None, workdir: Path | None = None, **fields: object
) -> subprocess.CompletedProcess[bytes]:
    """The hook on an event: by default the start of a session after a compaction."""
    event = {"cwd": str(ROOT), "hook_event_name": "SessionStart", "source": "compact", **fields}
    env = {**os.environ, **({"CLAUDE_CONFIG_DIR": str(home)} if home else {})}
    stdin = (json.dumps(event) if raw is None else raw).encode()
    done = subprocess.run(
        [sys.executable, "-I", str(HOOK)],
        input=stdin,
        capture_output=True,
        env=env,
        cwd=workdir,
        timeout=20,
        check=False,
    )
    assert (done.returncode, done.stderr) == (0, b""), done  # a hook that fails is not a hook that keeps quiet
    return done


def before_compaction(instructions: str | None = None, trigger: str = "auto") -> str:
    done = run_hook(hook_event_name="PreCompact", trigger=trigger, custom_instructions=instructions)
    return done.stdout.decode("utf-8")


def after_compaction(cwd: Path, home: Path, session: Path, source: str = "compact", raw: bool = False) -> str:
    out = run_hook(home=home, cwd=str(cwd), source=source, transcript_path=str(session)).stdout.decode("utf-8")
    return out if raw else " ".join(out.split())


def skill_session(tmp_path: Path, calls: list[tuple[str, Path, float]], file: str = "session.jsonl") -> Path:
    """A session log of Claude Code with these skill calls: name, the folder it was loaded from, the time of the call."""
    lines = []
    for n, (name, folder, at) in enumerate(calls):
        stamp = datetime.datetime.fromtimestamp(at, datetime.UTC).isoformat().replace("+00:00", "Z")
        use = {"type": "tool_use", "id": f"toolu_{n}", "name": "Skill", "input": {"skill": name}}
        lines.append({"type": "assistant", "timestamp": stamp, "message": {"role": "assistant", "content": [use]}})
        text = f"Base directory for this skill: {folder}\n\n# {name}\n\nThe rules."
        meta = {"role": "user", "content": [{"type": "text", "text": text}]}
        lines.append(
            {"type": "user", "isMeta": True, "sourceToolUseID": f"toolu_{n}", "timestamp": stamp, "message": meta}
        )
    path = tmp_path / file
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


def installed(home: Path, plugins: dict[str, Path]) -> None:
    """Claude Code's record of the installed plugins: plugin@market -> its folder in the cache."""
    record = {
        "version": 2,
        "plugins": {key: [{"scope": "user", "installPath": str(path)}] for key, path in plugins.items()},
    }
    (home / "plugins").mkdir(parents=True, exist_ok=True)
    (home / "plugins" / "installed_plugins.json").write_text(json.dumps(record), encoding="utf-8")


def skill_file(folder: Path, chars: int) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text("x" * chars, encoding="utf-8")
    return folder


def listed(name: str, folder: Path) -> str:
    """How the hook lists a skill after a compaction, up to the size and the date."""
    return f"- {name}: {folder / 'SKILL.md'} ("


def loaded_by_hand(folder: Path, **line: object) -> dict:
    """A line of the log with a skill's text that no Skill call asked for: a slash command, or a message."""
    text = f"Base directory for this skill: {folder}\n\nThe rules."
    return {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}, **line}


def units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def long_folder(root: Path, length: int) -> Path:
    """A folder under `root` whose path has `length` characters, in parts of at most 200."""
    parts, left = [], length - len(str(root))
    while left > 201:
        take = 200 if left >= 203 else 199  # the last part keeps at least one character
        parts.append("p" * take)
        left -= take + 1
    assert left >= 2, root
    return root.joinpath(*parts, "q" * (left - 1))


# --- before a compaction -------------------------------------------------------------------------


def test_before_a_compaction_the_hook_asks_the_summary_to_keep_what_gets_lost() -> None:
    for trigger in ("auto", "manual"):
        asked = before_compaction(trigger=trigger)
        for heading in HEADINGS:
            assert f"- {heading}: " in asked, heading
        assert "each under its own heading" in asked and 'write "none" where there is nothing' in asked
        assert units(asked) < 9500


def test_before_a_compaction_the_hook_yields_to_the_users_own_instructions() -> None:
    assert before_compaction("keep only the test results", trigger="manual") == ""
    assert "Exact commands" in before_compaction("")  # an empty string is no instruction


def test_before_a_compaction_the_hook_names_no_file_of_the_project(tmp_path: Path) -> None:
    # Plans, handoff files and reviews belong to the plugins that write them: this one knows none of their formats.
    plan = tmp_path / "docs" / "plans" / "export.md"
    plan.parent.mkdir(parents=True)
    plan.write_text("# export\n\nStatus: active\n", encoding="utf-8")
    done = run_hook(hook_event_name="PreCompact", trigger="auto", cwd=str(tmp_path))
    assert "export.md" not in done.stdout.decode("utf-8") and "Exact commands" in done.stdout.decode("utf-8")


# --- after a compaction --------------------------------------------------------------------------


def test_after_a_compaction_the_hook_lists_the_skills_loaded_last_with_their_current_files(tmp_path: Path) -> None:
    # 15.12.2026: after a compaction Claude Code brings back the text of skills from the folder they were loaded from,
    # cut at about 19,900 characters, from an older version of the plugin, or not at all: of 219 compactions in 34
    # logs, which ones come back could not be told from the log. So the hook lists them, each with its current file.
    home, cache = tmp_path / "claude", tmp_path / "claude" / "plugins" / "cache" / "market"
    old = skill_file(cache / "tools" / "0.1.0" / "skills" / "review", 9000)
    new = skill_file(cache / "tools" / "0.2.0" / "skills" / "review", 9000)
    short = skill_file(cache / "tools" / "0.2.0" / "skills" / "docs", 7000)
    own = skill_file(home / "skills" / "notes", 3000)
    installed(home, {"tools@market": cache / "tools" / "0.2.0"})
    now = time.time()
    calls = [("tools:review", old, now - 3 * 86400), ("tools:docs", short, now - 7000), ("my-notes", own, now - 3600)]
    session = skill_session(tmp_path, calls)
    shown = after_compaction(tmp_path, home, session)
    assert f"{listed('tools:review', new)}9000 characters, last loaded " in shown  # the installed version
    assert str(old) not in shown
    assert listed("tools:docs", short) in shown and f"{listed('my-notes', own)}3000 characters, last loaded" in shown
    assert shown.index("- my-notes:") < shown.index("- tools:docs:") < shown.index("- tools:review:")  # newest first
    day = datetime.date.fromtimestamp(now - 3 * 86400)
    days = (datetime.date.today() - day).days
    assert f"9000 characters, last loaded {day.isoformat()}, {days} days ago)" in shown
    for words in (
        INTRO,
        "may be missing, cut short or from an older version than the file below",
        "a summary that says you read one does not bring its text back",
        (
            "Before your next step, read in full with Read the file of each skill below that the plan or the summary "
            "names for the work in hand, and of each skill below for the kind of work you are about to do"
        ),
        "Reading is not a new run of the skill: go on from where the work stands",
        "Do not call the Skill tool for this",
    ):
        assert words in shown, words
    # The request offers no way out like "skip a skill this work no longer uses": an agent filed a skill under it and
    # left it unread. Only the request is checked: a path below it may hold any word.
    assert "skip" not in shown[: shown.index("- my-notes:")].lower()
    for source in ("startup", "resume", "clear"):  # only a compaction loses the text of a skill
        assert after_compaction(tmp_path, home, session, source=source) == "", source


def test_the_hook_names_the_newest_five_skills_that_still_have_a_file(tmp_path: Path) -> None:
    home, cache = tmp_path / "claude", tmp_path / "claude" / "plugins" / "cache" / "market"
    installed(home, {"tools@market": cache / "tools" / "0.1.0"})
    now = time.time()
    folders = [skill_file(cache / "tools" / "0.1.0" / "skills" / f"s{n}", 20000) for n in range(7)]
    session = skill_session(tmp_path, [(f"tools:s{n}", f, now - 600 + n) for n, f in enumerate(folders)])
    shown = after_compaction(tmp_path, home, session)
    assert all(str(f / "SKILL.md") in shown for f in folders[2:]) and not any(
        str(f / "SKILL.md") in shown for f in folders[:2]
    )
    lost = skill_session(  # a skill whose file is gone does not take one of the five places
        tmp_path,
        [*((f"tools:s{n}", f, now - 600 + n) for n, f in enumerate(folders)), ("gone", tmp_path / "gone", now)],
        "lost.jsonl",
    )
    shown = after_compaction(tmp_path, home, lost)
    assert all(str(f / "SKILL.md") in shown for f in folders[2:]) and str(folders[1] / "SKILL.md") not in shown
    again = skill_session(  # loaded long ago and once more now: it comes first and keeps its place among the five
        tmp_path,
        [
            ("tools:s0", folders[0], now - 3 * 86400),
            *((f"tools:s{n}", f, now - 600 + n) for n, f in enumerate(folders[1:6], 1)),
            ("tools:s0", folders[0], now),
        ],
        "again.jsonl",
    )
    shown = after_compaction(tmp_path, home, again)
    assert shown.index(str(folders[0])) < shown.index(str(folders[5])) and str(folders[1]) not in shown
    today = datetime.date.today().isoformat()
    assert f"{folders[0] / 'SKILL.md'} (20000 characters, last loaded {today}, today)" in shown  # the day of the last
    twice = skill_session(
        tmp_path, [("tools:s0", folders[0], now - 900), ("tools:s0", folders[0], now - 100)], "twice.jsonl"
    )
    assert after_compaction(tmp_path, home, twice).count(str(folders[0] / "SKILL.md")) == 1  # one line a skill
    gone = skill_session(tmp_path, [("tools:s9", cache / "tools" / "0.1.0" / "skills" / "s9", now)], "gone.jsonl")
    # a skill whose file is gone - an old personal skill, a removed plugin: nothing newer to read, no line, no intro
    assert after_compaction(tmp_path, home, gone) == ""


def test_the_hook_keeps_quiet_without_a_claude_log_it_can_read(tmp_path: Path) -> None:
    home = tmp_path / "claude"
    other = tmp_path / "rollout.jsonl"  # a log of another shape: no skills loaded by Claude Code in it
    other.write_text(json.dumps({"type": "session_meta", "payload": {"cwd": str(tmp_path)}}) + "\n", encoding="utf-8")
    assert after_compaction(tmp_path, home, other) == ""
    assert after_compaction(tmp_path, home, tmp_path / "missing.jsonl") == ""
    assert run_hook(home=home).stdout == b""  # no transcript_path in the event
    folder = skill_file(tmp_path / "skills" / "notes", 100)
    session = skill_session(tmp_path, [("notes", folder, time.time())])
    assert listed("notes", folder) in after_compaction(tmp_path, home, session)  # no record of plugins: still listed
    session.chmod(0)
    if not os.access(session, os.R_OK):  # root reads it all the same
        assert run_hook(home=home, cwd=str(tmp_path), transcript_path=str(session)).stdout == b""


def test_a_broken_log_leaves_the_rest_and_only_a_loaded_skill_counts(tmp_path: Path) -> None:
    # Review of 15.12.2026: one line Python could not take apart - a time in another form, a message as a string, a
    # line that is a list - wiped the whole list; and a message that only quoted a skill's text counted as a call.
    home, cache = tmp_path / "claude", tmp_path / "claude" / "plugins" / "cache" / "market"
    long = skill_file(cache / "tools" / "0.1.0" / "skills" / "grill", 22000)
    quoted = skill_file(cache / "tools" / "0.1.0" / "skills" / "review", 22000)
    typed = skill_file(cache / "tools" / "0.1.0" / "skills" / "docs", 22000)
    dated = skill_file(cache / "tools" / "0.1.0" / "skills" / "dated", 22000)
    far = skill_file(cache / "tools" / "0.1.0" / "skills" / "far", 22000)
    installed(home, {"tools@market": cache / "tools" / "0.1.0"})
    session = skill_session(tmp_path, [("tools:grill", long, time.time())])
    loaded = f"Base directory for this skill: {long}"
    broken = [
        loaded_by_hand(long, isMeta=True, timestamp="yesterday"),
        loaded_by_hand(long, isMeta=True, timestamp=5),
        {"type": "user", "isMeta": True, "message": loaded},
        {"type": "user", "isMeta": True, "message": {"content": [loaded]}},
        ["Skill", loaded],
        loaded_by_hand(quoted),  # the user pasted the text of a skill to talk about it: no isMeta
        loaded_by_hand(dated, isMeta=True, timestamp="yesterday"),  # loaded all the same, with no day
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "x"}}]}},
        loaded_by_hand(typed, isMeta=True, timestamp="2026-12-15T00:00:00Z"),  # /tools:docs typed by the user
        loaded_by_hand(far, isMeta=True, timestamp="9999-12-31T23:59:59-23:59"),  # no date in any zone
        loaded_by_hand(Path("bad\u0000path"), isMeta=True),  # a path no file can have
    ]
    with session.open("a", encoding="utf-8") as file:
        file.write("not json\n" + "".join(json.dumps(line) + "\n" for line in broken))
    shown = after_compaction(tmp_path, home, session)
    assert listed("tools:grill", long) in shown
    assert str(quoted) not in shown and listed("tools:docs", typed) in shown and "- x:" not in shown  # a call, no id
    assert (
        f"{listed('tools:dated', dated)}22000 characters)" in shown
        and f"{listed('tools:far', far)}22000 characters)" in shown
    )


def test_the_hook_finds_the_installed_version_wherever_the_plugin_and_its_skill_lie(tmp_path: Path) -> None:
    # Review of 15.12.2026: the hook took the first install of a plugin, of whatever project; knew only
    # skills/<name>; and took the first folder named cache in the path for the plugins' one.
    home = tmp_path / "cache" / "claude"  # a folder named cache above the plugins' one
    cache = home / "plugins" / "cache" / "market"
    old, new, newest = cache / "tools" / "0.1.0", cache / "tools" / "0.2.0", cache / "tools" / "0.3.0"
    for root in (old, new, newest):
        for folder in (root / "skills" / "grill", root / "extra" / "notes", root):
            skill_file(folder, 9000)
    calls = [
        (f"tools:{n}", old / s, time.time() - 60) for n, s in (("grill", "skills/grill"), ("notes", "extra/notes"))
    ]
    session = skill_session(tmp_path, [*calls, ("tools:tools", old, time.time() - 30)])

    def record(*installs: dict) -> None:
        (home / "plugins" / "installed_plugins.json").write_text(
            json.dumps({"version": 2, "plugins": {"tools@market": list(installs)}}), encoding="utf-8"
        )

    elsewhere = {"scope": "local", "projectPath": str(tmp_path.parent / "other"), "installPath": str(new)}
    record(elsewhere, {"scope": "user", "installPath": str(old)})
    assert "0.2.0" not in after_compaction(tmp_path, home, session)  # another project's install is not this one
    record(
        {"scope": "user", "installPath": str(old)},
        {"scope": "local", "projectPath": str(tmp_path), "installPath": str(new)},
    )
    shown = after_compaction(tmp_path, home, session)  # this project's own install comes before the user's
    for name, path in (("grill", new / "skills" / "grill"), ("notes", new / "extra" / "notes"), ("tools", new)):
        assert listed(f"tools:{name}", path) in shown, path
    record(
        {"scope": "local", "projectPath": str(tmp_path.parent), "installPath": str(new)},
        {"scope": "local", "projectPath": str(tmp_path), "installPath": str(newest)},
    )
    assert listed("tools:grill", newest / "skills" / "grill") in after_compaction(tmp_path, home, session)  # deepest
    record({"scope": "user", "installPath": str(new)})
    both = skill_session(tmp_path, [("tools:grill", new / "skills" / "grill", time.time())], "both.jsonl")
    with both.open("a", encoding="utf-8") as file:  # the same skill loaded from two versions is one skill
        file.write(json.dumps(loaded_by_hand(old / "skills" / "grill", isMeta=True)) + "\n")
    assert after_compaction(tmp_path, home, both).count(str(new / "skills" / "grill" / "SKILL.md")) == 1
    shaped = skill_file(tmp_path / "work" / "cache" / "market" / "tools" / "0.1.0" / "skills" / "x", 22000)
    alike = skill_session(tmp_path, [("x", shaped, time.time())], "alike.jsonl")  # a project's skill, not a plugin's
    assert listed("x", shaped) in after_compaction(tmp_path, home, alike)
    (home / "plugins" / "installed_plugins.json").write_text("[1, 2]", encoding="utf-8")  # a record of another shape
    assert listed("tools:grill", old / "skills" / "grill") in after_compaction(tmp_path, home, session)


def test_a_local_install_comes_before_the_projects_whatever_their_order(tmp_path: Path) -> None:
    # Review of 16.12.2026: with both for one project the first record won. Claude Code lets the local setting
    # override the project's, and the project's the user's (its docs, "Choose an install scope").
    home = tmp_path / "claude"
    cache = home / "plugins" / "cache" / "market"
    user, shared, mine = cache / "tools" / "0.1.0", cache / "tools" / "0.2.0", cache / "tools" / "0.3.0"
    for root in (user, shared, mine):
        skill_file(root / "skills" / "grill", 9000)
    session = skill_session(tmp_path, [("tools:grill", user / "skills" / "grill", time.time())])
    records = [
        {"scope": "user", "installPath": str(user)},
        {"scope": "project", "projectPath": str(tmp_path), "installPath": str(shared)},
        {"scope": "local", "projectPath": str(tmp_path), "installPath": str(mine)},
    ]
    for order in (records, records[::-1], [records[1], records[2], records[0]]):
        (home / "plugins" / "installed_plugins.json").write_text(
            json.dumps({"version": 2, "plugins": {"tools@market": order}}), encoding="utf-8"
        )
        assert listed("tools:grill", mine / "skills" / "grill") in after_compaction(tmp_path, home, session), order


def test_a_record_with_no_whole_path_names_no_file_of_the_project(tmp_path: Path) -> None:
    # Review of 16.12.2026: an empty folder in the log, or an empty installPath, became a path under the folder the
    # hook runs in - and "- : SKILL.md" was listed when the project had such a file.
    home, cache = tmp_path / "claude", tmp_path / "claude" / "plugins" / "cache" / "market"
    project = tmp_path / "project"
    skill_file(project, 10)  # a SKILL.md at the root of the project
    skill_file(project / "skills" / "grill", 10)
    good = skill_file(cache / "tools" / "0.1.0" / "skills" / "grill", 9000)
    session = skill_session(tmp_path, [("tools:grill", good, time.time())])
    with session.open("a", encoding="utf-8") as file:
        for folder in ("", " ", ".", "skills/grill"):
            file.write(json.dumps(loaded_by_hand(Path(folder), isMeta=True) | {"n": folder}) + "\n")
    (home / "plugins" / "installed_plugins.json").write_text(
        json.dumps(
            {
                "version": 2,
                "plugins": {
                    "tools@market": [
                        {"scope": "local", "projectPath": str(project), "installPath": ""},
                        {"scope": "local", "projectPath": str(project), "installPath": "tools"},
                        {"scope": "user", "installPath": str(cache / "tools" / "0.1.0")},
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    out = run_hook(home=home, workdir=project, cwd=str(project), transcript_path=str(session)).stdout.decode("utf-8")
    assert [line for line in out.splitlines() if line.startswith("- ")] == [
        f"{listed('tools:grill', good)}9000 characters, last loaded {datetime.date.today().isoformat()}, today)"
    ]


def test_what_the_hook_cannot_read_costs_only_itself(tmp_path: Path) -> None:
    # Review of 16.12.2026: a SKILL.md that is a named pipe held the hook until its time limit, and a line of the log
    # nested 200,000 deep, or such a record of the plugins, took the whole list with it.
    home = tmp_path / "claude"
    good = skill_file(tmp_path / "skills" / "notes", 100)
    pipe = tmp_path / "skills" / "pipe"
    pipe.mkdir()
    if hasattr(os, "mkfifo"):
        os.mkfifo(pipe / "SKILL.md")
    folder = skill_file(tmp_path / "skills" / "folder" / "SKILL.md", 1).parent  # SKILL.md is a folder
    now = time.time()
    session = skill_session(tmp_path, [("notes", good, now - 3), ("pipe", pipe, now - 2), ("folder", folder, now - 1)])
    deep = "[" * 200_000 + '"Skill"' + "]" * 200_000
    with session.open("a", encoding="utf-8") as file:
        file.write(deep + "\n")
    for record in (deep, "{}"):
        (home / "plugins").mkdir(parents=True, exist_ok=True)
        (home / "plugins" / "installed_plugins.json").write_text(record, encoding="utf-8")
        out = after_compaction(tmp_path, home, session, raw=True)
        assert [line.split(":")[0] for line in out.splitlines() if line.startswith("- ")] == ["- notes"], record[:9]


def test_the_list_stays_under_the_limit_and_the_oldest_skill_gives_way(tmp_path: Path) -> None:
    # Above 10,000 UTF-16 units Claude Code moves a hook's output to a file and shows only its start.
    home, now = tmp_path / "claude", time.time()
    far = [skill_file(long_folder(tmp_path / f"s{n}", 2400), 20000) for n in range(5)]
    session = skill_session(tmp_path, [(f"far{n}", f, now - 60 + n) for n, f in enumerate(far)])
    out = after_compaction(tmp_path, home, session, raw=True)
    assert units(out) <= 9500 and out.startswith(INTRO)
    assert all(str(f / "SKILL.md") in out for f in far[2:])  # the newest three fit
    assert not any(str(f / "SKILL.md") in out for f in far[:2])  # the older ones give way
    # Claude Code counts UTF-16 units: a character outside the BMP is two. Five such paths fit by characters, not by units.
    wide = [
        skill_file(long_folder(tmp_path.joinpath(f"w{n}", *["\U0001f600" * 63] * 11), 1650), 20000) for n in range(5)
    ]
    log = skill_session(tmp_path, [(f"wide{n}", f, now - 60 + n) for n, f in enumerate(wide)], "wide.jsonl")
    out = after_compaction(tmp_path, home, log, raw=True)
    head, line = out.splitlines()[:2]
    assert len(head) + 5 * (len(line) + 1) < 9500 < units(head) + 4 * (units(line) + 1)  # five by characters
    assert units(out) <= 9500 and [str(f / "SKILL.md") in out for f in wide] == [False, False, True, True, True]


# --- whatever the event --------------------------------------------------------------------------


def test_the_hook_is_silent_on_other_events_and_survives_bad_input(tmp_path: Path) -> None:
    folder = skill_file(tmp_path / "skills" / "notes", 100)
    session = skill_session(tmp_path, [("notes", folder, time.time())])
    assert run_hook(home=tmp_path, transcript_path=str(session)).stdout != b""
    for event in ("Stop", "PostCompact", "UserPromptSubmit"):
        assert run_hook(home=tmp_path, hook_event_name=event, transcript_path=str(session)).stdout == b"", event
    for bad in ("", "not json", "[]", '{"cwd": 5}', '{"hook_event_name": "SessionStart", "source": "compact"}'):
        assert run_hook(bad).stdout == b"", bad


def test_the_hook_speaks_utf_8_whatever_the_console_encoding(tmp_path: Path) -> None:
    home = tmp_path / "claude"
    folder = skill_file(
        tmp_path / "\u043d\u0430\u0432\u044b\u043a\u0438" / "\u0437\u0430\u043c\u0435\u0442\u043a\u0438", 10
    )
    # the event itself carries Cyrillic too - the name of the log - so reading stdin as the console would breaks it
    session = skill_session(tmp_path, [("notes", folder, time.time())], "\u0441\u0435\u0441\u0441\u0438\u044f.jsonl")
    event = {
        "cwd": str(tmp_path),
        "hook_event_name": "SessionStart",
        "source": "compact",
        "transcript_path": str(session),
    }
    # A Windows console: stdin and stdout in cp1252, which has no Cyrillic.
    console = (
        "import io, runpy, sys; "
        "sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding='cp1252', errors='replace'); "
        "sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='cp1252'); "
        f"runpy.run_path({str(HOOK)!r}, run_name='__main__')"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", console],
        input=json.dumps(event, ensure_ascii=False).encode(),
        capture_output=True,
        env={**os.environ, "CLAUDE_CONFIG_DIR": str(home)},
        timeout=20,
        check=False,
    )
    assert (done.returncode, done.stderr) == (0, b"") and str(folder / "SKILL.md") in done.stdout.decode("utf-8")


def test_the_hook_ends_quietly_when_nobody_reads_its_output() -> None:
    # Review of 16.12.2026: with the reading end closed Python failed once more at exit: code 120 and a traceback.
    hook = subprocess.Popen(
        [sys.executable, "-I", str(HOOK)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    assert hook.stdin and hook.stdout and hook.stderr
    hook.stdout.close()  # before the hook has anything to print: it still waits for the event
    hook.stdin.write(json.dumps({"hook_event_name": "PreCompact"}).encode())
    hook.stdin.close()
    assert (hook.wait(timeout=20), hook.stderr.read()) == (0, b"")
    hook.stderr.close()


# --- the plugin ----------------------------------------------------------------------------------


def test_the_hooks_are_registered_and_the_versions_agree() -> None:
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    assert set(hooks) == {"PreCompact", "SessionStart"}
    assert [group.get("matcher") for group in hooks["PreCompact"]] == [None]  # manual and automatic alike
    assert [group.get("matcher") for group in hooks["SessionStart"]] == ["compact"]  # a resume keeps its history
    command = {"type": "command", "command": 'python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/restore.py"'}
    # after a compaction the hook reads the whole log: 1.7 GB took it 3 seconds, on a busy machine up to 10
    for event, seconds in (("PreCompact", 10), ("SessionStart", 60)):
        assert hooks[event][0]["hooks"] == [{**command, "timeout": seconds}]
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    # Claude Code refuses a third party's plugin whose name starts with "claude-"; a marketplace may carry it.
    entry = next(plugin for plugin in market["plugins"] if plugin["name"] == "skill-restore")
    assert manifest["name"] == "skill-restore" and entry["source"] == "./plugins/skill-restore"
    assert market["name"] == "claude-skill-restore"
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{manifest["version"]}"' in project and entry["version"] == manifest["version"]
