"""Tests for the voice per conversation in Claude Code: /wilga:on and off, the hooks, the gate on
the `wilga_say` MCP tool and the MCP server itself.

Hooks and commands run as Claude Code runs them, from hooks.json and the command files; a thread
plays the receiver, so nothing plays and no server is needed.
"""

import json
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from test_wilga_receive import serve_unix
from test_wilga_say import say

PLUGIN = Path(__file__).parent.parent / "plugin"
SCRIPT = PLUGIN / "scripts" / "wilga-say"

SESSION = "0d3c5a52-1f43-4c1f-9b8e-2f1c7a3e9b10"
HOOKS = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]


@pytest.fixture
def home():
    folder = Path(tempfile.mkdtemp(prefix="wl", dir="/tmp"))
    wilga = folder / "w"
    wilga.mkdir(mode=0o700)
    yield wilga
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def receiver(home):
    """A stand-in receiver at ~/.wilga/play.sock: the frames it got; it answers `status`."""
    frames = Frames()
    answer = lambda: frames.answer or {"status": frames.status}  # noqa: E731
    server = serve_unix(home / "play.sock", frames, answer)
    yield frames
    server.close()


class Frames(list):
    status = "queued"
    answer = None  # a whole answer instead of `status`

    def wait(self, count, seconds=5):
        deadline = time.monotonic() + seconds
        while len(self) < count and time.monotonic() < deadline:
            time.sleep(0.05)
        return list(self)


def environment(home, **extra):
    folder = home.parent
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(folder),
        "WILGA_HOME": str(home),
        "XDG_STATE_HOME": str(folder / "state"),
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN),
        **extra,
    }


def hook(home, name, payload, matcher=None, **env):
    """Run the plugin's hook for `name` as Claude Code does; returns stdout."""
    (entry,) = [e for e in HOOKS[name] if matcher is None or e.get("matcher") == matcher]
    (command,) = [h["command"] for h in entry["hooks"]]
    result = subprocess.run(
        ["sh", "-c", command],
        input=json.dumps({"session_id": SESSION, "cwd": "/home/me/shop-api", **payload}),
        capture_output=True,
        text=True,
        timeout=10,
        env=environment(home, **env),
    )
    assert (result.returncode, result.stderr) == (0, "")
    return result.stdout


def command(home, name, **env):
    """Run the shell line of a plugin command (`!`…``) as Claude Code does; returns stdout."""
    text = (PLUGIN / "commands" / f"{name}.md").read_text()
    (line,) = re.findall(r"^!`(.+)`$", text, flags=re.MULTILINE)
    line = line.replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGIN))
    result = subprocess.run(
        ["sh", "-c", line],
        capture_output=True,
        text=True,
        timeout=40,
        env=environment(home, CLAUDE_CODE_SESSION_ID=SESSION, **env),
    )
    assert (result.returncode, result.stderr) == (0, "")
    return result.stdout


def stop(message):
    return {"hook_event_name": "Stop", "last_assistant_message": message}


# On and off per conversation.


def test_on_turns_the_voice_on_for_this_conversation_only(home):
    out = command(home, "on")
    assert out.startswith("Voice is on in this conversation (NORMAL).")
    assert "## Voice is on in this conversation\n" in out and say.FOLLOW in out
    assert "`wilga_say`" in out and "at most twelve words" in out
    assert "Note: Wilga is not set up here yet. Run /wilga:setup local." in out
    assert (home / "on" / SESSION).read_text().split()[0] == "normal"
    assert oct((home / "on").stat().st_mode & 0o777) == "0o700"


def test_quiet_speaks_only_what_needs_the_user(home):
    out = command(home, "quiet", WILGA_LANGUAGE="en")
    assert "(QUIET: only what needs you)" in out and "in English" in out
    assert "only when something blocks you and you need the user" in out
    assert (home / "on" / SESSION).read_text().split()[0] == "quiet"


def test_off_turns_it_off(home):
    command(home, "on")
    assert command(home, "off").strip() == say.OFF
    assert not (home / "on" / SESSION).exists()


@pytest.mark.parametrize("status", ["invalid", "failed"])
def test_off_and_the_end_work_with_an_older_receiver(home, receiver, status):
    """v0.5.0-beta.1 calls the "off" frame invalid: its queue plays on, and nothing breaks."""
    receiver.status = status
    command(home, "on")
    ask_permission(home)
    voice = receiver.wait(1)[0]["source"]
    receiver.clear()
    assert command(home, "off").strip() == say.OFF
    assert {frame["source"] for frame in receiver} == {voice, say.source_of(SESSION, "")}
    assert hook(home, "SessionEnd", {"hook_event_name": "SessionEnd", "reason": "other"}) == ""
    frames = receiver.wait(3)  # at the end only a /wilga:test may be left
    assert [frame["kind"] for frame in frames] == ["off"] * 3
    assert all(set(frame) == say.FIELDS and frame["v"] == 1 for frame in frames)


def test_new_resumed_and_cleared_conversations_start_silent(home):
    (home / "role").write_text("local")
    for source in ("startup", "resume", "clear", "fork"):
        command(home, "on")
        assert (
            hook(home, "SessionStart", {"hook_event_name": "SessionStart", "source": source}) == ""
        )
        assert not (home / "on" / SESSION).exists()


@pytest.mark.parametrize("reason", ["clear", "resume", "logout", "prompt_input_exit", "other"])
def test_a_conversation_that_ends_is_silent_again_and_touches_no_other(home, reason):
    folders = ("on", "test")
    for folder in (*folders, "lang"):
        (home / folder).mkdir(mode=0o700)
        for session in (SESSION, "other"):
            (home / folder / session).write_text("normal")
    assert hook(home, "SessionEnd", {"hook_event_name": "SessionEnd", "reason": reason}) == ""
    for folder in folders:
        assert [path.name for path in (home / folder).iterdir()] == ["other"]
    assert (home / "lang" / SESSION).exists()  # for when it is resumed
    hook(home, "SessionEnd", {"hook_event_name": "SessionEnd", "reason": reason})  # nothing left


