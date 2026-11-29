"""Renewal writer source origin must match owner SDK before downtime."""
import hashlib,json
import pytest
import cloud_install_entry as entry

SCHEMA='onoes-cloud-renewal-window/v1'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def window(tmp_path,schema=SCHEMA):
    w=entry.CombinedWindow.__new__(entry.CombinedWindow)
    w.plan={'schema':schema,'sdk':str((tmp_path/'reviewed-sdk').resolve())}
    return w

def runtime_file(tmp_path,body):
    p=tmp_path/'runtime-profile.json';p.write_text(json.dumps(body));return p

def service(p,rt=None,reviewed=None):
    return {'serviceRuntimeProfilePath':str(rt if rt is not None else p.resolve()),
            'serviceRuntimeProfileSha256':reviewed if reviewed is not None else sha(p)}

def test_matching_sdk_true_and_unchanged(tmp_path):
    src=tmp_path/'reviewed-sdk';src.mkdir()
    p=runtime_file(tmp_path,{'runtime':{'mindSource':str(src.resolve())}})
    svc=service(p);before=p.read_bytes();svc_text=json.dumps(svc,sort_keys=True)
    assert window(tmp_path)._qualify_writer_sdk(svc) is True
    assert p.read_bytes()==before and json.dumps(svc,sort_keys=True)==svc_text

def test_old_mode_true_without_reads(tmp_path,monkeypatch):
    def forbidden(*a,**k):raise AssertionError('no new reads in old mode')
    monkeypatch.setattr(entry,'read',forbidden);monkeypatch.setattr(entry,'digest',forbidden)
    w=window(tmp_path,'onoes-cloud-install-window/v1')
    assert w._qualify_writer_sdk(None) is True
    assert w._qualify_writer_sdk(service(runtime_file(tmp_path,{'runtime':{}})))is True

def test_other_sdk_denied_metadata_unchanged(tmp_path):
    src=tmp_path/'reviewed-sdk';src.mkdir();other=tmp_path/'other-sdk';other.mkdir()
    p=runtime_file(tmp_path,{'runtime':{'mindSource':str(other)}})
    svc=service(p);before=p.read_bytes()
    with pytest.raises(entry.InstallHeld):window(tmp_path)._qualify_writer_sdk(svc)
    assert p.read_bytes()==before

def test_missing_runtime_file_raises(tmp_path):
    src=tmp_path/'reviewed-sdk';src.mkdir()
    p=runtime_file(tmp_path,{'runtime':{'mindSource':str(src)}})
    with pytest.raises(FileNotFoundError):
        window(tmp_path)._qualify_writer_sdk(service(p,rt=tmp_path/'absent.json',reviewed='0'*64))

def test_changed_runtime_bytes_after_hash_denied(tmp_path):
    src=tmp_path/'reviewed-sdk';src.mkdir()
    p=runtime_file(tmp_path,{'runtime':{'mindSource':str(src)}})
    svc=service(p);p.write_bytes(p.read_bytes()+b' ')
    with pytest.raises(entry.InstallHeld):window(tmp_path)._qualify_writer_sdk(svc)

def test_read_time_mutation_denied(tmp_path,monkeypatch):
    src=tmp_path/'reviewed-sdk';src.mkdir()
    p=runtime_file(tmp_path,{'runtime':{'mindSource':str(src)}})
    svc=service(p);original=entry.read
    def mutating(path):
        out=original(path)
        path.write_bytes(path.read_bytes()+b' ')
        return out
    monkeypatch.setattr(entry,'read',mutating)
    with pytest.raises(entry.InstallHeld):window(tmp_path)._qualify_writer_sdk(svc)

def test_relative_runtime_path_denied(tmp_path):
    src=tmp_path/'reviewed-sdk';src.mkdir()
    p=runtime_file(tmp_path,{'runtime':{'mindSource':str(src)}})
    with pytest.raises(entry.InstallHeld):window(tmp_path)._qualify_writer_sdk(service(p,rt=p.name))

def test_non_dict_service_denied(tmp_path):
    with pytest.raises(entry.InstallHeld):window(tmp_path)._qualify_writer_sdk('not-a-dict')

BAD_SERVICE=[('missing path',lambda s:s.pop('serviceRuntimeProfilePath')),
    ('empty path',lambda s:s.update(serviceRuntimeProfilePath='')),
    ('missing hash',lambda s:s.pop('serviceRuntimeProfileSha256')),
    ('bool hash',lambda s:s.update(serviceRuntimeProfileSha256=True)),
    ('short hash',lambda s:s.update(serviceRuntimeProfileSha256='ab12')),
    ('upper hash',lambda s:s.update(serviceRuntimeProfileSha256='A'*64))]
BAD_SDK=[('relative',lambda w,p:w.plan.update(sdk=p.name)),
    ('empty',lambda w,p:w.plan.update(sdk='')),
    ('missing',lambda w,p:w.plan.pop('sdk'))]

@pytest.mark.parametrize('label,mutate',BAD_SERVICE,ids=[k for k,_ in BAD_SERVICE])
def test_bad_service_values_denied(tmp_path,label,mutate):
    src=tmp_path/'reviewed-sdk';src.mkdir()
    p=runtime_file(tmp_path,{'runtime':{'mindSource':str(src)}})
    svc=service(p);mutate(svc)
    with pytest.raises(entry.InstallHeld):window(tmp_path)._qualify_writer_sdk(svc)

@pytest.mark.parametrize('label,mutate',BAD_SDK,ids=[k for k,_ in BAD_SDK])
def test_bad_sdk_plan_values_denied(tmp_path,label,mutate):
    src=tmp_path/'reviewed-sdk';src.mkdir()
    p=runtime_file(tmp_path,{'runtime':{'mindSource':str(src)}})
    w=window(tmp_path);mutate(w,tmp_path)
    with pytest.raises(entry.InstallHeld):w._qualify_writer_sdk(service(p))

@pytest.mark.parametrize('body',[{'runtime':'x'},{'runtime':{}},{'runtime':{'mindSource':''}},
    {'runtime':{'mindSource':True}},{'runtime':{'mindSource':'reviewed-sdk'}},{}])
def test_bad_runtime_body_denied(tmp_path,body):
    src=tmp_path/'reviewed-sdk';src.mkdir()
    p=runtime_file(tmp_path,body)
    with pytest.raises(entry.InstallHeld):window(tmp_path)._qualify_writer_sdk(service(p))

def test_mismatch_rejected_before_side_effect(tmp_path):
    src=tmp_path/'reviewed-sdk';src.mkdir();other=tmp_path/'other-sdk';other.mkdir()
    p=runtime_file(tmp_path,{'runtime':{'mindSource':str(other)}})
    effects=[]
    with pytest.raises(entry.InstallHeld):
        window(tmp_path)._qualify_writer_sdk(service(p))
        effects.append('cutover')
    assert effects==[]
