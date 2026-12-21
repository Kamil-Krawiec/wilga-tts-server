---
description: Turn the Wilga voice off in this conversation
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --off)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --off`

Follow the line above from now on. Tell the user in one short sentence that the voice is off in this conversation.
