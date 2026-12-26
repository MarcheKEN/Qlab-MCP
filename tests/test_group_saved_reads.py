"""Only saved Group curves can repeat. The live cue, file and document stay fresh."""
from types import SimpleNamespace

import pytest

from qlab_mcp import saved_cue_settings as saved, workspace_documents as docs
from qlab_mcp.light_patch import reader as files
from qlab_mcp.light_patch.archive import Archive
from qlab_mcp.qlab import QLabReader
from qlab_mcp.runtime.read_cache import ReadCache, invalidate_workspace_reads
from test_light_group_cue_tools import FIRST, OTHER, WS, fixture
from test_playlist_crossfade_archive import playlist_workspace


def group_source(trajectory=1):
    outer = Archive(playlist_workspace())
    outer.data["$top"]["root"] = outer.replacing_mapping(
        outer.data["$top"]["root"], "uniqueID", outer.add(WS))
    carrier = outer.ref(outer.mapping(outer.data["$top"]["root"])["cueLists"])
    cues = Archive(carrier["NS.data"])
    group = cues.ref(cues.array(cues.root)[0])
    group["uniqueID"] = FIRST
    cues.ref(group["playlistInFade"])["fadeType"] = trajectory
    carrier["NS.data"] = cues.dump()
    return outer.dump()


@pytest.fixture
def group_reader(monkeypatch):
    osc = fixture(mode=6)
    osc.config.cache_ttl = 10
    osc.config.host = "127.0.0.1"
    osc.cell_values[FIRST]["fadeAndStopOthers"] = 0
    reader = QLabReader(osc)
    reader._read_cache = ReadCache()
    row = dict(workspace_id=WS, name="Test", path="/tmp/Group.qlab5", modified=False,
               active_cue_ids=[], edit_mode=True, show_mode=False)
    state = SimpleNamespace(row=row, data=group_source(), documents=0, reads=0, decodes=0)
    original = saved.inspect_saved_cue

    def inventory(_):
        state.documents += 1
        return {"documents": [dict(row)]}

    def read(_):
        state.reads += 1
        return state.data, (1, 2, len(state.data), 4)

    def decode(*args, **kwargs):
        state.decodes += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(docs, "_inventory", inventory)
    monkeypatch.setattr(files, "_read_file", read)
    monkeypatch.setattr(saved, "inspect_saved_cue", decode)
    return reader, state


def test_group_reuses_only_verified_curves(group_reader):
    reader, state = group_reader
    first = reader.get_group_cue_details(WS, FIRST)
    assert first.ok and first.saved_settings.status == "ready"
    reference = first.model_dump()
    first.saved_settings.settings.playlist_curves.clear()
    assert reader.get_group_cue_details(WS, FIRST).model_dump() == reference
    state.row["modified"] = True
    reader.client.children[FIRST] = []
    reader.client.cell_values[FIRST]["isChildFlagged"] = True
    latest = reader.get_group_cue_details(WS, FIRST)
    assert latest.contents.children == [] and latest.group.isChildFlagged is True
    assert latest.saved_settings.freshness == "possibly_stale"
    assert state.decodes == 1 and state.documents == state.reads == 6


def test_group_detects_new_bytes_even_with_same_file_metadata(group_reader):
    reader, state = group_reader
    before = reader.get_group_cue_details(WS, FIRST).saved_settings
    changed = group_source(2)
    assert len(changed) == len(state.data)
    state.data = changed
    after = reader.get_group_cue_details(WS, FIRST).saved_settings
    assert before.sha256 != after.sha256
    assert before.settings.playlist_curves["in"]["trajectory_type"] == 1
    assert after.settings.playlist_curves["in"]["trajectory_type"] == 2
    assert state.decodes == 2


def test_group_document_and_file_still_checked_on_hit(group_reader, monkeypatch):
    reader, state = group_reader
    assert reader.get_group_cue_details(WS, FIRST).saved_settings.status == "ready"
    original = files._read_file

    def drift(path):
        data, info = original(path)
        return (data + b"changed", info) if state.reads == 4 else (data, info)

    monkeypatch.setattr(files, "_read_file", drift)
    result = reader.get_group_cue_details(WS, FIRST).saved_settings
    assert result.status == "changed_during_read" and result.settings.playlist_curves is None
    state.row["workspace_id"] = OTHER
    result = reader.get_group_cue_details(WS, FIRST).saved_settings
    assert result.status == "unavailable" and result.settings.playlist_curves is None
    assert state.decodes == 1


def test_group_cache_obeys_scope_profile_ttl_and_write_invalidation(group_reader):
    reader, state = group_reader
    reader.get_group_cue_details(WS, FIRST)
    invalidate_workspace_reads(reader, OTHER)
    reader.get_group_cue_details(WS, FIRST)
    assert state.decodes == 1
    invalidate_workspace_reads(reader, WS.lower())
    reader.get_group_cue_details(WS, FIRST)
    assert state.decodes == 2
    reader.get_group_cue_details(WS, FIRST, profile="technical")
    reader.client.config.cache_ttl = 0
    reader.get_group_cue_details(WS, FIRST)
    assert state.decodes == 4


def test_group_partial_projection_is_never_reused(group_reader):
    reader, state = group_reader
    state.data = group_source(5)
    for _ in range(2):
        result = reader.get_group_cue_details(WS, FIRST)
        assert result.saved_settings.status == "partial"
    assert state.decodes == 2


def test_only_small_projection_survives_until_expiry(group_reader, monkeypatch):
    from qlab_mcp.runtime import read_cache

    reader, state = group_reader
    clock = SimpleNamespace(now=0)
    monkeypatch.setattr(read_cache, "time", SimpleNamespace(monotonic=lambda: clock.now))
    reader.get_group_cue_details(WS, FIRST)
    entries = [item.value for key, item in reader._read_cache._entries.items() if key[2] == "saved-group"]
    assert len(entries) == 1 and set(entries[0]["settings"]) == {"playlist_curves"}
    assert "path" not in entries[0] and state.data not in entries[0].values()
    clock.now = 9
    reader.get_group_cue_details(WS, FIRST)
    assert state.decodes == 1
    clock.now = 10
    reader.get_group_cue_details(WS, FIRST)
    assert state.decodes == 2


def test_oversize_saved_projection_is_not_retained(group_reader, monkeypatch):
    from qlab_mcp.cues.limits import MAX_SENSITIVE_CUE_RESPONSE_BYTES

    reader, state = group_reader
    original = saved.inspect_saved_cue

    def large(*args, **kwargs):
        raw = original(*args, **kwargs)
        raw["settings"]["playlist_curves"]["in"]["extra"] = "x" * MAX_SENSITIVE_CUE_RESPONSE_BYTES
        return raw

    monkeypatch.setattr(saved, "inspect_saved_cue", large)
    reader.get_group_cue_details(WS, FIRST)
    assert state.decodes == 1
    assert all(key[2] != "saved-group" for key in reader._read_cache._entries)
