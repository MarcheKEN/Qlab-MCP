---
name: qlab-light-authoring
description: Prepare or review QLab Light commands, instruments, fixture roles and patch, layered looks, Start references, bounded chases, transition durations and collation through MCP.
---

# QLab Light authoring

Apply [workspace authoring](../qlab-workspace-authoring/SKILL.md),
[Light cue reads](../../../docs/user/agent-workflows.md#light-and-group-cues)
and [Light Patch editing](../../../docs/user/agent-workflows.md#edit-the-light-patch).

- **Prefer** `qlab_get_light_cues` for one list. Resolve instruments, groups,
  fixture definitions, patch and supported parameters with
  `qlab_get_light_cue_details` and `qlab_get_workspace_light_settings`.
  Confirm actual key, fill, practical and effect roles with the operator.
- **Avoid** designing from numbers alone. Reference reusable Light looks via
  Start by exact UUID. Separate layers by role and parameter ownership.
  One Light cue has one duration. Split different transition speeds into
  separate cues. Intensity alone leaves color dependent on earlier state.
- Bound chase repetitions or provide a deliberate exit. Specify which
  intensity, color and effect values the cleanup look restores on each route.
  Review previous commands, overlaps and `alwaysCollate` in the same list.
- Use `qlab_edit_light_cues` for supported commands and settings. For explicit
  patch or definition changes use `qlab_edit_light_patch`,
  `qlab_get_light_definitions` and `qlab_edit_light_definitions` as applicable.
  For `qlab_edit_light_cue_curves` follow the saved transaction and verify
  freshness. Dashboard, global Library writes and hardware discovery are out.
- **Check** the Start target, downstream continuation, inherited state, chase
  exit, command text, timing and patch identifiers. Stored settings establish
  intent. Verify physical roles and output independently.
