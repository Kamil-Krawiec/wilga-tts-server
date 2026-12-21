---
description: Say a test sentence, or tell why the Wilga voice is silent
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --check)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --check`

Repeat the lines above to the user, word for word.

Then, only if they say the voice is on in this conversation, tell the user in one short paragraph: you will now call the `wilga_say` tool once; Claude Code may ask to allow it; choosing to allow it and not ask again remembers the consent for this tool only (`mcp__plugin_wilga_live__wilga_say`); /permissions removes that rule again; declining keeps everything else working. Then call `wilga_say` once with the text "Test narzędzia głosu." for a Polish voice or "Voice tool test." for an English one, and report its answer in one sentence. If the voice is off in this conversation, call nothing and say that /wilga:on turns it on.
