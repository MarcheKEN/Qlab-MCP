"""Regressions for signed, indexed family editing."""
from types import SimpleNamespace
from uuid import UUID
from copy import deepcopy
import pytest
from qlab_mcp.write import remaining, control
from test_control_cue_writes import Reader, WS, START, MEMO, TARGET

@pytest.fixture
def reader(monkeypatch):
    monkeypatch.setattr(control, 'check_write_readiness', lambda *a: {'ok': True})
    monkeypatch.setattr(control, 'ensure_write_ready', lambda *a: None)
    r = Reader()
    r.archive_digest = 'fixture-archive'
    r.audio_limits = {'minimum': -60, 'maximum': 12}

    def saved_owner(reader, workspace_id, cue_id, object_ids):
        row = reader.values[cue_id]
        map_id = row.get('audioMap/uniqueID', '')
        owned = {str(item.get('uniqueID', item.get('id', ''))).upper() for item in row.get('objects', [])}
        if map_id not in ('', None) or not set(object_ids) <= owned:
            raise ValueError('Fixture archive does not prove direct cue ownership.')
        return {'source': 'saved_archive', 'workspace_id': workspace_id, 'cue_id': cue_id,
                'cue_type': row.get('type', 'Audio'), 'audio_map_id': '',
                'object_ids': sorted(object_ids), 'ownership': 'direct_cue_collection',
                'sha256': reader.archive_digest, 'freshness': 'last_saved'}

    from qlab_mcp import saved_cue_settings
    monkeypatch.setattr(saved_cue_settings, 'read_saved_cue_object_ownership', saved_owner)
    original = r._request
    patch = str(UUID(int=100)).upper()
    def request(address, *args, **kwargs):
        if address.endswith("settings/audio/patchList"):
            return SimpleNamespace(data=[{"uniqueID": patch}])
        if address.endswith("settings/audio/patchID/" + patch):
            return SimpleNamespace(data={"uniqueID": patch, "cueOutputChannels": 2})
        if address.endswith("settings/audio/minVolume"):
            return SimpleNamespace(data=r.audio_limits['minimum'])
        if address.endswith("settings/audio/maxVolume"):
            return SimpleNamespace(data=r.audio_limits['maximum'])
        return original(address, *args, **kwargs)
    r._request = request
    for uid in (START, MEMO):
        r.values[uid].update(type='Audio', rate=1.0, numChannelsIn=2, fileTarget='/tmp/example.wav', audioOutputPatchID=patch,
                             levels=[[0,0,0],[0,0,-60],[0,-60,0]], sliderLevels=[0,0,0],
                             **{'level/1/1': 0, 'level/2/2': 0})
    return r

def test_specific_and_trigger_share_confirmation(reader):
    items=[{'cue_id': START, 'properties': {'rate': 2, 'duckOthers': True}}]
    p=remaining.edit_remaining_cues(reader, WS, items, True, family='audio')
    assert p['ok'], p
    assert len(p['results'][0]['planned_operations'])==2
    items[0]['confirm_gates']=[x['confirm_token'] for x in p['results'][0]['planned_operations']]
    assert remaining.edit_remaining_cues(reader, WS, items, False, family='audio')['ok']
    assert len(reader.setters)==2
    assert not remaining.edit_remaining_cues(reader, WS, items, False, family='audio')['ok']

def test_multiple_indexed_only(reader):
    items=[{'cue_id':START,'operations':[
        {'property':'level','args':{'inChannel':1,'outChannel':1,'decibel':-6}},
        {'property':'level','args':{'inChannel':2,'outChannel':2,'decibel':-3}}]}]
    p=remaining.edit_remaining_cues(reader,WS,items,True,family='audio')
    assert p['ok'],p
    items[0]['confirm_gates']=[x['confirm_token'] for x in p['results'][0]['planned_operations']]
    assert remaining.edit_remaining_cues(reader,WS,items,False,family='audio')['ok']
    assert len(reader.setters)==2


@pytest.mark.parametrize('value,minimum,maximum', [(-60, -60, 12), (-61, -60, 12), (-1, -60, -3)])
def test_audio_cue_level_outside_workspace_limits_is_blocked(reader, value, minimum, maximum):
    reader.audio_limits.update(minimum=minimum, maximum=maximum)
    item = {'cue_id': START, 'operations': [
        {'property': 'level', 'args': {'inChannel': 1, 'outChannel': 1, 'decibel': value}}
    ]}
    result = remaining.edit_remaining_cues(reader, WS, [item], True, family='audio')
    assert not result['ok'] and not reader.setters


def test_audio_cue_limit_change_invalidates_confirmation(reader):
    items = confirmed(reader, [{'cue_id': START, 'operations': [
        {'property': 'level', 'args': {'inChannel': 1, 'outChannel': 1, 'decibel': -3}}
    ]}])
    reader.audio_limits['minimum'] = -80
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='audio')
    assert not result['ok'] and not reader.setters


@pytest.mark.parametrize('count', [1, 10, 50])
def test_cue_batch_reads_volume_limits_once_per_preflight_phase(reader, count):
    template = deepcopy(reader.values[START])
    ids = [str(UUID(int=1000 + i)).upper() for i in range(count)]
    for i, uid in enumerate(ids):
        reader.values[uid] = dict(deepcopy(template), uniqueID=uid, number=str(1000 + i))
    original = reader._request
    calls = []
    def counted(address, *args, **kwargs):
        if address.endswith(('settings/audio/minVolume', 'settings/audio/maxVolume')):
            calls.append(address)
        return original(address, *args, **kwargs)
    reader._request = counted
    items = [{'cue_id': uid, 'properties': {'level': {
        'inChannel': 1, 'outChannel': 1, 'decibel': -3}}} for uid in ids]
    plan = remaining.edit_remaining_cues(reader, WS, items, True, family='audio')
    assert plan['ok'] and len(calls) == 2
    for item, result in zip(items, plan['results'], strict=True):
        item['confirm_gates'] = [op['confirm_token'] for op in result['planned_operations']]
    calls.clear()
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='audio')
    assert result['ok'] and len(calls) == 4 + 2 * count