@pytest.mark.parametrize("linked", ["file", "folder", "root"])
def test_no_note_is_written_or_removed_through_a_link(home, receiver, linked):
    receiver.status = "played"
    outside = home.parent / "outside"
    names = ("on", "lang", "test")
    for name in names:
        (outside / name).mkdir(mode=0o700, parents=True)
        (outside / name / SESSION).write_text("mine")
        if linked == "file":
            (home / name).mkdir(mode=0o700)
            (home / name / SESSION).symlink_to(outside / name / SESSION)
        elif linked == "folder":
            (home / name).symlink_to(outside / name)
    env = {}
    if linked == "root":
        outside.chmod(0o700)
        (home.parent / "root").symlink_to(outside)
        env["WILGA_HOME"] = str(home.parent / "root")

    def untouched():
        return all((outside / name / SESSION).read_text() == "mine" for name in names)

    hook(home, "UserPromptSubmit", {"prompt": "Proszę pomóż mi"}, **env)
    command(home, "test", **env)
    command(home, "on", **env)
    assert untouched()
    if linked == "file":  # a note of our own took the place of the link
        assert (home / "on" / SESSION).read_text().split()[0] == "normal" and level_on(home)
        assert (home / "lang" / SESSION).read_text() == "pl"
    command(home, "off", **env)
    hook(home, "SessionStart", {"source": "resume"}, **env)
    hook(home, "SessionEnd", {"reason": "other"}, **env)
    assert untouched()


def test_voice_is_not_on_through_a_linked_folder(home, receiver):
    """/wilga:off could not turn it off there."""
    (home.parent / "outside").mkdir(mode=0o700)
    (home.parent / "outside" / SESSION).write_text("normal")
    (home / "on").symlink_to(home.parent / "outside")
    assert command(home, "off").strip() == say.OFF
    assert gate(home) == "deny"


def test_a_compacted_conversation_gets_its_instruction_again(home):
    (home / "role").write_text("local")
    start = {"hook_event_name": "SessionStart", "source": "compact"}
    assert hook(home, "SessionStart", start) == ""
    command(home, "quiet")
    assert hook(home, "SessionStart", start).startswith(
        "## Voice is on in this conversation, quietly"
    )
    (home.parent / "state" / "wilga-say").mkdir(parents=True)
    (home.parent / "state" / "wilga-say" / "muted").touch()
    assert hook(home, "SessionStart", start) == ""


# Before the setup: v0.4.1 spoke without one, so its users would only notice the silence.


def starts(home, **env):
    """What a new conversation shows the user, not only the agent; "" when nothing."""
    out = hook(
        home, "SessionStart", {"hook_event_name": "SessionStart", "source": "startup"}, **env
    )
    return json.loads(out)["systemMessage"] if out else ""


def test_without_the_setup_the_user_is_told_once(home):
    said = starts(home)
    assert "/wilga:setup local" in said and "/wilga:setup remote" in said and "/wilga:on" in said
    assert "v0.4.1" in said and "/narrator/#claude-code" in said
    assert starts(home) == ""
    assert list(home.iterdir()) == []  # nothing there that looks like an installation


def test_conversations_that_start_together_tell_it_once(home):
    (entry,) = HOOKS["SessionStart"]
    line = ["sh", "-c", entry["hooks"][0]["command"]]
    many = [
        subprocess.Popen(
            line, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, env=environment(home)
        )
        for _ in range(8)
    ]
    assert sum(bool(one.communicate(timeout=10)[0]) for one in many) == 1


@pytest.mark.parametrize("role", ["local", "remote"])
def test_a_computer_that_is_set_up_is_told_nothing(home, role):
    (home / "role").write_text(role)
    assert starts(home) == ""
    assert not (home.parent / "state").exists()


def test_a_run_without_a_person_does_not_use_the_message_up(home):
    assert starts(home, CLAUDE_CODE_ENTRYPOINT="sdk-cli") == ""  # claude -p
    assert starts(home, CLAUDE_CODE_ENTRYPOINT="cli")


@pytest.mark.parametrize("how", ["file", "link"])
def test_a_mark_that_cannot_be_written_breaks_nothing(home, how):
    """Then nothing is said: without the mark it would come back in every conversation."""
    state = home.parent / "state"
    if how == "file":
        state.write_text("")  # not a folder
    else:
        (state / "wilga-say").mkdir(parents=True)
        (state / "wilga-say" / "welcomed").symlink_to(home.parent / "elsewhere")
    assert starts(home) == ""
    assert not (home.parent / "elsewhere").exists()


# The gate on the MCP tool.


def pre(text="x", use="toolu_01Abc", session=SESSION):
    """The PreToolUse payload Claude Code sends for a wilga_say call (seen in claude 2.1.353)."""
    return {
        "session_id": session,
        "hook_event_name": "PreToolUse",
        "tool_name": say.FULL_TOOL,
        "tool_input": {"text": text},
        "tool_use_id": use,
    }


def gate(home, **payload):
    """The gate's decision: "allow" (no output: Claude Code's own check goes on) or "deny"."""
    out = hook(home, "PreToolUse", pre(**payload), matcher=say.FULL_TOOL).strip()
    return "allow" if out == "" else json.loads(out)["hookSpecificOutput"]["permissionDecision"]


def test_the_tool_is_denied_while_the_voice_is_off(home):
    decision = json.loads(hook(home, "PreToolUse", pre(), matcher=say.FULL_TOOL))
    assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "/wilga:on" in decision["hookSpecificOutput"]["permissionDecisionReason"]
    assert not (home / "grant").exists()
    command(home, "on")
    assert gate(home) == "allow"  # Claude asks for the tool as usual
    assert (home / "grant" / "toolu_01Abc").read_text() == SESSION
    assert oct((home / "grant").stat().st_mode & 0o777) == "0o700"


def test_hook_and_command_notes_are_0600_under_umask_0002(home, receiver):
    receiver.status = "played"  # only then does /wilga:test leave a ticket
    old = os.umask(0o002)
    try:
        command(home, "test")  # the ticket
        command(home, "on")
        assert gate(home) == "allow"  # the grant
    finally:
        os.umask(old)
    for path in (home / "test" / SESSION, home / "grant" / "toolu_01Abc"):
        assert oct(path.stat().st_mode & 0o777) == "0o600", path


def test_the_gate_denies_a_call_without_a_tool_use_id(home):
    command(home, "on")
    assert gate(home, use=None) == "deny"
    assert gate(home, use="../escape") == "deny"


