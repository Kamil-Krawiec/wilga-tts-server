---
description: Stop Wilga in the background and free its memory, until you turn a voice on again
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-setup" shutdown)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-setup" shutdown`

Repeat the lines above to the user, word for word, and do nothing else.
