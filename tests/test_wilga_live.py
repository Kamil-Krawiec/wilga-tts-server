"""Tests for the voice per conversation in Claude Code: /wilga:on and off, the hooks, the gate on
the `wilga_say` MCP tool and the MCP server itself.

Hooks and commands run as Claude Code runs them, from hooks.json and the command files; a thread
plays the receiver, so nothing plays and no server is needed.
"""

import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

PLUGIN = Path(__file__).parent.parent / "plugin"
SCRIPT = PLUGIN / "scripts" / "wilga-say"
loader = importlib.machinery.SourceFileLoader("wilga_say_live", str(SCRIPT))
spec = importlib.util.spec_from_loader("wilga_say_live", loader)
say = importlib.util.module_from_spec(spec)
loader.exec_module(say)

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
    frames, server = Frames(), socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(home / "play.sock"))
    server.listen(8)

    def run():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            with conn:
                frames.append(json.loads(conn.recv(4096)))
                conn.sendall(json.dumps({"status": frames.status}).encode() + b"\n")

    threading.Thread(target=run, daemon=True).start()
    yield frames
    server.close()


class Frames(list):
    status = "queued"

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
    assert "## Voice is on in this conversation\n" in out and "in Polish" in out
    assert "`wilga_say`" in out and "at most twelve words" in out
    assert "Note: no receiver is set up yet" in out
    assert (home / "on" / SESSION).read_text() == "normal"
    assert oct((home / "on").stat().st_mode & 0o777) == "0o700"


def test_quiet_speaks_only_what_needs_the_user(home):
    out = command(home, "quiet", WILGA_VOICE="emma")
    assert "(QUIET: only what needs you)" in out and "in English" in out
    assert "only when something blocks you and you need the user" in out
    assert (home / "on" / SESSION).read_text() == "quiet"


def test_off_turns_it_off(home):
    command(home, "on")
    assert command(home, "off").strip() == say.OFF
    assert not (home / "on" / SESSION).exists()


def test_new_resumed_and_cleared_conversations_start_silent(home):
    for source in ("startup", "resume", "clear", "fork"):
        command(home, "on")
        assert (
            hook(home, "SessionStart", {"hook_event_name": "SessionStart", "source": source}) == ""
        )
        assert not (home / "on" / SESSION).exists()


def test_a_compacted_conversation_gets_its_instruction_again(home):
    start = {"hook_event_name": "SessionStart", "source": "compact"}
    assert hook(home, "SessionStart", start) == ""
    command(home, "quiet")
    assert hook(home, "SessionStart", start).startswith(
        "## Voice is on in this conversation, quietly"
    )
    (home.parent / "state" / "wilga-say").mkdir(parents=True)
    (home.parent / "state" / "wilga-say" / "muted").touch()
    assert hook(home, "SessionStart", start) == ""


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


def test_hook_and_command_notes_are_0600_under_umask_0002(home):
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
    assert frame["source"] == say.source_of(SESSION)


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
    assert receiver.wait(1)[0]["source"] == say.source_of(new)


def test_a_client_without_conversations_is_silent_unless_registered_for_every_chat(home, receiver):
    """Codex and AGY have no per-conversation switch: silent by default."""
    plain_env = {"PATH": os.environ["PATH"], "HOME": str(home.parent), "WILGA_HOME": str(home)}
    lines = json.dumps({"jsonrpc": "2.0", **call("Codex.")}) + "\n"
    for flags, expected in (([], say.SAID["unisolated"]), (["--every-chat"], "Queued. Carry on.")):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--mcp", *flags],
            input=lines,
            capture_output=True,
            text=True,
            timeout=10,
            env=plain_env,
        )
        assert json.loads(result.stdout)["result"]["content"][0]["text"] == expected
    (frame,) = receiver.wait(1)
    assert frame["text"] == "Codex."


def test_every_chat_does_not_open_claude_code(home, receiver):
    """Registered with --every-chat, a Claude Code call still needs the hook's grant."""
    command(home, "on")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--mcp", "--every-chat"],
        input=json.dumps({"jsonrpc": "2.0", **call("Nie.", use="toolu_01X")}) + "\n",
        capture_output=True,
        text=True,
        timeout=10,
        env=environment(home, CLAUDE_CODE_SESSION_ID=SESSION),
    )
    assert json.loads(result.stdout)["result"]["content"][0]["text"] == say.SAID["off"]
    assert receiver.wait(1, seconds=0.5) == []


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


def test_only_the_slash_command_leaves_a_ticket(home):
    """`--check` (the setup skill, `wilga test`) checks playback only; /wilga:test runs --test."""
    subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        env=environment(home, CLAUDE_CODE_SESSION_ID=SESSION),
        check=True,
        capture_output=True,
    )
    assert gate(home, text="Voice tool test.") == "deny"
    command(home, "test")
    assert gate(home, text="Voice tool test.") == "allow"


def test_the_test_ticket_expires_and_belongs_to_its_conversation(home):
    command(home, "test")
    other = "9f1e2d3c-0000-4000-8000-000000000002"
    assert gate(home, text="Voice tool test.", session=other) == "deny"
    ticket = home / "test" / SESSION
    old = time.time() - say.TICKET_TTL - 5
    os.utime(ticket, (old, old))
    assert gate(home, text="Voice tool test.") == "deny"


def test_wilga_say_refuses_a_bad_call(home):
    bad = {"id": 3, "method": "tools/call", "params": {"name": "wilga_say", "arguments": {}}}
    (answer,) = mcp(home, bad, {"id": 4, "method": "nope"})[:1]
    assert answer["result"]["isError"] is True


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


def test_check_reports_the_conversation(home, receiver):
    receiver.status = "played"
    command(home, "on")
    out = command(home, "test")
    assert out.splitlines() == [
        "OK: the test sentence played on the receiver.",
        "Voice in this conversation: on (NORMAL).",
    ]


def test_check_on_a_remote_machine_without_a_connection(home):
    (home / "role").write_text("remote")
    out = command(home, "test")
    assert out.startswith("Silent: no voice connection reaches this machine.")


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