def test_the_gate_fails_closed():
    assert json.loads(say.gate("{not json"))["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert json.loads(say.gate('{"session_id": "../x"}'))  # not a session id: deny


def test_the_gate_matches_the_mcp_server_and_tool_name():
    servers = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"]
    assert list(servers) == ["live"] and servers["live"]["alwaysLoad"] is True
    assert servers["live"]["args"] == ["${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say", "--mcp"]
    assert say.FULL_TOOL == f"mcp__plugin_wilga_live__{say.TOOL}"
    assert [e["matcher"] for e in HOOKS["PreToolUse"]] == [say.FULL_TOOL]


# Stop and Notification.


def test_a_conversation_without_the_voice_says_nothing(home, receiver):
    hook(home, "Stop", stop("Done.\n\n🔊 Gotowe."))
    time.sleep(0.5)
    assert receiver == []


def test_stop_speaks_only_the_speaker_line(home, receiver):
    command(home, "on")
    hook(home, "Stop", stop("Długa odpowiedź.\n\n🔊 Przyczyną był rabat. Popraw próg."))
    (frame,) = receiver.wait(1)
    assert (frame["kind"], frame["text"]) == ("stop", "Przyczyną był rabat. Popraw próg.")
    assert frame["project"] == "shop-api" and frame["voice"] == say.voice("/home/me/shop-api")


def test_stop_without_a_speaker_line_is_silent_when_the_voice_is_on(home, receiver):
    command(home, "on")
    hook(home, "Stop", stop("Naprawiłem test. Wszystko przechodzi."))
    time.sleep(0.5)
    assert receiver == []  # no first-sentence fallback: it would repeat the updates


@pytest.mark.parametrize(
    "block",
    [
        "```\n🔊 Z kodu.\n```",
        "```md\n🔊 Z kodu.\n```\nKoniec.",
        "~~~\n🔊 Z kodu.\n~~~",
        "````\n```\n🔊 Z kodu.\n```\n🔊 Z kodu.\n````",  # a longer fence holds a shorter one
        "```\n~~~\n🔊 Z kodu.\n```",  # the other mark does not close it
        "```\n🔊 Z kodu.",  # never closed
        "```\n``` sh\n🔊 Z kodu.",  # a closing fence has no language
        "> ```\n> 🔊 Z kodu.\n> ```",
        "- krok:\n  ```\n  🔊 Z kodu.\n  ```",
        "1. ```\n   🔊 Z kodu.\n   ```",
        "Przykład:\n\n    🔊 Z kodu.",  # an indented block
        "```\r\n🔊 Z kodu.\r\n```\r\n",
        "```markdown\n> ```\n🔊 Z kodu.\n```",  # an example of a quote does not close it
        "> ```\n> > ```\n> 🔊 Z kodu.\n> ```",
        "```\n- ```\n🔊 Z kodu.\n```",  # nor one of a list
        "```\n    ```\n🔊 Z kodu.\n```",  # nor an indented one
        "> - ```\n>   🔊 Z kodu.\n>   ```",
        "   ~~~markdown\n    ~~~\n🔊 Z kodu.\n   ~~~",  # nor one indented as code
    ],
)
def test_a_speaker_line_in_a_code_block_is_not_spoken(block):
    assert say.speaker_line(block) == ""
    assert say.speaker_line(f"🔊 Prawdziwa.\n\n{block}") == "Prawdziwa."
    assert "Z kodu" not in say.summary(block)  # Codex: nor as its fallback


@pytest.mark.parametrize(
    "before",
    [
        "```\n🔊 Z kodu.\n```",
        "~~~sh\nls\n~~~~",
        "> ```\n> 🔊 Z kodu.",  # the quote ends, and its open block with it
        "Użyj ```x``` albo:\n```x```",  # code in a line opens no block
        "Tak zaczyna się blok:\n\n    ```",  # an indented block is no fence
        "\t~~~",
        "> ```\n> kod\n> ```",
        "- krok:\n  ```\n  kod\n  ```",
        "1. ```\n   kod\n   ```",
        "- a\n  - b\n\n    ```\n    kod\n    ```",
    ],
)
def test_the_real_line_after_a_code_block_is_spoken(before):
    assert say.speaker_line(f"{before}\n\n🔊 Prawdziwa.") == "Prawdziwa."


def test_the_stop_hook_skips_a_speaker_line_in_a_code_block(home, receiver):
    command(home, "on")
    hook(home, "Stop", stop("Tak wygląda linia:\n\n```\n🔊 Z kodu.\n```"))
    hook(home, "Stop", stop("```\n🔊 Z kodu.\n```\n\n🔊 Prawdziwa."))
    receiver.wait(2, seconds=1)
    assert [frame["text"] for frame in receiver] == ["Prawdziwa."]


def test_a_permission_request_is_spoken(home, receiver):
    command(home, "on")
    note = {"hook_event_name": "Notification", "notification_type": "permission_prompt"}
    hook(home, "Notification", note, matcher="permission_prompt")
    (frame,) = receiver.wait(1)
    assert (frame["kind"], frame["text"]) == (
        "permission",
        "Potrzebuję Twojej zgody w projekcie shop-api.",
    )


def test_claude_code_never_plays_on_this_machine(home):
    """No receiver: the clip is dropped, not played here (no player runs, no server is asked)."""
    bin_dir = home.parent / "bin"
    bin_dir.mkdir()
    (bin_dir / "afplay").write_text(f"#!/bin/sh\ntouch {home.parent / 'played'}\n")
    (bin_dir / "afplay").chmod(0o755)
    command(home, "on")
    hook(
        home,
        "Stop",
        stop("🔊 Gotowe."),
        PATH=f"{bin_dir}:/usr/bin:/bin",
        WILGA_URL="http://127.0.0.1:9",
    )
    time.sleep(1)
    assert not (home.parent / "played").exists()


# The language: the one the user writes in now, unless a setting fixes it.


def prompt(home, text, **env):
    """The user sends a message: the UserPromptSubmit hook runs and adds nothing to the context."""
    payload = {"hook_event_name": "UserPromptSubmit", "prompt": text}
    assert hook(home, "UserPromptSubmit", payload, **env) == ""


def ask_permission(home, **env):
    note = {"hook_event_name": "Notification", "notification_type": "permission_prompt"}
    hook(home, "Notification", note, matcher="permission_prompt", **env)


POLISH_VOICE = say.voice("/home/me/shop-api")


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("Poprawiłem próg rabatu.", "pl"),
        ("Zadanie zrobione, czekam na decyzje.", "pl"),
        ("Merge request jest otwarty.", "pl"),
        ("The discount threshold was wrong.", "en"),
        ("Fixed the Łódź branch in the parser.", "en"),
        ("Waiting for your review.", "en"),
        ("Deployment.", None),
        ("cart.py 42", None),
        ("", None),
    ],
)
def test_the_language_of_a_text(text, language):
    assert say.detect(text) == language


