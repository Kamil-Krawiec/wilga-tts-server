---
description: Turn the Wilga voice on in this conversation
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --on)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/wilga-say" --on`

Follow the voice instruction above in this conversation from now on. Tell the user in one short sentence that the voice is on and that /wilga:off turns it off. If a line above starts with `Note:`, also tell them what it says, in their language.