def test_cue_batch_rechecks_limits_before_execution(reader):
    items = confirmed(reader, [{'cue_id': START, 'properties': {'level': {
        'inChannel': 1, 'outChannel': 1, 'decibel': -3}}}])
    original = reader._request
    reads = []
    def changed(address, *args, **kwargs):
        if address.endswith('settings/audio/minVolume'):
            reads.append(address)
            if len(reads) == 2:
                reader.audio_limits['minimum'] = -80
        return original(address, *args, **kwargs)
    reader._request = changed
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='audio')
    assert not result['ok'] and not reader.setters


def test_cue_batch_rechecks_limits_before_each_setter(reader):
    items = confirmed(reader, [
        {'cue_id': uid, 'properties': {'level': {
            'inChannel': 1, 'outChannel': 1, 'decibel': -3}}}
        for uid in (START, MEMO)
    ])
    original = reader._request
    def changed(address, *args, **kwargs):
        result = original(address, *args, **kwargs)
        if args and address.endswith('/level/1/1'):
            reader.audio_limits['minimum'] = -80
        return result
    reader._request = changed
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='audio')
    assert not result['ok'] and len(reader.setters) == 1
    assert result['results'][1]['executed_operations'] == []


def test_audio_cue_silence_uses_verified_numeric_floor(reader):
    item = {'cue_id': START, 'operations': [
        {'property': 'level', 'args': {'inChannel': 1, 'outChannel': 1, 'decibel': '-inf'}}
    ]}
    result = remaining.edit_remaining_cues(reader, WS, [item], True, family='audio')
    assert result['ok'] and not reader.setters
    assert result['results'][0]['planned_operations'][0]['confirm_token']

def confirmed(reader, items, family='audio'):
    plan = remaining.edit_remaining_cues(reader, WS, items, True, family=family)
    assert plan['ok'], plan
    for item, result in zip(items, plan['results'], strict=True):
        item['confirm_gates'] = [p['confirm_token'] for p in result['planned_operations']]
    return items

@pytest.mark.parametrize('failure,count,ok', [('prepare',0,False),('timeout',2,True),('mismatch',1,False)])
def test_specific_failure_never_retries_and_stops(reader,failure,count,ok):
    items=confirmed(reader,[{'cue_id':START,'properties':{'rate':2}}, {'cue_id':MEMO,'properties':{'rate':2}}])
    reader.fail=failure
    result=remaining.edit_remaining_cues(reader,WS,items,False,family='audio')
    assert result['ok'] is ok and len(reader.setters)==count
    if not ok:
        assert result['results'][1]['executed_operations']==[]

@pytest.mark.parametrize('change', ['baseline','dependency','expired','forged'])
def test_stale_specific_tokens_block_all_setters(reader,monkeypatch,change):
    items=confirmed(reader,[{'cue_id':START,'properties':{'rate':2}}])
    if change=='baseline':reader.values[START]['rate']=1.5
    elif change=='dependency':reader.values[START]['fileTarget']='/tmp/other.wav'
    elif change=='expired':
        original=control.time.time
        monkeypatch.setattr(control.time,'time',lambda:original()+301)
    else:items[0]['confirm_gates'][0]+='tampered'
    assert not remaining.edit_remaining_cues(reader,WS,items,False,family='audio')['ok']
    assert not reader.setters

@pytest.mark.parametrize('items',[
    [{'cue_id':START,'properties':{'level':{'inChannel':1,'outChannel':1,'decibel':0}},'operations':[{'property':'level','args':{'inChannel':1,'outChannel':1,'decibel':1}}]}],
    [{'cue_id':START,'properties':{'fileTarget':'/tmp/missing.wav','rate':2}}],
    [{'cue_id':START,'operations':[{'property':'level','args':{'inChannel':3,'outChannel':1,'decibel':0}}]}],
])
def test_conflicts_and_missing_bounds_no_writes(reader,items):
    try:result=remaining.edit_remaining_cues(reader,WS,items,False,family='audio')
    except ValueError:result={'ok':False}
    assert not result['ok'] and not reader.setters

def test_fifty_cues_and_budget(reader,monkeypatch):
    items=[]
    for n in range(200,250):
        uid=str(UUID(int=n)).upper()
        reader.values[uid]={**reader.values[START],'uniqueID':uid,'number':str(n)}
        items.append({'cue_id':uid,'properties':{'rate':2}})
    confirmed(reader,items)
    result=remaining.edit_remaining_cues(reader,WS,items,False,family='audio')
    assert result['updated_count']==50 and len(reader.setters)==50
    reader.setters.clear()
    items=confirmed(reader,[{'cue_id':START,'properties':{'rate':2}}])
    ticks=iter([0,0,100])
    monkeypatch.setattr(control.time,'monotonic',lambda:next(ticks,100))
    assert not remaining.edit_remaining_cues(reader,WS,items,False,family='audio')['ok']
    assert not reader.setters

@pytest.mark.parametrize('properties,mode,status,ok',[
    ({'note':61,'velocity':50},1,1,True),({'pitchBend':8192},1,1,False),
    ({'endValue':200},1,3,False),({'byteCombo':8192},1,6,True),
    ({'rawString':'43 10 7f'},3,1,False),({'rawString':'F0 43 F7'},3,1,False),
    ({'command':1},2,1,True),({'command':127},2,1,False),
    ({'controlValue':2},2,1,False)])