def test_speech_follows_the_user_when_they_switch_language(home, receiver):
    """No second /wilga:on: the final line, the updates and the permission requests all switch."""
    command(home, "on")
    prompt(home, "Dlaczego test nie przechodzi?")
    ask_permission(home)
    hook(home, "Stop", stop("🔊 Przyczyną był rabat."))
    prompt(home, "Thanks, now fix the parser too.")
    ask_permission(home)
    hook(home, "Stop", stop("🔊 The parser is fixed."))
    receiver.wait(4)
    mcp(home, allowed(home, "The cause is a stale cache."), CLAUDE_PROJECT_DIR="/x/shop-api")
    mcp(home, allowed(home, "Znalazłem przyczynę."), CLAUDE_PROJECT_DIR="/x/shop-api")
    spoken = {(frame["text"], frame["voice"]) for frame in receiver.wait(6)}
    assert spoken == {
        ("Potrzebuję Twojej zgody w projekcie shop-api.", POLISH_VOICE),
        ("Przyczyną był rabat.", POLISH_VOICE),
        ("I need your permission in the shop-api project.", "emma"),
        ("The parser is fixed.", "emma"),
        ("The cause is a stale cache.", "emma"),
        ("Znalazłem przyczynę.", POLISH_VOICE),
    }


def test_an_unclear_line_takes_the_language_of_the_last_message(home, receiver):
    command(home, "on")
    prompt(home, "What is the status of the release?")
    hook(home, "Stop", stop("🔊 Release 0.5.0."))
    assert receiver.wait(1)[0]["voice"] == "emma"


def test_a_polish_message_with_an_english_log_is_polish(home):
    command(home, "on")
    prompt(home, "napraw to\nThe build failed with an error\nit is not in the path")
    assert (home / "lang" / SESSION).read_text() == "pl"
    prompt(home, "<task-notification>The task is done</task-notification>")  # not the user
    assert (home / "lang" / SESSION).read_text() == "pl"
    prompt(home, "ok")  # says nothing about the language
    assert (home / "lang" / SESSION).read_text() == "pl"


IDE = "<ide_opened_file>The user opened /a/b.py in the IDE. It is not related.</ide_opened_file>"
PASTE = '<pasted_content id="a1">\nnie ma tego pliku\n</pasted_content id="a1">'


@pytest.mark.parametrize(
    ("before", "text", "language"),
    [
        ("What is this?", f"{IDE}\nNapraw ten test", "pl"),  # as claude 2.1.355 joins the blocks
        ("Napraw to", f"{IDE}\nWhy does it fail?", "en"),
        ("Napraw to", f"ok\n{IDE}", "pl"),  # what the editor attached is not the user's language
        ("Napraw to", f"Why does it fail?\n{PASTE}", "en"),
    ],
)
def test_what_an_editor_attaches_does_not_hide_or_set_the_language(home, before, text, language):
    prompt(home, before)
    prompt(home, text)
    assert (home / "lang" / SESSION).read_text() == language


def test_nothing_is_noted_before_the_setup(home):
    home.rmdir()
    prompt(home, "What is this?")
    assert not home.exists()


@pytest.mark.parametrize(
    ("env", "polish", "english", "rule"),
    [
        ({}, POLISH_VOICE, "emma", say.FOLLOW),
        ({"WILGA_LANGUAGE": "pl"}, POLISH_VOICE, POLISH_VOICE, "Speak in Polish,"),
        ({"WILGA_LANGUAGE": "en"}, "emma", "emma", "Speak in English,"),
        ({"WILGA_VOICE": "tomasz,james"}, "tomasz", "james", say.FOLLOW),
        ({"WILGA_VOICE": "emma"}, POLISH_VOICE, "emma", say.FOLLOW),  # one voice, its language
        ({"WILGA_VOICE": "james"}, POLISH_VOICE, "james", say.FOLLOW),
        ({"WILGA_VOICE": "tomasz"}, "tomasz", "emma", say.FOLLOW),
        ({"WILGA_VOICE": "james", "WILGA_LANGUAGE": "auto"}, POLISH_VOICE, "james", say.FOLLOW),
        ({"WILGA_VOICE": "james", "WILGA_LANGUAGE": "pl"}, POLISH_VOICE, POLISH_VOICE, "Polish,"),
        ({"WILGA_VOICE": "tomasz,james", "WILGA_LANGUAGE": "EN"}, "james", "james", "English,"),
    ],
)
def test_language_and_voice_settings(home, receiver, env, polish, english, rule):
    assert rule in command(home, "on", **env)
    hook(home, "Stop", stop("🔊 Test już przechodzi."), **env)
    receiver.wait(1)
    hook(home, "Stop", stop("🔊 The test passes now."), **env)
    assert [frame["voice"] for frame in receiver.wait(2)] == [polish, english]


def test_one_voice_keeps_a_polish_conversation_polish(home, receiver):
    """WILGA_VOICE=emma chooses the English voice; only WILGA_LANGUAGE fixes the language."""
    env = {"WILGA_VOICE": "emma"}
    receiver.status = "played"
    command(home, "test", **env)  # nothing typed yet: the language of the voice
    assert receiver[0]["text"] == "I am working."
    prompt(home, "Dlaczego test nie przechodzi?", **env)
    command(home, "on", **env)
    ask_permission(home, **env)
    receiver.wait(2)
    hook(home, "Stop", stop("🔊 Release 0.5.0."), **env)
    receiver.wait(3)
    assert "Language: Polish (auto)" in command(home, "test", **env)
    assert [(frame["text"], frame["voice"]) for frame in receiver[1:]] == [
        ("Potrzebuję Twojej zgody w projekcie shop-api.", POLISH_VOICE),
        ("Release 0.5.0.", POLISH_VOICE),
        ("Wilga działa.", say.voice(os.getcwd())),
    ]


