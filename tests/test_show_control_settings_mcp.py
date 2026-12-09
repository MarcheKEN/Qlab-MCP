from __future__ import annotations

import asyncio
import json

from fastmcp import Client

import qlab_mcp.server as server_module
from qlab_mcp import show_control_settings, workspace_documents
from qlab_mcp.light_patch.archive import Archive
from test_show_control_settings import (
    MIDI_ID,
    NETWORK_ID,
    WORKSPACE_ID,
    show_control_workspace,
)


LIVE_NETWORK_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
LIVE_MIDI_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def _install_mcp_fixture(monkeypatch, tmp_path, source: bytes):
    state = {"source": source, "modified": False}
    row = {
        "workspace_id": WORKSPACE_ID,
        "name": "Synthetic workspace",
        "path": str(tmp_path / "synthetic.qlab5"),
        "modified": False,
        "edit_mode": True,
        "show_mode": False,
        "active_cue_ids": [],
    }

    monkeypatch.setattr(workspace_documents, "_local", lambda _reader: None)
    monkeypatch.setattr(
        workspace_documents,
        "_inventory",
        lambda *_args, **_kwargs: {
            "documents": [{**row, "modified": state["modified"]}],
        },
    )
    monkeypatch.setattr(
        show_control_settings,
        "_read_file",
        lambda _path: (state["source"], "stable-fixture-identity"),
    )

    class FakeReader:
        def get_workspace_settings(self, *, workspace_id, sections, profile, mode):
            assert mode == "summary"
            domain = sections[0]
            live_id = LIVE_NETWORK_ID if domain == "network" else LIVE_MIDI_ID
            return {
                "ok": True,
                "status": "ok",
                "partial": False,
                "workspace_id": workspace_id,
                "profile": profile,
                "sections": {
                    domain: {
                        "patches": [{
                            "name": f"Current OSC {domain}",
                            "uniqueID": live_id,
                        }],
                    },
                },
            }

        def get_workspace_setting_details(
            self, *, workspace_id, section, kind, ref, profile,
        ):
            live_id = LIVE_NETWORK_ID if section == "network" else LIVE_MIDI_ID
            return {
                "ok": True,
                "status": "ok",
                "partial": False,
                "workspace_id": workspace_id,
                "profile": profile,
                "details": {
                    "name": f"Current OSC {section}",
                    "uniqueID": live_id,
                    "requested_ref": ref,
                },
            }

    monkeypatch.setattr(server_module, "_reader", FakeReader)
    return state


def _call_tools(requests):
    async def call():
        async with Client(server_module.mcp) as client:
            results = []
            for name, arguments in requests:
                result = await client.call_tool(name, arguments)
                assert not result.is_error
                results.append(result.structured_content)
            return results

    return asyncio.run(call())


def _without_midi_uuid(source: bytes) -> bytes:
    archive = Archive(source)
    root_ref = archive.data["$top"]["root"]
    root = archive.mapping(root_ref)
    settings = archive.mapping(root["settings"])
    midi = archive.mapping(settings["MIDI"])
    patch_ref = archive.array(midi["midiPatches"])[0]
    patch = archive.mapping(patch_ref)
    patch.pop("uniqueID")
    midi["midiPatches"] = archive.make_array([archive.make_dict(patch)])
    settings["MIDI"] = archive.make_dict(midi)
    archive.data["$top"]["root"] = archive.replacing_mapping(
        root_ref, "settings", archive.make_dict(settings),
    )
    return archive.dump()


