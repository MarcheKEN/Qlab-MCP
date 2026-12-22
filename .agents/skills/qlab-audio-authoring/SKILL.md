---
name: qlab-audio-authoring
description: Prepare or review QLab Audio cues, soundtrack timing, early GO behavior, channel levels, fade targets and audio output patches through MCP.
---

# QLab Audio authoring

Apply [workspace authoring](../qlab-workspace-authoring/SKILL.md) and the
[Audio workflow](../../../docs/user/agent-workflows.md#audio-cues).

- **Prefer** `qlab_get_audio_cues` for one list. Inspect exact media, playback
  interval (`startTime`, `endTime`), rate, loops, fades, continuation, patch
  and channel assignment with `qlab_get_audio_cue_details` and
  `qlab_get_audio_patch`. Obtain consent before local media access.
- **Avoid** estimating the audible end from file length or shortening the
  soundtrack to hide a transition defect. Compare natural completion at the
  chosen end with early manual GO. Trace the old cue's exit, tail and overlaps.
- Set media and routing first. Preview timing or Levels separately. Use
  `qlab_edit_audio_cues` for its declared fields and `qlab_edit_audio_patch`
  only for a requested shared patch change. The Trim control and Audio Maps
  have no writer here. Distinguish current values from saved matrix data.
- **Check** the same cue UUID, health, media presence, patch UUID, changed
  level cells and interval. For a linked Fade, inspect the target, active
  parameters, absolute or relative mode and intended restoration via
  `qlab_get_fade_cue_details`. Individual Audio Fade targets, patch-target
  Fade editing and Fade audio Levels are blocked. A static gain edit changes
  the baseline. Never substitute it for a requested fade. Flag anything that
  requires monitored rehearsal.