def test_two_conversations_at_once_keep_their_languages(home, receiver, monkeypatch):
    """Messages take turns; each conversation also ends and is resumed with /wilga:on."""
    env = {"WILGA_VOICE": "emma"}
    chats = {
        "polish": ("Dlaczego test nie przechodzi?", "dobra", "Potrzebuję Twojej", POLISH_VOICE),
        "english": ("Why does the test fail?", "yes", "I need your permission", "emma"),
    }

    def each(step):
        for chat, (question, short, request, voice) in chats.items():
            monkeypatch.setattr(sys.modules[__name__], "SESSION", chat)
            step(question, short, request, voice)

    def speaks(question, short, request, voice):
        for text in ("/wilga:on", "ok", short):
            prompt(home, text, **env)
        count = len(receiver)
        ask_permission(home, **env)
        receiver.wait(count + 1)
        hook(home, "Stop", stop("🔊 Release 0.5.0."), **env)
        first, last = receiver.wait(count + 2)[count:]
        assert first["text"].startswith(request)
        assert (first["voice"], last["voice"]) == (voice, voice)

    each(lambda *_: command(home, "on", **env))
    each(lambda question, *_: prompt(home, question, **env))
    each(speaks)
    each(lambda *_: hook(home, "SessionEnd", {"hook_event_name": "SessionEnd"}))
    each(lambda *_: hook(home, "SessionStart", {"source": "resume"}))
    each(lambda *_: command(home, "on", **env))
    each(speaks)


@pytest.mark.parametrize(
    ("text", "language"), [("Napraw to", "Polish"), ("Why does it fail?", "English")]
)
def test_the_instruction_names_the_language_so_far(home, text, language):
    """/wilga:on is English text: without this, agents answered it in English in a Polish chat."""
    known = f"{say.FOLLOW} Until now they wrote in {language}."
    assert "Until now" not in command(home, "on")
    prompt(home, text)
    assert known in command(home, "on")
    assert known in hook(home, "SessionStart", {"source": "compact"})
    assert "Until now" not in command(home, "on", WILGA_LANGUAGE="pl")


def test_a_fixed_language_also_sets_the_permission_request(home, receiver):
    command(home, "on")
    prompt(home, "Dlaczego test nie przechodzi?")
    ask_permission(home, WILGA_LANGUAGE="en")
    assert receiver.wait(1)[0]["text"] == "I need your permission in the shop-api project."


def test_wilga_test_speaks_the_language_of_the_conversation(home, receiver):
    receiver.status = "played"
    prompt(home, "Is the voice working?")  # the voice is still off here
    out = command(home, "test")
    assert 'Language: English (auto), voice emma. Test phrase for the tool: "Voice tool' in out
    assert (receiver[0]["text"], receiver[0]["voice"]) == ("I am working.", "emma")
    assert gate(home, text="Voice tool test.") == "allow"
    receiver.status = "queued"
    mcp(home, call("Voice tool test.", use="toolu_01Abc"))
    assert receiver.wait(2)[1]["voice"] == "emma"


def test_a_server_without_english_is_named_in_the_test(home, receiver):
    receiver.answer = {"status": "unavailable", "reason": "voice"}
    prompt(home, "Is the voice working?")
    out = command(home, "test")
    assert out.startswith("Silent: the wilga-tts-server of the receiver has no English voice (404)")
    assert "LANGUAGES=pl,en" in out and "WILGA_LANGUAGE=pl" in out


@pytest.mark.parametrize(
    ("env", "words"),
    [
        ({"WILGA_LANGUAGE": "polish"}, "WILGA_LANGUAGE=polish is not a choice"),
        ({"WILGA_VOICE": "tomasz,bob"}, "WILGA_VOICE names no Wilga voice: bob."),
    ],
)
def test_a_wrong_setting_is_named(home, receiver, env, words):
    assert f"Silent: {words}" in command(home, "test", **env)
    assert words in command(home, "status", **env)
    assert receiver == []


# A command inside a message does not run: Claude Code reads it as text.


def hint(home, text):
    payload = {"hook_event_name": "UserPromptSubmit", "prompt": text}
    return hook(home, "UserPromptSubmit", payload)


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Włącz głos /wilga:on i napraw test.", "on"),
        ("Napraw test.\n/wilga:quiet", "quiet"),
        ("Czym różni się /wilga:stop, a czym /wilga:mute?", "stop"),  # a question goes on too
        ("Zatrzymaj to (/wilga:shutdown).", "shutdown"),
        ("<ide_opened_file>The user opened /a/b.py</ide_opened_file>\nWłącz /wilga:on", "on"),
    ],
)
def test_a_command_inside_a_message_gets_a_hint_only_the_user_sees(home, text, name):
    said = json.loads(hint(home, text))
    assert list(said) == ["systemMessage"]  # nothing blocks the message or reaches the agent
    assert f"/wilga:{name} " in said["systemMessage"] and "Napraw" not in said["systemMessage"]
    assert not (home / "on").exists()


@pytest.mark.parametrize(
    "text",
    [
        "/wilga:on",
        " /wilga:setup local",
        "/loop 5m /wilga:status",  # another command gets it as an argument
        "<ide_selection>x</ide_selection>\n/wilga:on",
        "Popraw opis `/wilga:on` w README.",
        "Popraw:\n```\n/wilga:on\n```",
        "Zobacz docs/wilga:on, https://x.pl/wilga:on i /wilga:on/x.",
        "Dodaj /wilga:volume i /wilga:online.",  # no such commands
        '<pasted_content id="a1">\nWpisz /wilga:on\n</pasted_content id="a1">\nCo to?',
        "<task-notification>Run /wilga:on</task-notification>",  # not the user
        "Włącz głos.",
    ],
)
def test_other_messages_get_no_hint(home, text):
    assert hint(home, text) == ""


def test_the_hint_knows_every_command():
    names = {path.stem for path in (PLUGIN / "commands").glob("*.md")}
    names |= {path.name for path in (PLUGIN / "skills").iterdir()}
    assert set(say.COMMAND.pattern.split("(on|")[1].split(")")[0].split("|")) | {"on"} == names


# The MCP server.


def mcp(home, *requests, **env):
    lines = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--mcp"],
        input=lines,
        capture_output=True,
        text=True,
        timeout=10,
        env=environment(home, CLAUDE_CODE_SESSION_ID=SESSION, **env),
    )
    assert result.stderr == ""
    return [json.loads(line) for line in result.stdout.splitlines()]


