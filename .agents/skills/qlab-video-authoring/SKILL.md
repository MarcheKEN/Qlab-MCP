---
name: qlab-video-authoring
description: Prepare or review QLab Video, Camera or Text cues, Stages, regions, projection routing, geometry, opacity fades, embedded audio and transitions through MCP.
---

# QLab Video authoring

Apply [workspace authoring](../qlab-workspace-authoring/SKILL.md),
[Video cue editing](../../../docs/user/agent-workflows.md#edit-video-camera-and-text-cues)
and [Video Settings](../../../docs/user/agent-workflows.md#author-video-settings).

- **Prefer** `qlab_get_video_cues` for Video in one list. Inspect media,
  layer, geometry and timing with `qlab_get_video_cue_details`. Trace the
  Stage, region, route and intended device via `qlab_get_video_stage` and
  `qlab_get_video_output_route`. A route alone cannot prove a rendered image.
- Obtain consent for local media. Use `qlab_edit_video_cues` to assign a file
  or existing Stage. Verify the file before previewing properties it can reset.
  For authorized workspace routing changes use `qlab_edit_video_stage` or
  `qlab_edit_video_output_route` as applicable. Choose `keep_rendering`
  explicitly on Stage creation. Omission stores false. Check the saved value.
- **Avoid** assuming transparent means stopped. Inspect the eligible Fade target
  UUID and active opacity parameter. Plan the outgoing opacity, stop or reset
  action, starting opacity of the next cue and background between cues. An
  opacity fade cannot establish an individual Audio fade.
- **Check** cue health, file presence, Stage UUID, routing, geometry, timing,
  continuation and residual layers. Flag unavailable FX and device features.
  Verify embedded track ID, channels, audio patch and clock separately. Follow
  [saved cue settings](../../../docs/user/agent-workflows.md#saved-cue-settings-for-light-video-audio-and-mic)
  for track selection. Saved video inspection requires QLab 5.5.10/build 5510.
  Do not assume 5.6 archive support. Continuous 2D paths have no MCP setter
  here. Treat their end as indeterminate until stopped.