def test_midi_modes(reader,properties,mode,status,ok):
    reader.values[START].update(type='MIDI',messageType=mode,status=status,byte1=60,byte2=64,byteCombo=1,endValue=0,rawString='43 10 01',command=2,controlValue=1)
    result=remaining.edit_remaining_cues(reader,WS,[{'cue_id':START,'properties':properties}],True,family='midi')
    assert result['ok'] is ok, result['results']
    assert not reader.setters

@pytest.mark.parametrize('text,fmt,valid', [('0:01:00:00',7,False),('0:10:00:00',7,True),('1:00:00:24',0,False),('1:00:00:23',0,True)])
def test_timecode_format_validation(text,fmt,valid):
    if valid:assert remaining._time_seconds(text,fmt)>=0
    else:
        with pytest.raises(ValueError):remaining._time_seconds(text,fmt)

def test_inspections_are_bounded_and_read_only(reader):
    from qlab_mcp.cues.audio import AudioCueDetailsResult,AudioCueSummary
    result=AudioCueDetailsResult(workspace_id=WS,cue_id=START,identity=AudioCueSummary(uniqueID=START,type='Audio'))
    inspected=remaining.inspect(reader,result,[{'property':'level','args':{'inChannel':1,'outChannel':1}}])
    assert inspected.inspection_values=={'level/1/1':0} and not reader.setters
    reader.values[START]['level/1/1'] = -6
    fresh = AudioCueDetailsResult(workspace_id=WS, cue_id=START, identity=AudioCueSummary(uniqueID=START, type='Audio'))
    remaining.inspect(reader, fresh, [{'property': 'level', 'args': {'inChannel': 1, 'outChannel': 1}}])
    assert fresh.inspection_values == {'level/1/1': -6} and not reader.setters
    with pytest.raises(ValueError):remaining.inspect(reader,result,[{'property':'level','args':{'inChannel':1,'outChannel':1,'decibel':0}}])

def slice_reader(reader):
    reader.values[START].update(startTime=0,endTime=10,sliceMarkers=[{'time':2,'playCount':1},{'time':5,'playCount':1}], **{'sliceMarker/0/playCount':1,'sliceMarker/1/playCount':1})
    original=reader._request
    def request(address,*args,**kwargs):
        response=original(address,*args,**kwargs)
        if args and '/sliceMarker/' in address:
            index=int(address.split('/sliceMarker/')[1].split('/')[0])
            reader.values[START]['sliceMarkers'][index]['playCount']=args[0]
        return response
    reader._request=request
    return reader

def test_multiple_slices_validate_whole_inventory(reader):
    slice_reader(reader)
    items=confirmed(reader,[{'cue_id':START,'operations':[
        {'property':'sliceMarker/playCount','args':{'index':0,'playCount':2}},
        {'property':'sliceMarker/playCount','args':{'index':1,'playCount':3}}]}])
    result=remaining.edit_remaining_cues(reader,WS,items,False,family='audio')
    assert result['ok'],result['results']
    assert reader.values[START]['sliceMarkers']==[{'time':2,'playCount':2},{'time':5,'playCount':3}]

def test_slice_scalar_match_cannot_hide_other_marker_change(reader):
    slice_reader(reader)
    items=confirmed(reader,[{'cue_id':START,'operations':[
        {'property':'sliceMarker/playCount','args':{'index':0,'playCount':2}},
        {'property':'sliceMarker/playCount','args':{'index':1,'playCount':3}}]}])
    original=reader._request
    def corrupt(address,*args,**kwargs):
        response=original(address,*args,**kwargs)
        if args:reader.values[START]['sliceMarkers'][1]['time']=6
        return response
    reader._request=corrupt
    result=remaining.edit_remaining_cues(reader,WS,items,False,family='audio')
    assert not result['ok'] and len(reader.setters)==1

@pytest.mark.parametrize('property_name,value', [('rate',2),('rotation',20),('quaternion',[0,0,0,1])])
def test_fade_invalid_geometry_modes_block(reader,property_name,value):
    from test_control_cue_writes import TARGET
    reader.values[START].update(type='Fade',cueTargetID=TARGET,patchTargetID='',targetMode=0,
        doOpacity=True,doRate=True,doRotation=True,doScale=True,doTranslation=True,geoMode=1,rotationType=0,levelsMode=0,
        rate=1,rotation=0,quaternion=[0,0,0,1])
    reader.values[TARGET].update(type='Video')
    result=remaining.edit_remaining_cues(reader,WS,[{'cue_id':START,'properties':{property_name:value}}],True,family='fade')
    assert not result['ok'] and not reader.setters


@pytest.mark.parametrize('property_name,value', [('rate', 2), ('doRate', False)])
def test_fade_rate_controls_for_existing_audio_target_are_blocked(reader, property_name, value):
    reader.values[START].update(type='Fade', cueTargetID=TARGET, currentCueTargetID=TARGET,
        tempCueTargetID='', patchTargetID='', targetMode=0,
        geoMode=0, doOpacity=True, doRate=True, doRotation=False, doScale=False, doTranslation=False,
        rotationType=1, levelsMode=0, rate=1)
    reader.values[TARGET].update(type='Audio', isBroken=False, isWarning=False, isRunning=False, isPaused=False)
    result = remaining.edit_remaining_cues(reader, WS, [{'cue_id': START,
        'properties': {property_name: value}}], True, family='fade')
    assert not result['ok'] and not reader.setters


def test_fade_rate_remains_available_for_video_target(reader):
    reader.values[START].update(type='Fade', cueTargetID=TARGET, currentCueTargetID=TARGET,
        tempCueTargetID='', patchTargetID='', targetMode=0,
        geoMode=0, doOpacity=False, doRate=True, doRotation=False, doScale=False, doTranslation=False,
        rotationType=1, levelsMode=0, rate=1)
    reader.values[TARGET].update(type='Video', isBroken=False, isWarning=False, isRunning=False, isPaused=False)
    result = remaining.edit_remaining_cues(reader, WS, [{'cue_id': START,
        'properties': {'rate': 2}}], True, family='fade')
    assert result['ok'] and not reader.setters