def call(text, use=None):
    params = {"name": "wilga_say", "arguments": {"text": text}}
    if use:  # Claude Code names the call in _meta (seen in claude 2.1.353)
        params["_meta"] = {"claudecode/toolUseId": use, "progressToken": 2}
    return {"id": 3, "method": "tools/call", "params": params}


def allowed(home, text, use="toolu_01Abc"):
    """A wilga_say call the gate let through in a conversation with the voice on."""
    if not level_on(home):
        command(home, "on")
    assert gate(home, text=text, use=use) == "allow"
    return call(text, use)


def level_on(home):
    return (home / "on" / SESSION).exists()


def test_mcp_lists_one_tool(home):
    init, tools = mcp(
        home,
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
    )
    assert init["result"]["serverInfo"] == {"name": "wilga", "version": say.VERSION}
    (tool,) = tools["result"]["tools"]
    assert tool["name"] == "wilga_say" and tool["inputSchema"]["required"] == ["text"]
    assert tool["description"].endswith(say.FOLLOW)


def source_on(home, session=SESSION):
    """The source of what a conversation says while its voice is on."""
    return say.source_of(session, (home / "on" / session).read_text().split()[1])


def test_wilga_say_queues_text_and_returns_at_once(home, receiver):
    request = allowed(home, "Mam przyczynę: **rabat** w `cart.py`.")
    started = time.monotonic()
    (answer,) = mcp(home, request, CLAUDE_PROJECT_DIR="/x/shop")
    assert time.monotonic() - started < 3
    assert answer["result"] == {
        "content": [{"type": "text", "text": "Queued. Carry on."}],
        "isError": False,
    }
    (frame,) = receiver.wait(1)
    assert (frame["kind"], frame["text"], frame["project"]) == (
        "say",
        "Mam przyczynę: rabat w cart.py.",
        "shop",
    )
    assert frame["source"] == source_on(home)


def test_wilga_say_cuts_long_text(home, receiver):
    mcp(home, allowed(home, "słowo " * 100))
    (frame,) = receiver.wait(1)
    assert len(frame["text"]) <= say.KINDS["say"] and frame["text"].endswith("…")


@pytest.mark.parametrize(
    ("status", "reply"),
    [
        ("muted", "Muted, not spoken. Carry on."),
        ("busy", "Not spoken: you spoke a moment ago. Carry on."),
    ],
)
def test_wilga_say_passes_on_why_it_did_not_speak(home, receiver, status, reply):
    receiver.status = status
    (answer,) = mcp(home, allowed(home, "Coś."))
    assert answer["result"]["content"][0]["text"] == reply


def test_wilga_say_without_a_receiver_carries_on(home):
    (answer,) = mcp(home, allowed(home, "Coś."))
    assert answer["result"]["content"][0]["text"] == "Not spoken. Carry on without it."
    assert answer["result"]["isError"] is False


# Fail closed: no hook, no grant, no conversation of its own: no sound.


def test_without_the_hook_wilga_say_says_nothing_even_with_the_voice_on(home, receiver):
    """Hooks off (disableAllHooks, a policy): the gate never ran, so no grant and no sound."""
    command(home, "on")
    for request in (call("Bez hooka.", use="toolu_01Nohook"), call("Bez meta.")):
        (answer,) = mcp(home, request)
        assert answer["result"]["content"][0]["text"] == say.SAID["off"]
        assert answer["result"]["isError"] is False
    assert receiver.wait(1, seconds=0.5) == []


def test_a_grant_speaks_once(home, receiver):
    request = allowed(home, "Raz.")
    first, second = mcp(home, request, request)
    assert first["result"]["content"][0]["text"] == "Queued. Carry on."
    assert second["result"]["content"][0]["text"] == say.SAID["off"]
    assert len(receiver.wait(2, seconds=0.5)) == 1


def test_a_stale_grant_says_nothing(home, receiver):
    request = allowed(home, "Za późno.")
    grant = home / "grant" / "toolu_01Abc"
    old = time.time() - say.GRANT_TTL - 5
    os.utime(grant, (old, old))
    (answer,) = mcp(home, request)
    assert answer["result"]["content"][0]["text"] == say.SAID["off"]
    assert receiver.wait(1, seconds=0.5) == []


def test_after_clear_the_grant_follows_the_new_conversation(home, receiver):
    """After /clear the MCP server still has the old session id; the hook knows the new one."""
    new = "9f1e2d3c-0000-4000-8000-000000000001"
    hook(home, "SessionStart", {"source": "clear", "session_id": new})
    subprocess.run(
        [sys.executable, str(SCRIPT), "--on"],
        env=environment(home, CLAUDE_CODE_SESSION_ID=new),
        check=True,
        capture_output=True,
    )
    assert gate(home, session=SESSION) == "deny"  # the old conversation is off
    assert gate(home, text="Nowa rozmowa.", use="toolu_01New", session=new) == "allow"
    (answer,) = mcp(home, call("Nowa rozmowa.", use="toolu_01New"))  # env: the old session
    assert answer["result"]["content"][0]["text"] == "Queued. Carry on."
    assert receiver.wait(1)[0]["source"] == source_on(home, new)


def test_a_client_without_conversations_is_silent(home, receiver):
    """Such a client has no per-conversation switch. A registration with an argument this script
    does not know stays silent too, and its arguments are not spoken as text."""
    plain_env = {"PATH": os.environ["PATH"], "HOME": str(home.parent), "WILGA_HOME": str(home)}
    lines = json.dumps({"jsonrpc": "2.0", **call("Codex.")}) + "\n"
    for flags in ([], ["--every-chat"]):  # the second: a registration from an earlier beta build
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--mcp", *flags],
            input=lines,
            capture_output=True,
            text=True,
            timeout=10,
            env=plain_env,
        )
        assert json.loads(result.stdout)["result"]["content"][0]["text"] == say.SAID["unisolated"]
    assert receiver.wait(1, seconds=0.5) == []


@pytest.mark.parametrize("ending", ["off", "end", "resume"])
@pytest.mark.parametrize("text", ["Już po wszystkim.", "Voice tool test."])
def test_a_call_allowed_before_the_voice_went_off_says_nothing(home, receiver, ending, text):
    request = allowed(home, text)
    if ending == "off":
        command(home, "off")
    elif ending == "end":
        hook(home, "SessionEnd", {"reason": "other"})
    else:  # after a crash
        hook(home, "SessionStart", {"source": "resume"})
    (answer,) = mcp(home, request)
    assert answer["result"]["content"][0]["text"] == say.SAID["off"]
    time.sleep(0.5)
    assert not [frame for frame in receiver if frame["kind"] != "off"]


