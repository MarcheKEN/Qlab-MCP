---
name: qlab-light-authoring
description: Prepare or review QLab Light commands, fixture roles and patch, layered looks, Start references, bounded chases and collation with the MCP.
---

# QLab Light authoring

Use [workspace authoring](../qlab-workspace-authoring/SKILL.md) and
[Light Patch reads](../../../docs/user/agent-workflows.md#read-the-light-patch).

- **Prefer** resolving instrument identities, roles, fixture definitions,
  patch and controllable parameters before designing looks. Verify assumed
  key, fill, practical and effect roles with the operator. Author reusable
  looks and use Start to reference exact Light cue UUIDs where appropriate.
  Separate layers by role and assign explicit timing and parameter ownership.
- **Avoid** designing from instrument numbers alone or relying on a looping
  chase to stop itself. Bound chase repetitions or provide a deliberate exit.
  Define the cleanup look and which intensity, color or effect values it
  restores. Split different durations into separate Light cues.
- **Check** the Start target and its downstream continuation, inherited state,
  collation, overlapping parameters and chase exit on every route through
  the sequence. Use `qlab_get_light_cue_details` and
  `qlab_get_workspace_light_settings` as applicable. Read back command text
  and duration after editing. Stored settings establish intent. Physical
  fixture roles and output require separate verification.