@pytest.fixture
def fade_reader(reader):
    reader.values[START].update(type='Fade', armed=False, allowsEditingDuration=True,
        targetMode=0, cueTargetID=TARGET, currentCueTargetID=TARGET, tempCueTargetID='',
        patchTargetID='', levelsMode=0, geoMode=0, rotationType=1,
        stopTargetWhenDone=True, doLevel=[[True]], doRate=False, doOpacity=False,
        doRotation=False, doScale=False, doTranslation=False)
    reader.values[TARGET].update(type='Audio', armed=False)
    return reader


@pytest.mark.parametrize('override', [
    {'targetMode': False}, {'targetMode': 2}, {'cueTargetID': 'bad', 'currentCueTargetID': 'bad'},
    {'tempCueTargetID': None}, {'currentCueTargetID': None}, {'currentCueTargetID': MEMO},
    {'currentCueTargetID': MEMO, 'tempCueTargetID': MEMO},
])
def test_fade_needs_an_unambiguous_target_before_confirmation(fade_reader, override):
    fade_reader.values[START].update(override)
    items = [{'cue_id': START, 'properties': {'stopTargetWhenDone': False}}]
    result = remaining.edit_remaining_cues(fade_reader, WS, items, True, family='fade')
    assert not result['ok'] and not result['results'][0]['planned_operations']
    assert not fade_reader.setters


def test_fade_temporary_target_invalidates_confirmation_even_if_same_id(fade_reader):
    items = confirmed(fade_reader, [{'cue_id': START, 'properties': {'stopTargetWhenDone': False}}], 'fade')
    fade = fade_reader.values[START]
    fade['tempCueTargetID'] = fade['cueTargetID']
    result = remaining.edit_remaining_cues(fade_reader, WS, items, False, family='fade')
    assert not result['ok'] and not fade_reader.setters


@pytest.mark.parametrize('drifted', [
    {'tempCueTargetID': MEMO, 'currentCueTargetID': MEMO},
    {'targetMode': 0.000001}, {'cueTargetID': MEMO}, {'currentCueTargetID': None},
])
def test_fade_target_drift_after_setter_stops_batch(fade_reader, drifted):
    items = confirmed(fade_reader, [{'cue_id': START, 'properties': {'stopTargetWhenDone': False, 'duration': 3}}], 'fade')
    request = fade_reader._request
    def drift(address, *args, **kwargs):
        response = request(address, *args, **kwargs)
        if args:
            fade_reader.values[START].update(drifted)
        return response
    fade_reader._request = drift
    result = remaining.edit_remaining_cues(fade_reader, WS, items, False, family='fade')
    assert result['status'] == 'partial_failed' and len(fade_reader.setters) == 1
    assert result['results'][0]['status'] == 'verification_inconclusive'


@pytest.mark.parametrize('follows', [True, False])
def test_fade_visual_assignment_verifies_effective_target(fade_reader, follows):
    fade_reader.values[START].update(cueTargetID='', currentCueTargetID='', doLevel=[[False]], doOpacity=True)
    fade_reader.values[TARGET]['type'] = 'Video'
    items = confirmed(fade_reader, [{'cue_id': START, 'properties': {'cueTargetID': TARGET}}], 'fade')
    request = fade_reader._request
    def assign(address, *args, **kwargs):
        response = request(address, *args, **kwargs)
        if args and follows:
            fade_reader.values[START]['currentCueTargetID'] = TARGET
        return response
    fade_reader._request = assign
    result = remaining.edit_remaining_cues(fade_reader, WS, items, False, family='fade')
    assert result['ok'] is follows and len(fade_reader.setters) == 1
    assert result['results'][0]['after']['currentCueTargetID'] == (TARGET if follows else '')


def test_fade_can_select_a_healthy_dormant_visual_target(fade_reader):
    fade_reader.values[START].update(targetMode=1, currentCueTargetID='', patchTargetID=str(UUID(int=100)),
        doLevel=[[False]], doOpacity=True)
    fade_reader.values[TARGET]['type'] = 'Video'
    items = confirmed(fade_reader, [{'cue_id': START, 'properties': {'targetMode': 0}}], 'fade')
    request = fade_reader._request
    def select(address, *args, **kwargs):
        response = request(address, *args, **kwargs)
        if args:
            fade_reader.values[START]['currentCueTargetID'] = TARGET
        return response
    fade_reader._request = select
    result = remaining.edit_remaining_cues(fade_reader, WS, items, False, family='fade')
    assert result['ok'] and fade_reader.setters == [(START, 'targetMode', (0,))]


def test_level_readback_accepts_qlab_quantization():
    assert remaining.matches('level/1/1', -2.999948263168335, -3, {}, None, WS, START)
    assert not remaining.matches('level/1/1', -2.99, -3, {}, None, WS, START)


@pytest.fixture
def timecode_reader(reader):
    reader.values[START].update(type='Timecode', outputType=0, framerate=6,
        startTime='1:00:00:00', endTime='2:00:00:00', ltcChannel=1, midiPatchID=str(UUID(int=101)))
    return reader


@pytest.mark.parametrize('mode', [0, 1])
def test_timecode_output_switch_verifies_destination_once(timecode_reader, mode):
    reader = timecode_reader
    reader.values[START]['outputType'] = 1 - mode
    items = confirmed(reader, [{'cue_id': START, 'properties': {'outputType': mode}}], 'timecode')
    assert not reader.setters
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='timecode')
    assert result['ok'], result['results']
    after = result['results'][0]['after']['selector_effects']
    assert after['outputType'] == mode
    patch = 'audioOutputPatchID' if mode else 'midiPatchID'
    assert after[patch] == reader.values[START][patch]
    assert reader.setters == [(START, 'outputType', (mode,))]