def test_a_sentence_that_waits_for_wilga_is_dropped_when_the_voice_goes_off(home, monkeypatch):
    monkeypatch.setattr(say, "HOME", home)
    say.turn("normal", SESSION)
    sent = []

    def send(item, *_):
        sent.append(item)
        if len(sent) == 2:
            say.turn(None, SESSION)
        return {"status": "unavailable" if len(sent) < 3 else "queued"}

    starting = subprocess.Popen(["sleep", "30"])
    monkeypatch.setattr(say, "send", send)
    monkeypatch.setattr(say, "wake", lambda by_user: starting)
    try:
        assert say.say_aloud({"kind": "say", "source": say.source_of(SESSION)}, SESSION) == {
            "status": "unavailable"
        }
        assert len(sent) == 2
    finally:
        starting.kill()
        starting.wait()


def end_voice(home, ending):
    if ending == "off":
        command(home, "off")
    elif ending == "end":
        hook(home, "SessionEnd", {"reason": "other"})
    elif ending == "resume":  # after a crash
        hook(home, "SessionStart", {"source": "resume"})


@pytest.mark.parametrize("path", ["tool", "stop hook"])
@pytest.mark.parametrize("ending", ["off", "end", "resume", None])
@pytest.mark.parametrize("pause", ["before a retry", "before the receiver speaks"])
def test_no_text_leaves_after_the_voice_went_off_in_a_pause(home, monkeypatch, path, ending, pause):
    """Whatever the sender waits for, it looks again just before the text goes."""
    frames, servers, starting = [], [], subprocess.Popen(["sleep", "30"])
    monkeypatch.setattr(say, "HOME", home)
    monkeypatch.setattr(say, "wake", lambda by_user: starting)
    request = allowed(home, "Opóźnione.")["params"]

    def receiver():
        servers.append(serve_unix(home / "play.sock", frames))

    if pause == "before a retry":
        sleep = time.sleep

        def nap(seconds):
            monkeypatch.setattr(say.time, "sleep", sleep)
            end_voice(home, ending)
            receiver()

        monkeypatch.setattr(say.time, "sleep", nap)
    else:
        receiver()
        wait = select.select

        def greeted(*args):
            ready = wait(*args)
            monkeypatch.setattr(say.select, "select", wait)
            end_voice(home, ending)
            return ready

        monkeypatch.setattr(say.select, "select", greeted)
    try:
        if path == "tool":
            reply, _ = say.say_tool("Opóźnione.", request["_meta"])
            assert reply == say.SAID["off" if ending else "queued"]
        else:
            say.deliver("stop", "Opóźnione.", "/home/me/shop-api", SESSION)
        assert servers  # the pause did happen
        time.sleep(0.2)
        said = [frame["text"] for frame in frames if frame["kind"] != "off"]
        assert said == ([] if ending else ["Opóźnione."])
    finally:
        starting.kill()
        starting.wait()
        for server in servers:
            server.close()


# /wilga:test before /wilga:on: one deliberate test call, so Claude Code can ask for consent.


def test_wilga_test_lets_one_test_phrase_through_in_a_silent_conversation(home, receiver):
    receiver.status = "played"
    assert gate(home, text="Test narzędzia głosu.") == "deny"  # no /wilga:test yet
    command(home, "test")
    assert not level_on(home)
    assert gate(home, text="Coś innego.") == "deny"  # only the test phrase
    assert gate(home, text="Test narzędzia głosu.", use="toolu_01Test") == "allow"
    assert gate(home, text="Test narzędzia głosu.", use="toolu_01Again") == "deny"  # only once
    receiver.status = "queued"
    (answer,) = mcp(home, call("Test narzędzia głosu.", use="toolu_01Test"))
    assert answer["result"]["content"][0]["text"] == "Queued. Carry on."
    assert receiver.wait(2)[-1]["text"] == "Test narzędzia głosu."
    assert not level_on(home)  # the conversation stays silent


def test_a_test_call_says_nothing_but_a_test_phrase(home, receiver):
    receiver.status = "played"
    command(home, "test")
    assert gate(home, text="Test narzędzia głosu.") == "allow"
    (answer,) = mcp(home, call("Inne zdanie.", use="toolu_01Abc"))
    assert answer["result"]["content"][0]["text"] == say.SAID["off"]
    assert [frame["kind"] for frame in receiver.wait(2, seconds=0.5)] == ["test"]


@pytest.mark.parametrize("source", ["startup", "resume", "clear"])
def test_a_resumed_conversation_has_no_test_ticket(home, receiver, source):
    receiver.status = "played"
    command(home, "test")
    hook(home, "SessionStart", {"source": source})  # after a crash: there was no SessionEnd
    assert gate(home, text="Voice tool test.") == "deny"


def test_only_the_slash_command_leaves_a_ticket(home, receiver):
    """`--check` (the setup skill, `wilga test`) checks playback only; /wilga:test runs --test."""
    receiver.status = "played"
    subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        env=environment(home, CLAUDE_CODE_SESSION_ID=SESSION),
        check=True,
        capture_output=True,
    )
    assert gate(home, text="Voice tool test.") == "deny"
    command(home, "test")
    assert gate(home, text="Voice tool test.") == "allow"


def test_the_test_ticket_expires_and_belongs_to_its_conversation(home, receiver):
    receiver.status = "played"
    command(home, "test")
    other = "9f1e2d3c-0000-4000-8000-000000000002"
    assert gate(home, text="Voice tool test.", session=other) == "deny"
    ticket = home / "test" / SESSION
    old = time.time() - say.TICKET_TTL - 5
    os.utime(ticket, (old, old))
    assert gate(home, text="Voice tool test.") == "deny"


