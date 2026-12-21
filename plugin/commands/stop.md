---
description: Stop what the Wilga voice is saying and drop what waits
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --stop)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --stop`

Repeat the line above to the user, word for word, and do nothing else.