@pytest.mark.parametrize('field', ['audioOutputPatchID', 'midiPatchID', 'ltcChannel', 'startTime'])
def test_timecode_output_requires_complete_snapshot(timecode_reader, field):
    reader = timecode_reader
    del reader.values[START][field]
    plan = remaining.edit_remaining_cues(reader, WS, [{'cue_id': START, 'properties': {'outputType': 1}}],
                                        True, family='timecode')
    assert plan['status'] == 'preflight_failed' and not reader.setters
    assert not plan['results'][0]['planned_operations']
    assert 'Timecode' in plan['results'][0]['errors']['preflight']


@pytest.mark.parametrize('changes', [
    None, {'uniqueID': MEMO}, {'type': 'Audio'}, {'outputType': 1},
    {'framerate': 6.0}, {'ltcChannel': True}, {'midiPatchID': ''},
    {'audioOutputPatchID': 'unknown'}, {'endTime': '0:00:00:00'},
    {'midiPatchID': str(UUID(int=102))}, {'endTime': '3:00:00:00'},
])
def test_timecode_output_rejects_invalid_aggregate(timecode_reader, monkeypatch, changes):
    reader = timecode_reader
    original = reader.read_cue_values
    reads = []

    def aggregate(*args, **kwargs):
        reads.append(kwargs.get('cacheable'))
        if changes is None:
            raise ValueError('simulated unavailable aggregate')
        result = original(*args, **kwargs)
        result['values'].update(changes)
        return result

    monkeypatch.setattr(reader, 'read_cue_values', aggregate)
    plan = remaining.edit_remaining_cues(reader, WS, [{'cue_id': START, 'properties': {'outputType': 1}}],
                                        True, family='timecode')
    assert reads == [False]
    assert not plan['ok'] and not plan['results'][0]['planned_operations'] and not reader.setters
    assert 'preflight' in plan['results'][0]['errors']


def test_timecode_output_binds_inactive_destination(timecode_reader):
    reader = timecode_reader
    items = confirmed(reader, [{'cue_id': START, 'properties': {'outputType': 1}}], 'timecode')
    reader.values[START]['audioOutputPatchID'] = str(UUID(int=102))
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='timecode')
    assert result['status'] == 'preflight_failed' and not reader.setters


@pytest.mark.parametrize('field, value', [('audioOutputPatchID', str(UUID(int=102))), ('ltcChannel', 1.000001)])
def test_timecode_output_rechecks_inactive_destination_before_setter(timecode_reader, monkeypatch, field, value):
    reader = timecode_reader
    items = confirmed(reader, [{'cue_id': START, 'properties': {'outputType': 1}}], 'timecode')
    original = remaining.check_dependencies

    def changed(*args):
        reader.values[START][field] = value
        original(*args)

    monkeypatch.setattr(remaining, 'check_dependencies', changed)
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='timecode')
    assert result['status'] == 'preflight_failed' and not reader.setters
    assert 'outputType' in result['results'][0]['errors']


@pytest.mark.parametrize('field, value', [
    ('ltcChannel', 2), ('endTime', '3:00:00:00'),
    ('ltcChannel', 1.000001), ('outputType', 1.0), ('framerate', 6.0),
])
def test_timecode_output_rejects_unexpected_effects_after_switch(timecode_reader, monkeypatch, field, value):
    reader = timecode_reader
    reader.values[MEMO].update(type='Timecode')
    items = confirmed(reader, [{'cue_id': START, 'properties': {'outputType': 1}},
                               {'cue_id': MEMO, 'properties': {'name': 'pending'}}], 'timecode')
    original = reader._request

    def switch(address, *args, **kwargs):
        response = original(address, *args, **kwargs)
        if args and address.endswith('/outputType'):
            reader.values[START][field] = value
        return response

    monkeypatch.setattr(reader, '_request', switch)
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='timecode')
    assert result['results'][0]['status'] == 'verification_inconclusive'
    if isinstance(value, float):
        assert 'readback must be an integer' in result['results'][0]['errors']['outputType']
    else:
        assert result['results'][0]['after']['selector_effects'][field] == value
    assert reader.setters == [(START, 'outputType', (1,))]


def test_timecode_selector_normalizes_end_and_allows_following_basics(reader):
    reader.values[START].update(type='Timecode', outputType=1, framerate=6,
        startTime='1:00:00:00', endTime='2:00:00:00', duration=3603.6, ltcChannel=0)
    original = reader._request
    def request(address, *args, **kwargs):
        response = original(address, *args, **kwargs)
        if address.endswith('/framerate') and args:
            reader.values[START]['endTime'] = '2:00:03:18'
        return response
    reader._request = request
    items = confirmed(reader, [{'cue_id': START, 'properties': {'timecodeFrameRate': 2, 'name': 'new'}}], 'timecode')
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='timecode')
    assert result['ok'], result['results']
    assert len(reader.setters) == 2

@pytest.mark.parametrize('mapped', [None, str(UUID(int=77))])
def test_object_ownership_unknown_or_map_blocks(reader, mapped):
    obj = str(UUID(int=78)).upper()
    reader.values[START].update(objects=[{'uniqueID': obj}], **{'audioMap/uniqueID': mapped, f'objectID/{obj}/name': 'old'})
    result = remaining.edit_remaining_cues(reader, WS, [{'cue_id': START,
        'operations': [{'property': 'objectID/name', 'args': {'objectID': obj, 'name': 'new'}}]}], True, family='audio')
    assert not result['ok'] and not reader.setters


def owned_object(reader):
    obj = str(UUID(int=78)).upper()
    reader.values[START].update(objects=[{'uniqueID': obj, 'name': 'old'}],
        **{'audioMap/uniqueID': '', f'objectID/{obj}/name': 'old', f'objectID/{obj}/spread': 0})
    return obj