@pytest.mark.parametrize(
    ("env", "answer"),
    [
        ({"WILGA_MUTE": "1"}, None),
        ({"WILGA_LANGUAGE": "polish"}, None),
        ({"WILGA_VOICE": "bob"}, None),
        ({}, {"status": "muted"}),
        ({}, {"status": "unavailable", "reason": "start"}),
        ({}, {"status": "failed", "reason": "player"}),
    ],
    ids=["muted", "language", "voice", "muted-receiver", "failed-start", "no-player"],
)
def test_a_silent_test_leaves_no_ticket(home, receiver, env, answer):
    receiver.answer = answer or {"status": "played"}
    out = command(home, "test", **env)
    assert out.startswith("Silent") and "Test phrase" not in out
    assert not (home / "test").exists()
    assert gate(home, text="Test narzędzia głosu.") == "deny"


@pytest.mark.parametrize("muted", [False, True])
def test_a_test_before_the_setup_leaves_nothing(home, muted):
    home.rmdir()  # no ~/.wilga yet
    env = {"WILGA_URL": "http://127.0.0.1:9", "PATH": "/usr/bin:/bin"}
    if muted:
        env["WILGA_MUTE"] = "1"
    out = command(home, "test", **env)
    assert out.startswith("Silent") and "Test phrase" not in out
    assert not home.exists()


@pytest.mark.parametrize("reason", ["starting", "timeout"])
def test_a_sentence_that_still_waits_to_play_lets_the_test_call_through(home, receiver, reason):
    receiver.answer = {"status": "failed", "reason": reason}
    assert 'Test phrase for the tool: "Test narzędzia' in command(home, "test")
    assert gate(home, text="Test narzędzia głosu.") == "allow"


def test_wilga_say_refuses_a_bad_call(home):
    bad = {"id": 3, "method": "tools/call", "params": {"name": "wilga_say", "arguments": {}}}
    (answer,) = mcp(home, bad, {"id": 4, "method": "nope"})[:1]
    assert answer["result"]["isError"] is True


@pytest.mark.parametrize(
    "params", [{"name": "wilga_say", "arguments": ["x"]}, {"arguments": "x"}, ["x"], "x", 1]
)
@pytest.mark.parametrize("method", ["tools/call", "initialize"])
def test_a_malformed_request_gets_an_error_and_the_server_goes_on(home, method, params):
    bad = {"id": 3, "method": method, "params": params}
    wrong, pong = mcp(home, bad, {"id": 4, "method": "ping"})
    assert (wrong["id"], wrong["error"]["code"]) == (3, -32602) and "result" not in wrong
    assert pong == {"jsonrpc": "2.0", "id": 4, "result": {}}


def test_the_plugin_runs_from_its_own_folder(home, receiver):
    """Installed, the plugin is copied alone into Claude Code's cache: no repository next to it."""
    cache = home.parent / "cache" / "wilga" / "0.5.0-beta.1"
    shutil.copytree(PLUGIN, cache)
    request = allowed(home, "Z cache.")
    result = subprocess.run(
        [sys.executable, str(cache / "scripts" / "wilga-say"), "--mcp"],
        input=json.dumps({"jsonrpc": "2.0", **request}) + "\n",
        capture_output=True,
        text=True,
        timeout=10,
        env=environment(home, CLAUDE_CODE_SESSION_ID=SESSION),
    )
    assert "Queued" in result.stdout
    assert receiver.wait(1)[0]["text"] == "Z cache."


# The commands and the consent.


def test_commands_run_one_fixed_line_and_only_the_user_starts_them():
    for path in (PLUGIN / "commands").glob("*.md"):
        text = path.read_text()
        (line,) = re.findall(r"^!`(.+)`$", text, flags=re.MULTILINE)
        assert "disable-model-invocation: true" in text, path.name
        assert f"allowed-tools: Bash({line})" in text, path.name  # exactly this line, no wildcard
        assert "$ARGUMENTS" not in text and "$1" not in text


def test_the_test_command_offers_consent_for_the_tool_only_and_how_to_undo_it():
    text = (PLUGIN / "commands" / "test.md").read_text()
    assert say.FULL_TOOL in text and "/permissions" in text
    assert all(phrase in text for phrase in say.TEST_PHRASES)
    assert "/wilga:on" in text
    assert "If they name no test phrase for the tool, stop here: do not call the tool" in text


def test_check_reports_the_conversation(home, receiver):
    receiver.status = "played"
    command(home, "on")
    out = command(home, "test")
    assert out.splitlines() == [
        "OK: the test sentence played on the receiver.",
        "Voice in this conversation: on (NORMAL).",
        f"Language: Polish (auto), voice {say.voice(os.getcwd())}. "
        'Test phrase for the tool: "Test narzędzia głosu."',
    ]


def test_check_on_a_remote_machine_without_a_connection(home):
    (home / "role").write_text("remote")
    out = command(home, "test")
    assert out.startswith("Silent: no voice connection reaches this machine.")


def test_a_linked_log_is_never_read(home, monkeypatch):
    monkeypatch.setattr(say, "HOME", home)
    (home.parent / "elsewhere").write_text("not Wilga's line\n")
    (home / "service.log").symlink_to(home.parent / "elsewhere")
    assert say.last_log_line() == ""


def test_status_without_a_receiver(home):
    out = command(home, "status")
    assert "Receiver: not running." in out and "This conversation: off." in out


def test_nothing_spoken_is_written_to_disk(home, receiver):
    command(home, "on")
    hook(home, "Stop", stop("🔊 Sekretne zdanie testowe."))
    mcp(home, allowed(home, "Drugie sekretne zdanie."))
    receiver.wait(2)
    for path in home.parent.rglob("*"):
        if path.is_file():
            assert b"ekretne" not in path.read_bytes(), path


@pytest.mark.skipif(
    subprocess.run(["uv", "python", "find", "3.9"], capture_output=True).returncode != 0,
    reason="Python 3.9 is not installed (uv python install 3.9)",
)
def test_mcp_and_hooks_run_on_python_3_9(home, receiver):
    python = subprocess.run(
        ["uv", "python", "find", "3.9"], capture_output=True, text=True
    ).stdout.strip()
    env = environment(home, CLAUDE_CODE_SESSION_ID=SESSION)
    request = allowed(home, "Trzy dziewięć.")
    result = subprocess.run(
        [python, str(SCRIPT), "--mcp"],
        input=json.dumps({"jsonrpc": "2.0", **request}) + "\n",
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    assert "Queued" in result.stdout, result.stderr
    on = subprocess.run([python, str(SCRIPT), "--on"], capture_output=True, text=True, env=env)
    assert on.stdout.startswith("Voice is on")
