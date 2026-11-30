"""Synthetic composed trust tests; no SDK, profile, network, process or secrets."""
import copy
import json
import sys
import pytest
import cloud_client_entry as core
import cloud_client_renewal_entry as entry
import cloud_phase_runner as runner

STAGES=('boundary','private-provider','private-initialize','private-recall','shared-mcp','receipt')
RENEWAL='cloud_client_renewal_entry.py'
SECRET='synthetic-private-sentinel-token=do-not-retain'

def raised(error):
    # A real traceback with trusted-file basename, not a fabricated traceback object.
    code="def _run_checked():\n    raise error\n_run_checked()\n"
    try:
        exec(compile(code,str(entry.__file__),'exec'),{'error':error})
    except Exception as caught:
        return caught
    raise AssertionError('Expected synthetic exception')

def wire(payload):
    return json.dumps(payload,separators=(',',':')).encode()+b'\n'

def shape(stage='private-recall'):
    return {'errorType':'ClientQualificationHeld','qualificationStage':stage,
        'messagesAndLocalsExcluded':True,
        'frames':[{'file':RENEWAL,'function':'_run_checked','line':7}]}

@pytest.mark.parametrize('stage',STAGES)
def test_each_stage_survives_real_emitter_and_parser(stage):
    error=core.ClientQualificationHeld(stage)
    error.__cause__=ValueError(SECRET)
    error.__context__=OSError(SECRET)
    emitted=entry.failure_metadata(raised(error))
    assert set(emitted)=={'errorType','qualificationStage','messagesAndLocalsExcluded','frames'}
    assert all(f['file']==RENEWAL for f in emitted['frames'])
    assert emitted['frames'] and SECRET not in json.dumps(emitted)
    assert runner.parse_failure_metadata(wire(emitted))==emitted

def test_name_spoof_and_attribute_do_not_gain_stage():
    class ClientQualificationHeld(Exception):
        qualification_stage='private-recall'
    for error in (ClientQualificationHeld(SECRET),ValueError(SECRET),core.ClientHeld(SECRET)):
        error.qualification_stage='private-recall'
        emitted=entry.failure_metadata(raised(error))
        assert 'qualificationStage' not in emitted
        assert set(emitted)=={'errorType','messagesAndLocalsExcluded','frames'}
        assert SECRET not in json.dumps(emitted)

def test_subclass_not_trusted():
    class Lookalike(core.ClientQualificationHeld):
        pass
    assert 'qualificationStage'not in entry.failure_metadata(raised(Lookalike('boundary')))

@pytest.mark.parametrize('bad',('unknown','',SECRET,None,3,True,[],{}))
def test_invalid_stage_not_echoed(bad):
    error=core.ClientQualificationHeld('boundary')
    error.qualification_stage=bad
    emitted=entry.failure_metadata(raised(error))
    assert 'qualificationStage'not in emitted and SECRET not in json.dumps(emitted)
    assert runner.parse_failure_metadata(wire(emitted))is None

def test_missing_core_class_keeps_generic_shape(monkeypatch):
    error=core.ClientQualificationHeld('boundary')
    monkeypatch.delitem(sys.modules,'cloud_client_entry')
    emitted=entry.failure_metadata(raised(error))
    assert 'qualificationStage'not in emitted
    assert runner.parse_failure_metadata(wire(emitted))is None

def test_mismatched_core_enum_not_trusted(monkeypatch):
    monkeypatch.setattr(core,'QUALIFICATION_STAGES',('boundary',))
    emitted=entry.failure_metadata(raised(core.ClientQualificationHeld('boundary')))
    assert 'qualificationStage'not in emitted

@pytest.mark.parametrize('field,bad',[
    ('qualificationStage','unknown'),('qualificationStage',None),('qualificationStage',3),
    ('qualificationStage',True),('qualificationStage',[]),('qualificationStage',{}),
    ('errorType','ClientHeld'),('errorType','GatewayHeld'),('errorType','RenewalDeliveryHeld'),
    ('errorType','UnknownHeld'),('errorType',[]),('messagesAndLocalsExcluded',False),
    ('messagesAndLocalsExcluded',0),('messagesAndLocalsExcluded',1),
    ('messagesAndLocalsExcluded','true'),('frames',[]),('frames',{}),('message',SECRET)])