@pytest.mark.parametrize('family,kind', [('audio', 'Audio'), ('mic', 'Mic')])
def test_owned_object_signed_edit_uses_exact_uuid_and_fresh_readback(reader, family, kind):
    obj = owned_object(reader)
    reader.values[START]['type'] = kind
    events = []
    original = reader._request
    def request(address, *args, **kwargs):
        events.append((address, args))
        response = original(address, *args, **kwargs)
        if address.endswith(f'/objectID/{obj}/name') and args:
            reader.values[START]['objects'][0]['name'] = args[0]
        return response
    reader._request = request
    items = confirmed(reader, [{'cue_id': START, 'operations': [
        {'property': 'objectID/name', 'args': {'objectID': obj, 'name': 'new'}},
        {'property': 'objectID/spread', 'args': {'objectID': obj, 'spread': 0.5}}]}], family)
    assert not reader.setters
    events.clear()
    result = remaining.edit_remaining_cues(reader, WS, items, False, family=family)
    assert result['ok'], result['results']
    assert reader.setters == [(START, f'objectID/{obj}/name', ('new',)),
                              (START, f'objectID/{obj}/spread', (0.5,))]
    after = result['results'][0]['after']
    assert after['uniqueID'] == START and after['type'] == kind
    for field, value in [('name', 'new'), ('spread', 0.5)]:
        path = f'/workspace/{WS}/cue_id/{START}/objectID/{obj}/{field}'
        sent = events.index((path, (value,)))
        assert (path, ()) in events[sent + 1:]
        assert (f'/workspace/{WS}/cue_id/{START}/uniqueID', ()) in events[sent + 1:]
        assert after[f'objectID/{obj}/{field}'] == value
    assert not remaining.edit_remaining_cues(reader, WS, items, False, family=family)['ok']
    assert len(reader.setters) == 2


@pytest.mark.parametrize('change', ['inventory', 'audio_map', 'unknown_map', 'cue_uuid', 'requested_object'])
def test_owned_object_confirmation_rejects_changed_identity_or_ownership(reader, change):
    obj = owned_object(reader)
    other = str(UUID(int=79)).upper()
    if change == 'requested_object':
        reader.values[START]['objects'].append({'uniqueID': other})
        reader.values[START][f'objectID/{other}/name'] = 'old'
    items = confirmed(reader, [{'cue_id': START, 'operations': [
        {'property': 'objectID/name', 'args': {'objectID': obj, 'name': 'new'}}]}])
    if change == 'inventory':
        reader.values[START]['objects'] = [{'uniqueID': other}]
    elif change in {'audio_map', 'unknown_map'}:
        reader.values[START]['audioMap/uniqueID'] = other if change == 'audio_map' else None
    elif change == 'cue_uuid':
        reader.values[START]['uniqueID'] = MEMO
    else:
        items[0]['operations'][0]['args']['objectID'] = other
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='audio')
    assert not result['ok'] and not reader.setters


def test_owned_object_confirmation_rejects_changed_saved_archive(reader):
    obj = owned_object(reader)
    items = confirmed(reader, [{'cue_id': START, 'operations': [
        {'property': 'objectID/name', 'args': {'objectID': obj, 'name': 'new'}}]}])
    reader.archive_digest = 'changed-archive'
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='audio')
    assert not result['ok'] and not reader.setters


def test_owned_object_divergent_readback_stops_remaining_operations_and_cues(reader):
    obj = owned_object(reader)
    items = confirmed(reader, [
        {'cue_id': START, 'operations': [
            {'property': 'objectID/name', 'args': {'objectID': obj, 'name': 'new'}},
            {'property': 'objectID/spread', 'args': {'objectID': obj, 'spread': 0.5}}]},
        {'cue_id': MEMO, 'properties': {'rate': 2}}])
    reader.fail = 'mismatch'
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='audio')
    assert not result['ok']
    assert reader.setters == [(START, f'objectID/{obj}/name', ('new',))]
    assert result['results'][0]['after'][f'objectID/{obj}/name'] == 'different'
    assert result['results'][1]['executed_operations'] == []


@pytest.mark.parametrize('family,kind,properties', [
    ('mic', 'Mic', {'channels': 2}), ('mic', 'Mic', {'channelOffset': 1}),
    ('midi', 'MIDI', {'controlNumber': 1}), ('midi', 'MIDI', {'qNumber': '1'}),
    ('network', 'Network', {'parameterValue': {'parameter': 'gain', 'value': 1}}),
    ('network', 'Network', {'parameterFadeEnabled': {'parameter': 'gain', 'value': True}}),
])
def test_residual_metadata_limits_block_even_with_readable_baseline(reader, family, kind, properties):
    reader.values[START].update(type=kind, messageType=2, command=1,
        **{key: value if not isinstance(value, dict) else value['value'] for key, value in properties.items()})
    result = remaining.edit_remaining_cues(reader, WS, [
        {'cue_id': START, 'properties': properties}], True, family=family)
    assert not result['ok'] and not reader.setters
    if family == 'mic' and set(properties) <= {'channels', 'channelOffset'}:
        assert set(properties) <= remaining.capabilities(family)['conditional_properties'].keys()
    else:
        assert set(properties) <= remaining.capabilities(family)['blocked_properties'].keys()


