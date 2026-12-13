---
name: qlab-video-authoring
description: Prepare or review QLab Video, Camera and Text cues, opacity fades, projection Stages, routing, embedded audio and transitions with the MCP.
---

# QLab Video authoring

Use [workspace authoring](../qlab-workspace-authoring/SKILL.md) and
[Video cue editing](../../../docs/user/agent-workflows.md#edit-video-camera-and-text-cues).

- **Prefer** verifying the cue, its eligible Fade target UUID and active
  opacity parameter. Read media, layer, Stage, region, route and intended
  device. Treat embedded audio track, clock and patch as separate decisions.
- **Avoid** assuming transparent means stopped or that a route assignment
  proves a physical image. Plan the outgoing opacity, stop or reset action,
  next starting opacity and intended background between cues. An opacity
  fade does not establish a supported individual audio fade.
- **Check** the outgoing and incoming cue state, Fade activation, continuation,
  residual layers and exact Stage settings. On Stage creation specify
  `keep_rendering` when needed. Omission stores false. Saved video inspection
  is gated to QLab 5.5.10/build 5510. Verify the installed version and tool
  capabilities before inferring archive or QLab 5.6 support.
