---
name: qlab-workspace-authoring
description: Review or organize QLab workspaces with MCP. Use for show structure, Group or Timeline timing, manual GO points, linked cues, moves, renumbering, deletion review, selective copies, relative edits and scenes spanning audio, video or lights.
---

# QLab workspace authoring

Follow the [workspace workflow](../../../docs/user/workspace-authoring.md).
Load only the specialists the scene needs. [Audio](../qlab-audio-authoring/SKILL.md)
covers files, trims and routing. [Video](../qlab-video-authoring/SKILL.md)
covers Stages, opacity and residual layers. [Light](../qlab-light-authoring/SKILL.md)
covers patch, roles, transitions and chases.

## Review and scope

- Review is read-only. Reuse authorization within its stated scope. If MCP is
  unavailable, report the gap. Never use raw OSC, arbitrary AppleScript, UI
  actions, `/live`, signals, playback, Audio Maps or Script compilation.
- Start with `qlab_check_connection`. Resolve workspace, cues, parents and
  referenced objects by exact UUID. Never write by selection, playhead or number.
  Use `qlab_get_workspace_overview` for structure. Prefer scoped family reads
  for one list and `qlab_query_cues` for cross-family checks. Report missing
  fields, truncation, omitted branches and limits of health coverage.

## Timing and structure

- **Prefer** Timeline and independent pre-waits for offsets from the block start.
  Use Start first and explicit continuation for a sequence timed from previous
  events. Use Start first and enter for manual steps inside the Group.
- **Avoid** replacing a purposeful manual GO or reusable Wait with a fixed
  offset. Use pre/post-waits when they express the timing directly. Check
  nested modes, early GO and the continuation at the exit on paper.
- Before `qlab_move_cues`, compare both parents and the incoming and outgoing
  `continueMode` links, including predecessors outside the block. Reject cycles.
  Re-read order, parents and links after moves. Inspect a populated Cart with
  `qlab_get_cue_cart_details`. Specific cell creation and movement are blocked.
- Before `qlab_delete_cues`, check dependents across lists. `hasCueTargets` can
  omit rows. Distinguish permanent targets from temporary/current targets and
  check Target cues' `assignedNumber` via `qlab_get_control_cue_details`.
  Preview impact on continuation. Stop on a retained dependent, an unreadable
  relevant field or a changed baseline. Root List/Cart deletion is blocked.

## Authorized edits

1. Check `qlab_check_write_readiness`, Edit Mode and required inactivity. Use
   `qlab_create_cues` in the exact List or Group, then verify new UUIDs. Map
   internal Start/GoTo links to the new UUIDs using `qlab_edit_control_cues`
   and `cueTargetID`. Preserve external links only when requested and verified.
2. Check numbers across the workspace. Copy only requested compatible values.
   Calculate relative edits from fresh finite baselines without clamping.
3. **Check** each writer's dry run, dependencies and fresh confirmation. For a
   projection, soundtrack and lighting look, prepare media and routes first,
   then targets and modes, activation, and finally values. Separate family
   calls and selectors that reset other properties. Re-read all affected cues.
4. Distinguish verified changes, failures, uncertainty and pending work.
   Stop on uncertainty. No automatic rollback or setter retry. Separate live
   readback, saved configuration and verification after reopen. Physical
   output needs independent verification.