def test_mic_channel_preflight_binds_the_exact_input_patch_capacity(reader, monkeypatch):
    patch = str(UUID(int=81)).upper()
    reader.values[START].update(type='Mic', audioInputPatchID=patch, channels=1, channelOffset=0)
    original_request = reader._request
    def request(address, *args, **kwargs):
        if address.endswith(f'/cue_id/{START}/audioInputPatchID') and not args:
            return SimpleNamespace(data=None)
        return original_request(address, *args, **kwargs)
    reader._request = request
    snapshot = {'workspace_id': WS, 'patch_id': patch, 'input_channels': 2, 'device_uid': 'mic-test'}
    monkeypatch.setattr(remaining, 'input_channel_snapshot', lambda _reader, _ws, patch_id: snapshot)
    items = [{'cue_id': START, 'properties': {'channels': 2}}]
    plan = remaining.edit_remaining_cues(reader, WS, items, True, family='mic')
    assert plan['ok'], plan['results'][0].get('errors')
    assert not reader.setters
    items[0]['confirm_gates'] = [op['confirm_token'] for op in plan['results'][0]['planned_operations']]
    result = remaining.edit_remaining_cues(reader, WS, items, False, family='mic')
    assert result['ok'], result['results']
    assert reader.setters == [(START, 'channels', (2,))]


@pytest.mark.parametrize('property_name,value', [('channels', 2), ('channelOffset', 1)])
def test_camera_input_capacity_blocks_with_existing_patch_and_baseline(reader, property_name, value):
    from qlab_mcp.write import visual
    reader.values[START].update(type='Camera', audioInputPatchID=str(UUID(int=80)).upper(),
        channels=1, channelOffset=0)
    result = visual.edit_camera_cues(reader, WS, [
        {'cue_id': START, 'properties': {property_name: value}}], True)
    assert not result['ok'] and not reader.setters
    assert property_name in visual.capabilities('Camera', SimpleNamespace(
        basics=SimpleNamespace(allowsEditingDuration=True), triggers=SimpleNamespace(fadeAndStopOthers=1),
        video=None)).get('conditional_properties', {})

def test_midi_type_two_file_rejected(reader, tmp_path, monkeypatch):
    import struct
    path = tmp_path / 'unsupported.mid'
    path.write_bytes(b'MThd' + struct.pack('>IHHH', 6, 2, 1, 480))
    reader.values[START].update(type='MIDI File', startTime=0, endTime=1, playCount=1)
    result = remaining.edit_remaining_cues(reader, WS, [{'cue_id': START,
        'properties': {'fileTarget': str(path)}}], True, family='midi_file')
    assert not result['ok'] and not reader.setters

def test_fade_stale_mode_destination_blocks(reader):
    reader.values[START].update(type='Fade', cueTargetID=str(UUID(int=99)), patchTargetID='', targetMode=1)
    result = remaining.edit_remaining_cues(reader, WS, [{'cue_id': START,
        'properties': {'targetMode': 0}}], True, family='fade')
    assert not result['ok'] and not reader.setters

def test_patch_fade_relative_silence_blocks(reader):
    patch = str(UUID(int=100)).upper()
    reader.values[START].update(type='Fade', cueTargetID='', patchTargetID=patch,
        targetMode=1, levelsMode=1, doLevel=[[True, True, True]],
        **{'sliderLevel/1': 0})
    original = reader._request
    def request(address, *args, **kwargs):
        if address.endswith('settings/audio/minVolume'):
            return SimpleNamespace(data=-60)
        if address.endswith('settings/audio/maxVolume'):
            return SimpleNamespace(data=12)
        return original(address, *args, **kwargs)
    reader._request = request
    with pytest.raises(ValueError, match='awaits QLab'):
        remaining.edit_remaining_cues(reader, WS, [{'cue_id': START,
            'operations': [{'property': 'sliderLevel', 'args': {'channel': 1, 'decibel': '-inf'}}]}], True, family='fade')
    assert not reader.setters


def test_fade_audio_activation_cannot_obtain_confirmation(reader):
    with pytest.raises(ValueError, match='awaits QLab'):
        remaining.edit_remaining_cues(reader, WS, [{'cue_id': START, 'operations': [
            {'property': 'doLevel', 'args': {'row': 1, 'column': 1, 'value': True}}
        ]}], True, family='fade')
    assert not reader.setters


@pytest.mark.parametrize('properties', [
    {'levelsMode': 0},
    {'targetMode': 1},
    {'patchTargetID': str(UUID(int=100))},
])
def test_fade_audio_properties_cannot_obtain_confirmation(reader, properties):
    with pytest.raises(ValueError, match='awaits QLab'):
        remaining.edit_remaining_cues(reader, WS, [{'cue_id': START, 'properties': properties}], True, family='fade')
    assert not reader.setters


def test_fade_target_with_active_audio_is_blocked(monkeypatch):
    from qlab_mcp.write import remaining_context
    def depend(reader, ws, uid, fields, deps):
        if 'type' in fields:
            return dict(type='Video', isRunning=False, isPaused=False, isBroken=False, isWarning=False)
        return dict(doOpacity=False, doRate=False, doRotation=False, doScale=False,
                    doTranslation=False, doLevel=[[True]])
    monkeypatch.setattr(remaining_context, '_depend', depend)
    with pytest.raises(ValueError, match='active audio levels'):
        remaining_context._fade_cue_target(None, WS, START, MEMO, {})

def test_indexed_operation_limit_is_strict():
    from pydantic import ValidationError
    operation = {'property': 'level', 'args': {'inChannel': 1, 'outChannel': 1, 'decibel': 0}}
    with pytest.raises(ValidationError):
        remaining.FAMILIES['audio'].model_validate({'cue_id': START, 'operations': [operation] * 51})

def test_pending_capabilities_do_not_advertise_writes():
    caps = remaining.capabilities('network')
    assert 'parameterValue' not in caps['allowed_properties']
    assert caps['property_capabilities']['parameterValue']['state'] == 'pending_validation'
    assert caps['property_capabilities']['Trim']['state'] == 'unavailable_via_osc'
    assert caps['max_indexed_operations_per_cue'] == 50
    assert remaining.capabilities('script')['max_indexed_operations_per_cue'] == 0

