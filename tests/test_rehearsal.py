import asyncio
from dataclasses import replace
from uuid import UUID

from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
import pytest

from qlab_mcp.rehearsal import WaitSnapshot, register_simulator_tools
from qlab_mcp.server import mcp


WORKSPACE, CUE, OTHER = (UUID(int=i) for i in (1, 2, 3))
READY = WaitSnapshot(WORKSPACE, CUE, "Wait", True, True, True, 0, 5, 0, 0,
                     False, False, False, False, None)


def test_production_entrypoint_does_not_register_rehearsal():
    async def case():
        async with Client(mcp) as client:
            assert not any(t.name.startswith("qlab_rehearsal_") for t in await client.list_tools())
    asyncio.run(case())


@pytest.mark.parametrize("change", [
    {"cue_id": OTHER}, {"isolated": None}, {"direct_child": False},
    {"cue_type": "Network"}, {"cue_type": "Group"}, {"cue_type": "MIDI"},
    {"cue_type": "Script"}, {"has_routes": None}, {"has_targets": True},
    {"continue_mode": 2}, {"loops": True}, {"duration": float("inf")},
])
def test_simulator_rejects_unproven_isolation(change):
    server = FastMCP()
    messages = []
    register_simulator_tools(server, WORKSPACE, CUE, lambda: replace(READY, **change),
                             lambda *args: messages.append(args))

    async def case():
        async with Client(server) as client:
            with pytest.raises(ToolError):
                await client.call_tool("qlab_rehearsal_start", args())
        assert not messages

    asyncio.run(case())


def args(**extra):
    return {"workspace_id": str(WORKSPACE), "cue_id": str(CUE), **extra}


def test_mcp_simulator_confirmation_dispatch_and_owned_stop():
    state = READY
    messages = []
    now = 0

    def dispatch(address, run):
        nonlocal state
        messages.append(address)
        state = replace(state, active=address.endswith("/start"),
                        run_id=run if address.endswith("/start") else None)

    server = FastMCP()
    register_simulator_tools(server, WORKSPACE, CUE, lambda: state, dispatch, clock=lambda: now)

    async def case():
        nonlocal now, state
        async with Client(server) as client:
            async def call(tool, **kw):
                result = await client.call_tool("qlab_rehearsal_" + tool, args(**kw))
                return result.structured_content

            async def preview():
                return (await call("start"))["confirm_token"]

            with pytest.raises(ToolError):
                await call("start", cue_id=str(OTHER))
            with pytest.raises(ToolError):
                await call("start", dry_run=False)
            token = await preview()
            now += 15
            with pytest.raises(ToolError):
                await call("start", dry_run=False, confirm_token=token)
            token = await preview()
            state = replace(READY, duration=6)
            with pytest.raises(ToolError):
                await call("start", dry_run=False, confirm_token=token)
            assert not messages
            token = await preview()
            result = await call("start", dry_run=False, confirm_token=token)
            assert result["status"] == "running" and result["source"] == "simulator"
            run = result["run_id"]
            assert (await call("status"))["status"] == "running"
            with pytest.raises(ToolError):
                await call("start", dry_run=False, confirm_token=token)
            with pytest.raises(ToolError):
                await call("stop", run_id="unowned")
            owned = state
            state = replace(state, run_id="external")
            assert (await call("stop", run_id=run))["status"] == "unowned_activity"
            state = owned
            assert (await call("stop", run_id=run))["status"] == "idle"
            assert (await call("stop", run_id=run))["status"] == "idle"
        prefix = f"/workspace/{WORKSPACE}/cue_id/{CUE}"
        assert messages == [prefix + "/start", prefix + "/stop"]

    asyncio.run(case())


@pytest.mark.parametrize("failure", ["disarmed", "unavailable", "different_identity"])
def test_failed_confirmation_cannot_be_reused_after_recovery(failure):
    state = READY
    messages = []

    def inspect():
        if state is None:
            raise ValueError("Simulator unavailable")
        return state

    server = FastMCP()
    register_simulator_tools(server, WORKSPACE, CUE, inspect, lambda *a: messages.append(a),
                             clock=lambda: 0)

    async def case():
        nonlocal state
        async with Client(server) as client:
            start = "qlab_rehearsal_start"
            plan = await client.call_tool(start, args())
            confirm = args(dry_run=False, confirm_token=plan.structured_content["confirm_token"])
            state = {
                "disarmed": replace(READY, armed=False),
                "different_identity": replace(READY, cue_id=OTHER),
                "unavailable": None,
            }[failure]
            with pytest.raises(ToolError):
                await client.call_tool(start, confirm)
            state = READY
            with pytest.raises(ToolError, match="confirmation invalid"):
                await client.call_tool(start, confirm)
            assert not messages

    asyncio.run(case())