def test_mcp_network_and_midi_refs_preserve_saved_and_osc_provenance(
    monkeypatch, tmp_path,
):
    state = _install_mcp_fixture(monkeypatch, tmp_path, show_control_workspace())
    requests = [
        ("qlab_get_workspace_network_settings", {
            "workspace_id": WORKSPACE_ID, "ref": NETWORK_ID.lower(),
        }),
        ("qlab_get_workspace_network_settings", {
            "workspace_id": WORKSPACE_ID, "ref": "Show OSC",
        }),
        ("qlab_get_workspace_midi_settings", {
            "workspace_id": WORKSPACE_ID, "ref": MIDI_ID.lower(),
        }),
        ("qlab_get_workspace_midi_settings", {
            "workspace_id": WORKSPACE_ID, "ref": "Keys",
        }),
    ]

    network_by_id, network_by_name, midi_by_id, midi_by_name = _call_tools(requests)

    for result, patch_id, saved_name, live_id, domain in (
        (network_by_id, NETWORK_ID, "Show OSC", LIVE_NETWORK_ID, "network"),
        (network_by_name, NETWORK_ID, "Show OSC", LIVE_NETWORK_ID, "network"),
        (midi_by_id, MIDI_ID, "Keys", LIVE_MIDI_ID, "midi"),
        (midi_by_name, MIDI_ID, "Keys", LIVE_MIDI_ID, "midi"),
    ):
        assert result["ok"] is True
        configuration = result["data"]["saved_configuration"]
        assert configuration["selection_status"] == "matched"
        assert configuration["source"] == "saved_archive"
        assert configuration["freshness"] == "last_saved"
        assert configuration["patch"]["id"] == patch_id
        assert configuration["patch"]["name"] == saved_name
        assert configuration["status"] == "partial"
        assert result["data"]["detail"]["name"] == f"Current OSC {domain}"
        assert result["data"]["detail"]["uniqueID"] == live_id
        serialized = json.dumps(result)
        assert "secret-passcode" not in serialized
        assert "secret-plugin-data" not in serialized
        assert "9191" not in serialized

    state["modified"] = True
    dirty_result, = _call_tools([requests[0]])
    dirty = dirty_result["data"]["saved_configuration"]
    assert dirty["freshness"] == "possibly_stale"
    assert dirty["document_modified"] is True
    assert dirty["patch"]["id"] == NETWORK_ID


def test_mcp_absence_ambiguity_and_incomplete_identity_are_distinct(
    monkeypatch, tmp_path,
):
    state = _install_mcp_fixture(monkeypatch, tmp_path, show_control_workspace())
    missing_network = ("qlab_get_workspace_network_settings", {
        "workspace_id": WORKSPACE_ID, "ref": "Missing patch",
    })
    absent, = _call_tools([missing_network])
    assert absent["data"]["saved_configuration"]["selection_status"] == "not_found"

    state["source"] = show_control_workspace(network_total=129)
    capped, = _call_tools([missing_network])
    assert capped["data"]["saved_configuration"]["selection_status"] == "not_conclusive"
    assert any(
        item["code"] == "collection_truncated"
        for item in capped["data"]["saved_configuration"]["diagnostics"]
    )

    state["source"] = _without_midi_uuid(show_control_workspace())
    missing_midi = ("qlab_get_workspace_midi_settings", {
        "workspace_id": WORKSPACE_ID, "ref": "Missing patch",
    })
    incomplete, = _call_tools([missing_midi])
    assert incomplete["data"]["saved_configuration"]["selection_status"] == "not_conclusive"

    state["source"] = show_control_workspace(network_total=2)
    by_id, by_name = _call_tools([
        ("qlab_get_workspace_network_settings", {
            "workspace_id": WORKSPACE_ID, "ref": NETWORK_ID,
        }),
        ("qlab_get_workspace_network_settings", {
            "workspace_id": WORKSPACE_ID, "ref": "Show OSC",
        }),
    ])
    for result in (by_id, by_name):
        configuration = result["data"]["saved_configuration"]
        assert configuration["selection_status"] == "ambiguous"
        assert configuration["patch"] is None
        assert any(item["code"] == "ambiguous_ref" for item in configuration["diagnostics"])


def test_mcp_msc_counts_keep_known_total_separate_from_returned_entries(
    monkeypatch, tmp_path,
):
    state = _install_mcp_fixture(
        monkeypatch, tmp_path, show_control_workspace(msc_total=3),
    )
    request = ("qlab_get_workspace_midi_settings", {"workspace_id": WORKSPACE_ID})

    complete, = _call_tools([request])
    msc = complete["data"]["saved_configuration"]["msc_broadcast"]
    assert complete["data"]["overview"]["patches"][0]["name"] == "Current OSC midi"
    assert msc["destination_count"] == 3
    assert msc["returned_count"] == 3

    state["source"] = show_control_workspace(msc_total=258)
    truncated, = _call_tools([request])
    msc = truncated["data"]["saved_configuration"]["msc_broadcast"]
    assert msc["destination_count"] == 258
    assert msc["returned_count"] == 256
    assert len(msc["destinations"]) == 256

    state["source"] = show_control_workspace(msc_total=None)
    unknown, = _call_tools([request])
    msc = unknown["data"]["saved_configuration"]["msc_broadcast"]
    assert msc["destination_count"] is None
    assert msc["returned_count"] == 0
    assert unknown["data"]["saved_configuration"]["source"] == "saved_archive"
