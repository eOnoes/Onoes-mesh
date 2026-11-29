"""Sanitized renewal client failure metadata; no private message/path output.

Actual parse_failure_metadata plus actual CLI negative subprocesses. No live
plan, SDK or profile exists here; parser fixtures use synthetic public names.
This proves diagnostic-frame compatibility only, never R9 causation.
"""
import json,platform,subprocess,sys
from pathlib import Path
import pytest
import cloud_phase_runner as runner

ROOT=Path(__file__).parent
CLI=str(ROOT/'cloud_client_renewal_entry.py')
NEW='cloud_client_renewal_entry.py'
OLD_CLIENT='cloud_client_entry.py'
GATEWAY='cloud_gateway_entry.py'
NEW_FNS=list(runner.FAILURE_METADATA_RENEWAL_FRAME_FUNCTIONS)
NEW_ERRORS=list(runner.FAILURE_METADATA_RENEWAL_ERROR_TYPES)
GENERIC='Cloud renewal client held; preserve custody and receipts. Do not repeat.'

def raw(error,frames,fns=None):
    if fns is not None:frames=[{'file':f,'function':fn,'line':1} for f,fn in zip(frames,fns)]
    return json.dumps({'errorType':error,'frames':frames,'messagesAndLocalsExcluded':True}).encode()

def one(fn,file=NEW,error='ClientHeld'):
    return raw(error,[{'file':file,'function':fn,'line':1}])

def cli(tmp_path,plan_path):
    return subprocess.run([sys.executable,'-I','-B',CLI,'materialize',str(plan_path),'a'*64,
        str(tmp_path/'auth.json')],capture_output=True,timeout=10)

def final_json(payload):
    line=[l for l in payload.stderr.decode('utf-8').splitlines() if l.strip().startswith('{')][-1]
    return json.loads(line.strip())

def test_cli_missing_args(tmp_path):
    r=subprocess.run([sys.executable,'-I','-B',CLI],capture_output=True,timeout=10)
    assert r.returncode==1 and not r.stdout
    payload=final_json(r)
    assert payload['messagesAndLocalsExcluded'] is True and payload['errorType']=='ClientHeld'
    assert all(f['file']==NEW for f in payload['frames'])
    parsed=runner.parse_failure_metadata(r.stderr)
    assert parsed is not None and json.dumps(parsed,sort_keys=True)==json.dumps(payload,sort_keys=True)
    blob=json.dumps(payload)
    assert 'unconfirmed' not in blob and str(tmp_path) not in blob
    assert GENERIC in r.stderr.decode('utf-8')

@pytest.mark.skipif(platform.system()=='Windows',reason='POSIX-only deep negative case')
def test_cli_posix_deep_negative(tmp_path):
    r=cli(tmp_path,tmp_path/'PRIVATE_PATH_MARKER'/'missing.json')
    assert r.returncode==1 and not r.stdout
    payload=final_json(r)
    assert payload['errorType']=='FileNotFoundError'
    assert all(f['file']==NEW for f in payload['frames'])
    assert {f['function'] for f in payload['frames']}<=set(NEW_FNS)
    assert runner.parse_failure_metadata(r.stderr) is not None
    assert 'PRIVATE_PATH_MARKER' not in r.stderr.decode('utf-8')
    blob=json.dumps(payload)
    assert 'pathlib.py' not in blob and 'builtins.py' not in blob and str(tmp_path) not in blob

@pytest.mark.parametrize('fn',NEW_FNS)
def test_new_functions_retained(fn):assert runner.parse_failure_metadata(one(fn)) is not None

@pytest.mark.parametrize('error',NEW_ERRORS)
def test_new_errors_retained_on_new_frames(error):
    assert runner.parse_failure_metadata(raw(error,[{'file':NEW,'function':'run','line':1},
        {'file':NEW,'function':'<module>','line':2}])) is not None

@pytest.mark.parametrize('error',NEW_ERRORS)
def test_new_errors_reject_old_frames(error):
    assert runner.parse_failure_metadata(one('run',GATEWAY,error)) is None
    assert runner.parse_failure_metadata(one('run',OLD_CLIENT,error)) is None
    assert runner.parse_failure_metadata(raw(error,[{'file':NEW,'function':'run','line':1},
        {'file':OLD_CLIENT,'function':'run','line':2}])) is None
    assert runner.parse_failure_metadata(raw(error,[{'file':NEW,'function':'run','line':1},
        {'file':GATEWAY,'function':'main','line':2}])) is None

@pytest.mark.parametrize('fn',('materialized','delivered'))
def test_new_only_functions_not_elsewhere(fn):
    assert runner.parse_failure_metadata(one(fn,GATEWAY)) is None
    assert runner.parse_failure_metadata(one(fn,OLD_CLIENT)) is None

@pytest.mark.parametrize('fn',('approved','private_read','switch_plan'))
def test_old_client_frames_still_valid(fn):
    assert runner.parse_failure_metadata(one(fn,OLD_CLIENT)) is not None

def test_old_gateway_error_still_accepted():
    assert runner.parse_failure_metadata(one('main',GATEWAY,'GatewayHeld')) is not None

@pytest.mark.parametrize('payload',
    [raw('ClientHeld',[{'file':NEW,'function':'nope','line':1}]),
     raw('ClientHeld',[{'file':'cloud_vault_entry.py','function':'run','line':1}]),
     raw('ClientHeld',[{'file':NEW,'function':'run','line':'7'}]),
     raw('ClientHeld',[{'file':NEW,'function':'run','line':True}]),
     raw('ClientHeld',[{'file':'/private/PRIVATE_PATH_MARKER/cloud_client_renewal_entry.py','function':'run','line':1}]),
     raw('ClientHeld',[{'file':NEW,'function':'run','line':0}]),
     raw('ClientHeld',[{'file':NEW,'function':'run','line':100001}]),
     json.dumps({'errorType':'ClientHeld','frames':[{'file':NEW,'function':'run','line':1}],
         'messagesAndLocalsExcluded':True,'extra':1}).encode(),
     json.dumps({'errorType':'ClientHeld','frames':[{'file':NEW,'function':'run','line':1}],
         'messagesAndLocalsExcluded':False}).encode(),
     raw('MysteryHeld',[{'file':NEW,'function':'run','line':1}]),
     raw('RenewalDeliveryHeld',[{'file':NEW,'function':'nope','line':1}]),
     b'{"errorType":"ClientHeld","frames":[],"messagesAndLocalsExcluded":true}\xff',
     b'{"errorType":"ClientHeld","errorType":"ClientHeld","frames":[],'
     b'"messagesAndLocalsExcluded":true}',
     one('run')+b'\n'+one('run')])
def test_parser_rejects(payload):assert runner.parse_failure_metadata(payload) is None
