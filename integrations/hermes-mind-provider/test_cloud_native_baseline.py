"""Fixed-file content drift, privacy, quiescence and read-time stability."""
import copy,hashlib,json,os
from pathlib import Path
import sys
import pytest
sys.path[:0]=[os.environ['MIND_SOURCE'],str(Path(os.environ['MIND_SOURCE'])/'tests')]
from cloud_curated_transfer import TransferHold,verify_native_baseline
from test_cloud_curated_transfer import private_dir

TEXT={'MEMORY.md':b'Synthetic print specification seven.','USER.md':b'Concise updates please.'}

def baseline(home):
    return {n:{'sha256':hashlib.sha256((home/'memories'/n).read_bytes()).hexdigest(),
        'bytes':len((home/'memories'/n).read_bytes())} for n in TEXT}

@pytest.fixture
def source(tmp_path):
    home=private_dir(tmp_path/'native');private_dir(home/'memories')
    for name,raw in TEXT.items():
        path=home/'memories'/name;path.write_bytes(raw);path.chmod(0o600)
    return home,baseline(home)

def test_receipt_private_and_originals_unchanged(source):
    home,expected=source;calls=[]
    def held():calls.append(1);return True
    receipt=verify_native_baseline(home,expected_sources=expected,assert_quiescent=held)
    assert calls==[1,1]
    assert set(receipt)=={'schema','verified','sources','nativeContentsReturned','canonicalImportPerformed','writesPerformed'}
    assert receipt['schema']=='onoes-cloud-native-baseline/v1' and receipt['verified'] is True
    assert all(receipt[k] is False for k in ('nativeContentsReturned','canonicalImportPerformed','writesPerformed'))
    assert set(receipt['sources'])==set(TEXT)
    for name,value in receipt['sources'].items():
        assert set(value)=={'sha256','bytes','identity'}
        assert {k:value[k] for k in ('sha256','bytes')}==expected[name]
        assert len(value['identity'])==4 and all(type(n) is int for n in value['identity'])
    assert all(raw.decode() not in json.dumps(receipt) for raw in TEXT.values())
    assert {n:(home/'memories'/n).read_bytes() for n in TEXT}==TEXT

@pytest.mark.parametrize('case',['bad-hash','short-hash','bool-length','negative','oversized','float',
    'extra-field','missing-field','missing-file-key','extra-file-key','combined-length','outer-list','inner-list'])
def test_malformed_baseline_denies_before_open(source,case,monkeypatch):
    home,original=source;expected=copy.deepcopy(original);item=expected['USER.md']
    if case=='bad-hash':item['sha256']='Z'*64
    elif case=='short-hash':item['sha256']='0'*63
    elif case=='bool-length':item['bytes']=True
    elif case=='negative':item['bytes']=-1
    elif case=='oversized':item['bytes']=8196
    elif case=='float':item['bytes']=1.0
    elif case=='extra-field':item['text']='unapproved'
    elif case=='missing-field':del item['sha256']
    elif case=='missing-file-key':del expected['MEMORY.md']
    elif case=='extra-file-key':expected['OTHER.md']=dict(item)
    elif case=='combined-length':
        for item in expected.values():item['bytes']=4000
    elif case=='outer-list':expected=list(expected.items())
    else:expected['USER.md']=list(item.items())
    def forbidden(*args,**kwargs):raise AssertionError('native open before metadata validation')
    monkeypatch.setattr(os,'open',forbidden)
    with pytest.raises(TransferHold):verify_native_baseline(home,expected_sources=expected,assert_quiescent=lambda:True)

@pytest.mark.parametrize('field,value',[('sha256','0'*64),('bytes',17)])
def test_valid_shape_content_or_length_mismatch_denies(source,field,value):
    home,expected=source;expected['USER.md'][field]=value
    with pytest.raises(TransferHold):verify_native_baseline(home,expected_sources=expected,assert_quiescent=lambda:True)

@pytest.mark.parametrize('answer',[False,1,'yes',None])
def test_exact_quiescence_required_before_open(source,answer,monkeypatch):
    home,expected=source
    def forbidden(*args,**kwargs):raise AssertionError('native read without exact quiescence')
    monkeypatch.setattr(os,'open',forbidden)
    with pytest.raises(TransferHold):verify_native_baseline(home,expected_sources=expected,assert_quiescent=lambda:answer)

@pytest.mark.parametrize('callback',[None,True,7])
def test_noncallable_denied(source,callback):
    home,expected=source
    with pytest.raises(TransferHold):verify_native_baseline(home,expected_sources=expected,assert_quiescent=callback)

def test_quiescence_loss_after_reads_denies(source):
    home,expected=source;answers=iter([True,False])
    with pytest.raises(TransferHold):verify_native_baseline(home,expected_sources=expected,assert_quiescent=lambda:next(answers))

def test_empty_files_accepted(source):
    home,_=source
    for name in TEXT:(home/'memories'/name).write_bytes(b'')
    assert verify_native_baseline(home,expected_sources=baseline(home),assert_quiescent=lambda:True)['verified'] is True

@pytest.mark.skipif(os.name!='posix',reason='Real POSIX identity, link and permission semantics')
def test_same_bytes_new_inode_accepted(source):
    home,expected=source;path=home/'memories/MEMORY.md';old=path.stat().st_ino
    new=home/'replacement';new.write_bytes(path.read_bytes());new.chmod(0o600);os.replace(new,path)
    assert path.stat().st_ino!=old
    assert verify_native_baseline(home,expected_sources=expected,assert_quiescent=lambda:True)['verified'] is True

@pytest.mark.skipif(os.name!='posix',reason='Real POSIX paths, links and permission semantics')
@pytest.mark.parametrize('defect',['missing','oversized','symlink','hardlink','unsafe-mode'])
def test_fixed_source_defects_denied(source,defect):
    home,expected=source;path=home/'memories/USER.md'
    if defect=='missing':path.unlink()
    elif defect=='oversized':path.write_bytes(b'x'*8196)
    elif defect=='symlink':
        other=home/'elsewhere';other.write_bytes(TEXT['USER.md']);other.chmod(0o600);path.unlink();path.symlink_to(other)
    elif defect=='hardlink':os.link(path,home/'elsewhere')
    else:path.chmod(0o644)
    with pytest.raises((TransferHold,FileNotFoundError)):verify_native_baseline(home,expected_sources=expected,assert_quiescent=lambda:True)

@pytest.mark.skipif(os.name!='posix',reason='Real POSIX replacement while descriptor remains open')
def test_replacement_of_read_file_during_read_denied(source,monkeypatch):
    home,expected=source;path=home/'memories/MEMORY.md';original=os.fdopen;changed=[]
    def opened(fd,*args,**kwargs):
        stream=original(fd,*args,**kwargs);read=stream.read
        def during(size=-1):
            raw=read(size)
            if not changed:
                changed.append(1);path.unlink();path.write_bytes(TEXT['MEMORY.md']);path.chmod(0o600)
            return raw
        stream.read=during;return stream
    monkeypatch.setattr(os,'fdopen',opened)
    with pytest.raises(TransferHold):verify_native_baseline(home,expected_sources=expected,assert_quiescent=lambda:True)
    assert changed==[1]
