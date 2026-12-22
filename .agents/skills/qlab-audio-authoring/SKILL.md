---
name: qlab-audio-authoring
description: Prepare or review QLab Audio cues, soundtrack trims, early GO behavior, levels, fades and audio output patches with the MCP.
---

# QLab Audio authoring

Use [workspace authoring](../qlab-workspace-authoring/SKILL.md) and the
[Audio workflow](../../../docs/user/agent-workflows.md#audio-cues).

- **Prefer** a scoped `qlab_get_audio_cues` inventory. Read exact cue details,
  media identity, patch, channel assignment, trim start/end, rate, fades,
  loops and continuation before editing.
- **Avoid** estimating the audible end from file length or shortening the
  soundtrack to hide a transition defect. Compare natural completion at the
  trimmed end with an early manual GO. Trace what stops the old cue, when,
  and whether another start or tail can overlap it.
- **Check** the same cue UUID after an edit. Verify trim and fade fields
  independently and flag any outcome requiring monitored rehearsal.
  `qlab_edit_audio_cues` only covers its declared properties. Inspect linked
  Fade targets with `qlab_get_fade_cue_details`. Individual Audio Fade targets,
  patch-target Fade mode and Fade audio levels are blocked by this MCP
  revision. A static gain edit changes the baseline and cannot substitute.
