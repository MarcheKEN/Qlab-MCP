# Rehearsal simulator

The standard MCP entrypoint has no rehearsal tools. The in-process test
registration in `qlab_mcp.rehearsal` accepts a single owner-selected workspace
UUID and direct-child Wait UUID. It requires a simulator to provide isolation,
cue state and run ownership. There is no live transport adapter or environment
switch. The test uses FastMCP discovery and tool calls.

A preview binds the exact Wait state for 15 seconds. A start attempt consumes
the confirmation before revalidation. Request a new preview after any failure.
The Wait must be idle and armed, with a duration greater than zero and at most ten seconds, zero waits, no
continuation, targets, routes or loops. No output-producing cue family is
admitted. Stop dispatches at most once to the exact cue for an owned run.
Reported state is simulator evidence. A native acknowledgement alone would
not prove execution or audio, video or light quality.

## Native test prerequisites and procedure

1. Establish exclusive ownership of an owner-designated isolated workspace
   and cue for the whole run, including stop. Verify version, exact workspace
   and cue UUID, direct parent, live inactivity, continuation and absence of
   routes, targets and triggers. Keep all physical and virtual outputs detached.
2. Prove that the integration can reject an intervening external start and
   distinguish an ambiguous reply from an owned run. Until this is proven,
   keep the native transport unavailable.
3. With owner authorization, exercise a single standalone Wait. Compare the
   playhead and unrelated cue activity before and after. Observe running and
   idle independently. Test expiration, duplicate start and stop, and loss of
   acknowledgement without resending either mutation automatically.
4. Confirm baseline state and remove only the test fixture. Stop if identity,
   isolation, ownership or cleanup cannot be verified.

See the [QLab 5 OSC dictionary](https://qlab.app/docs/v5/scripting/osc-dictionary-v5/)
for cue-specific start and stop. No native validation was performed for this prototype.
