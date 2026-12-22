---
description: Start Wilga and say a test sentence, or tell why the voice is silent
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --test)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --test`

Repeat the lines above to the user, word for word. If they say that Wilga could not start, did not start or is not installed, stop here: do not call the tool, and ask the user to run /wilga:test again once that is fixed.

Then tell the user in one short paragraph: as a deliberate test, you will now call the `wilga_say` tool once with a fixed test phrase, which this test lets through once even while the voice is off in this conversation; Claude Code may ask to allow the tool; choosing to allow it and not ask again remembers the consent for this tool only (`mcp__plugin_wilga_live__wilga_say`), and the tool still speaks only in conversations where the user runs /wilga:on; /permissions removes that rule again; declining keeps everything else working.

Then call `wilga_say` once with exactly the test phrase the lines above name ("Test narzędzia głosu." for a Polish voice, "Voice tool test." for an English one; without one, take the one in the user's language), report its answer in one sentence, and do not call it again. If the lines above say that Wilga is still starting, add that both sentences play by themselves when it is ready. If the lines above say the voice is off in this conversation, end by saying that /wilga:on turns it on here.
