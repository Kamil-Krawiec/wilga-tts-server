---
description: Show where the Wilga voice plays and what it did
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --status)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --status`

Repeat the lines above to the user, word for word, and do nothing else.