def test_wrong_new_shape_fields_refused(field,bad):
    payload=shape();payload[field]=bad
    assert runner.parse_failure_metadata(wire(payload))is None

@pytest.mark.parametrize('field,bad',[
    ('file','cloud_client_entry.py'),('file','cloud_gateway_entry.py'),
    ('file','cloud_owner_entry.py'),('file','/private/'+RENEWAL),
    ('function','main'),('function','qualify_selected_profiles'),('function',[]),
    ('line',0),('line',100001),('line','7'),('line',True),('message',SECRET)])
def test_unsafe_or_extra_frame_fields_refused(field,bad):
    payload=shape();payload['frames'][0][field]=bad
    assert runner.parse_failure_metadata(wire(payload))is None

@pytest.mark.parametrize('other',('cloud_client_entry.py','cloud_gateway_entry.py','cloud_owner_entry.py'))
def test_mixed_legacy_frames_refused(other):
    payload=shape();payload['frames'].append({'file':other,'function':'run','line':1})
    assert runner.parse_failure_metadata(wire(payload))is None

def test_missing_stage_and_legacy_extra_stage_refused():
    payload=shape();del payload['qualificationStage']
    assert runner.parse_failure_metadata(wire(payload))is None
    payload=shape();payload['errorType']='ValueError'
    assert runner.parse_failure_metadata(wire(payload))is None

def test_legacy_three_keys_unchanged():
    emitted=entry.failure_metadata(raised(ValueError(SECRET)))
    assert set(emitted)=={'errorType','frames','messagesAndLocalsExcluded'}
    assert runner.parse_failure_metadata(wire(emitted))==emitted
    assert SECRET not in json.dumps(emitted)

def test_duplicate_keys_invalid_utf8_and_bounds_refused():
    valid=wire(shape())
    duplicate=valid.replace(b'"qualificationStage":"private-recall"',
        b'"qualificationStage":"private-recall","qualificationStage":"receipt"')
    assert runner.parse_failure_metadata(duplicate)is None
    assert runner.parse_failure_metadata(valid.replace(b'"line":7',b'"line":7,"line":8'))is None
    assert runner.parse_failure_metadata(b'\xff'+valid)is None
    assert runner.parse_failure_metadata(b'x'*runner.FAILURE_METADATA_MAX_BYTES+valid)is None
    assert runner.parse_failure_metadata(b' '*runner.FAILURE_METADATA_MAX_LINE_CHARS+valid)is None
    assert runner.parse_failure_metadata('not-bytes')is None

def test_frame_count_bounds_and_copy():
    payload=shape();payload['frames']*=12
    parsed=runner.parse_failure_metadata(wire(payload));assert len(parsed['frames'])==12
    parsed['frames'][0]['line']=99
    assert runner.parse_failure_metadata(wire(payload))['frames'][0]['line']==7
    payload['frames'].append(copy.deepcopy(payload['frames'][0]))
    assert runner.parse_failure_metadata(wire(payload))is None

def test_ambiguity_rejected_and_raw_noise_not_retained():
    valid=wire(shape())
    legacy=wire({'errorType':'ValueError','frames':shape()['frames'],'messagesAndLocalsExcluded':True})
    assert runner.parse_failure_metadata(valid+valid)is None
    assert runner.parse_failure_metadata(valid+legacy)is None
    parsed=runner.parse_failure_metadata(SECRET.encode()+b'\n'+valid)
    assert parsed==shape() and SECRET not in json.dumps(parsed)


def test_untrusted_exception_stage_property_is_never_read():
    class Untrusted(ValueError):
        @property
        def qualification_stage(self):
            raise AssertionError(SECRET)
    emitted=entry.failure_metadata(raised(Untrusted(SECRET)))
    assert 'qualificationStage'not in emitted
    assert SECRET not in json.dumps(emitted)
