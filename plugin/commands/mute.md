---
description: Turn the Wilga voice off for every session, or back on
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --mute)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --mute`

Repeat the line above to the user, word for word, and do nothing else.
