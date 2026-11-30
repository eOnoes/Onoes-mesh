import pytest
import json

def test_preserve_suffix_marker_feasible(case):
    for data in (b'body\n#TAIL\nsafe\n', b'body\r\n#TAIL\r\nsafe\r\n'):
        path,_=case.setup(data=data,marker='#TAIL')
        assert case.worker.load_task(path,case.runtime)['id']=='synthetic-marker-case'

def test_crlf_marker_matches_crlf_source(case):
    path,_=case.setup(data=b'body\r\n#TAIL\r\nsafe\r\n',marker='#TAIL\r\n')
    assert case.worker.load_task(path,case.runtime)['id']=='synthetic-marker-case'

def test_lf_marker_rejected_against_crlf_source(case):
    path,_=case.setup(data=b'body\r\n#TAIL\r\nsafe\r\n',marker='#TAIL\n')
    with pytest.raises(case.worker.WorkerHeld):
        case.worker.load_task(path,case.runtime)

@pytest.mark.parametrize('data,marker',[(b'body\nsafe\n','#TAIL'),(b'body\n#TAIL\n#TAIL\nsafe\n','#TAIL')])
def test_missing_or_duplicate_marker_rejected(case,data,marker):
    path,_=case.setup(data=data,marker=marker)
    with pytest.raises(case.worker.WorkerHeld):
        case.worker.load_task(path,case.runtime)

def test_missing_source_with_preserve_suffix_holds(case):
    path,_=case.setup(data=None,marker='#TAIL')
    with pytest.raises(case.worker.WorkerHeld):
        case.worker.load_task(path,case.runtime)

@pytest.mark.parametrize('marker',['',123,False,'\ud800'])
def test_invalid_marker_types_hold_before_admission(case,marker):
    path,_=case.setup(marker=marker)
    with pytest.raises(case.worker.WorkerHeld):
        case.run(path)
    assert case.calls==[]
    assert list(case.runs.iterdir())==[]

def test_text_contains_missing_output_still_admitted(case):
    path,_=case.setup(data=None,kind='text_contains')
    assert case.worker.load_task(path,case.runtime)['id']=='synthetic-marker-case'

def test_invalid_instruction_holds(case):
    path,t=case.setup()
    t['instruction']=''
    path.write_text(json.dumps(t),encoding='utf-8')
    with pytest.raises(case.worker.WorkerHeld):
        case.worker.load_task(path,case.runtime)

def test_unselected_check_path_holds(case):
    path,t=case.setup()
    t['checks'][0]['path']='other.py'
    path.write_text(json.dumps(t),encoding='utf-8')
    with pytest.raises(case.worker.WorkerHeld):
        case.worker.load_task(path,case.runtime)

# PROTECTED SYNTHETIC WORKER FIXTURE
from pathlib import Path
from types import SimpleNamespace
import importlib.util
import json

@pytest.fixture
def case(tmp_path,monkeypatch):
    spec=importlib.util.spec_from_file_location('synthetic_marker_worker',(Path(__file__).resolve().parents[1]/'integrations/local_worker_candidate.py'))
    w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
    source=tmp_path/'source';source.mkdir();runs=tmp_path/'runs';runs.mkdir()
    runtime={'source_root':str(source),'run_root':str(runs)}
    def setup(data=b'body\n#TAIL\nsafe\n',marker='#TAIL',kind='preserve_suffix'):
        p=source/'sample.py'
        if data is not None:p.write_bytes(data)
        t={'schema':'onoes-local-worker-task/v1','id':'synthetic-marker-case','instruction':'Synthetic unit task.','allowed_files':['sample.py'],'context_files':[],'checks':[{'type':kind,'path':'sample.py',**({'marker':marker}if kind=='preserve_suffix'else{'fragments':['done']})}],'repairs':0}
        path=tmp_path/'task.json';path.write_text(json.dumps(t),encoding='utf-8')
        return path,t
    calls=[]
    def forbidden(*a,**kw):calls.append('unexpected');raise AssertionError('Model/route must not be called')
    monkeypatch.setattr(w,'load_runtime',lambda *a:runtime)
    def run(path):return w.run_task(path,tmp_path/'not-read-runtime.json','a'*64,backend=forbidden,preflight=forbidden)
    return SimpleNamespace(worker=w,setup=setup,runtime=runtime,run=run,calls=calls,runs=runs)