def test_unvalidated_network_and_midi_routes_stay_blocked():
    expected = {
        'network': {'networkPatchID', 'fadeEntries', 'fadeFrom', 'fadeTo', 'fadeNumberType', 'fadeType', 'fps', 'pathHeight', 'pathWidth'},
        'midi': {'midiPatchID', 'rawString'},
        'midi_file': {'midiPatchID'},
    }
    for family, properties in expected.items():
        caps = remaining.capabilities(family)
        assert properties <= caps['blocked_properties'].keys()
        assert not properties.intersection(caps['allowed_properties'])

@pytest.mark.parametrize(('family', 'property_name', 'value', 'cue_type', 'reason'), [
    ('network', 'networkPatchID', '22222222-2222-4222-8222-222222222222', 'Network', 'descriptor-specific'),
    ('network', 'fadeType', 1, 'Network', 'Network cue fades'),
    ('midi', 'midiPatchID', '22222222-2222-4222-8222-222222222222', 'MIDI', 'populated patch'),
    ('midi', 'rawString', '43 10 01', 'MIDI', 'SysEx payload'),
    ('midi_file', 'midiPatchID', '22222222-2222-4222-8222-222222222222', 'MIDI File', 'populated patch'),
])
def test_unvalidated_show_control_write_is_blocked_before_setter(
    monkeypatch, family, property_name, value, cue_type, reason,
):
    monkeypatch.setattr(remaining, 'read', lambda reader, ws, uid, keys, changes=None: {
        'uniqueID': uid, 'type': cue_type, 'isRunning': False, 'isPaused': False,
        'isAuditioning': False, 'isBroken': False, 'isWarning': False,
    })
    item = remaining.FAMILIES[family].model_validate({
        'cue_id': START, 'properties': {property_name: value},
    })
    with pytest.raises(ValueError, match=reason):
        remaining.preflight(None, WS, item, family)


def test_fade_target_mode_capability_marks_patch_target_blocked_only():
    caps = remaining.capabilities('fade')
    assert 'targetMode' in caps['allowed_properties']
    assert 'targetMode' not in caps['blocked_properties']
    values = caps['property_capabilities']['targetMode']['values']
    assert values['0']['state'] == 'gated'
    assert values['1']['state'] == 'blocked'
    visual_mode = remaining.FAMILIES['fade'].model_validate({'cue_id': START, 'properties': {'targetMode': 0}})
    assert remaining.normalize_item(visual_mode, 'fade')
    patch_mode = remaining.FAMILIES['fade'].model_validate({'cue_id': START, 'properties': {'targetMode': 1}})
    with pytest.raises(ValueError, match='Fade audio editing'):
        remaining.normalize_item(patch_mode, 'fade')

def test_read_checks_uuid_and_type_again_after_scalar_queries(reader):
    original = reader._request
    def request(address, *args, **kwargs):
        response = original(address, *args, **kwargs)
        if address.endswith('/rate') and not args:
            reader.values[START]['type'] = 'Memo'
        return response
    reader._request = request
    with pytest.raises(ValueError, match='identity changed'):
        remaining.read(reader, WS, START, ['rate'])

def test_bulk_snapshot_retains_reserved_output_columns(reader):
    from qlab_mcp.write.remaining_context import validate
    reader.values[START]['levels'] = [[0] * 129 for _ in range(3)]
    original = reader._request
    def request(address, *args, **kwargs):
        if address.endswith('settings/audio/minVolume'):
            return SimpleNamespace(data=-60)
        if address.endswith('settings/audio/maxVolume'):
            return SimpleNamespace(data=12)
        return original(address, *args, **kwargs)
    reader._request = request
    op = {'property': 'setSilentLevels', 'key': 'setSilentLevels', 'baseline': reader.values[START]['levels'], 'requested': [], 'arg_values': {}}
    validate(reader, WS, START, 'audio', [op], reader.values[START])
    assert op['requested'] == [[-60] * 129 for _ in range(3)]

def test_file_target_readback_does_not_hide_broken_media(reader):
    reader.values[START]['isBroken'] = True
    assert not remaining.matches('fileTarget', '/tmp/invalid.mid', '/tmp/invalid.mid', {}, reader, WS, START)
    reader.values[START]['isBroken'] = False
    assert remaining.matches('fileTarget', '/tmp/valid.mid', '/tmp/valid.mid', {}, reader, WS, START)

def test_fade_mode_cannot_activate_incompatible_dormant_target(reader):
    reader.values[START].update(type='Fade', cueTargetID=MEMO, currentCueTargetID=MEMO, tempCueTargetID='',
        patchTargetID=str(UUID(int=100)), targetMode=1,
        doOpacity=False, doRate=False, doRotation=False, doScale=False, doTranslation=False, doLevel=[[True]])
    reader.values[MEMO]['type'] = 'Memo'
    result = remaining.edit_remaining_cues(reader, WS, [{'cue_id': START,
        'properties': {'targetMode': 0}}], True, family='fade')
    assert not result['ok'] and not reader.setters


def test_batch_validates_once_per_input_and_rechecks_modified_models(reader, monkeypatch):
    from unittest.mock import patch

    model = remaining.AudioCueEditInput
    good = model.model_validate({"cue_id": START, "properties": {"name": "New"}})
    with patch.object(model, "model_validate", wraps=model.model_validate) as validate:
        result = remaining.edit_remaining_cues(reader, WS, [good], True, family="audio")
        assert result["ok"] and validate.call_count == 1
    good.properties.name = None
    monkeypatch.setattr(reader, "_resolve_workspace_id_strict", lambda *_: pytest.fail("unexpected OSC"))
    with pytest.raises(ValueError):
        remaining.edit_remaining_cues(reader, WS, [good], True, family="audio")
    assert not reader.setters
