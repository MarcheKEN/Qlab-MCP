"""Experimental rehearsal tools for an in-process simulator only.

There is deliberately no production registration, environment switch, OSC
client adapter, or way to supply a transport through MCP.
"""

from dataclasses import dataclass
import math
import secrets
from threading import Lock
from time import monotonic
from typing import Callable
from uuid import UUID


@dataclass(frozen=True)
class WaitSnapshot:
    workspace_id: UUID
    cue_id: UUID
    cue_type: str
    isolated: bool
    direct_child: bool
    armed: bool
    continue_mode: int
    duration: float
    pre_wait: float
    post_wait: float
    has_targets: bool
    has_routes: bool
    loops: bool
    active: bool
    run_id: str | None


def register_simulator_tools(
    mcp, workspace: UUID, cue: UUID,
    inspect: Callable[[], WaitSnapshot],
    dispatch: Callable[[str, str], None],
    *,
    clock=monotonic,
):
    """Register tools on an explicitly constructed simulator session.

    The simulator must serialize workspace changes with dispatch and provide
    run ownership. Native QLab has no such integration here.
    """
    prefix = f"/workspace/{workspace}/cue_id/{cue}"
    lock = Lock()
    pending = None
    run = None
    stopping = False

    def snapshot(workspace_id, cue_id):
        if (workspace_id, cue_id) != (workspace, cue):
            raise ValueError("Rehearsal workspace or cue is not allowlisted")
        state = inspect()
        if (state.workspace_id, state.cue_id) != (workspace, cue):
            raise ValueError("Simulator returned a different identity")
        return state

    def validate(state):
        if not (
            state.cue_type == "Wait"
            and state.isolated is True and state.direct_child is True
            and state.armed is True and type(state.continue_mode) is int
            and state.continue_mode == 0
            and type(state.duration) in (float, int)
            and math.isfinite(state.duration) and 0 < state.duration <= 10
            and type(state.pre_wait) in (int, float) and state.pre_wait == 0
            and type(state.post_wait) in (int, float) and state.post_wait == 0
            and state.has_targets is False and state.has_routes is False
            and state.loops is False and state.active is False and state.run_id is None
        ):
            raise ValueError("Expected an idle, isolated, finite Wait with no links or routes")

    def evidence(state):
        if state.active is False:
            return "idle"
        if state.active is True:
            return "running" if run is not None and state.run_id == run else "unowned_activity"
        return "unknown"

    @mcp.tool
    def qlab_rehearsal_start(workspace_id: UUID, cue_id: UUID, dry_run: bool = True,
                             confirm_token: str | None = None) -> dict:
        """Preview or start the simulator's one allowlisted Wait cue."""
        nonlocal pending, run, stopping
        with lock:
            authorized = pending
            if not dry_run:
                # A failed inspection must not leave the same confirmation usable.
                pending = None
            state = snapshot(workspace_id, cue_id)
            validate(state)
            if dry_run:
                token = secrets.token_urlsafe(24)
                pending = (token, clock() + 15, state)
                return {"status": "planned", "confirm_token": token, "source": "simulator"}
            if (authorized is None or confirm_token != authorized[0]
                    or clock() >= authorized[1] or state != authorized[2]):
                raise ValueError("Rehearsal confirmation invalid, expired or changed")
            run = secrets.token_urlsafe(24)
            stopping = False
            dispatch(f"{prefix}/start", run)
            return {"status": evidence(snapshot(workspace_id, cue_id)), "run_id": run,
                    "source": "simulator"}

    @mcp.tool
    def qlab_rehearsal_status(workspace_id: UUID, cue_id: UUID) -> dict:
        """Observe simulator execution state for the exact cue."""
        with lock:
            return {"status": evidence(snapshot(workspace_id, cue_id)), "source": "simulator"}

    @mcp.tool
    def qlab_rehearsal_stop(workspace_id: UUID, cue_id: UUID, run_id: str) -> dict:
        """Stop the owned simulated run at most once."""
        nonlocal stopping
        with lock:
            state = snapshot(workspace_id, cue_id)
            if run is None or run_id != run:
                raise ValueError("Rehearsal run does not belong to this session")
            if evidence(state) == "running" and not stopping:
                stopping = True
                dispatch(f"{prefix}/stop", run)
                state = snapshot(workspace_id, cue_id)
            return {"status": evidence(state), "source": "simulator"}
