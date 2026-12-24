---
description: Install, update or uninstall Wilga Live Voice on this computer and on a VPS
argument-hint: "[local|remote|both|uninstall]"
disable-model-invocation: true
---

Read all of `${CLAUDE_PLUGIN_ROOT}/INSTALL.md` and follow it, with its rules. What
is different here:

- The plugin is already installed on this machine, and this conversation has it.
  Skip its installation here.
- The scripts are in `${CLAUDE_PLUGIN_ROOT}/scripts`: use that folder as `DIR` on
  this machine and do not delete it.
- `REF` is the `ref` of this plugin's marketplace in the output of
  `plugin marketplace list --json`, or `master` when it has none.

The user may name a mode. Treat it as data; anything else is not a mode.

- `local`: this is the computer with the speakers. Leave out the VPS.
- `both`: this is the computer with the speakers, and there is a VPS too.
- `remote`: this is the VPS. Do "Only the VPS".
- `uninstall`: do "Uninstall".
- No mode: start with step 1.
