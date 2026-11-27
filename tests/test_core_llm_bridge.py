from pathlib import Path
import importlib.util,json,sys,shutil
import pytest
import psycopg
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.extraction import core_llm_bridge as m
from src.transformation import interactive_review as review
spec=importlib.util.spec_from_file_location('upload_fixture_llm',ROOT/'tests/test_upload_packet.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
sandbox=fixture.sandbox

def minimal_job():return dict(evidence_map={'T001':dict(quote='Vendors must sign.',page_number=1)})
def prediction():return dict(requirement='Sign the proposal.',condition=None,deadline_text=None,evidence_ids=['T001'])
def test_unknown_ids_fail():
    p=prediction();p['evidence_ids']=['T999'];assert not m.validate(json.dumps([p]),minimal_job())['schema_valid']
def test_empty_is_valid():assert m.validate('[]',minimal_job())['schema_valid']
def test_nonstandard_json_rejected():assert not m.validate('[NaN]',minimal_job())['json_valid']
def test_truncated_even_valid_json_rejected():assert not m.validate('[]',minimal_job(),True)['schema_valid']
def test_whitespace_requirement_rejected():
    p=prediction();p['requirement']=' ';assert not m.validate(json.dumps([p]),minimal_job())['schema_valid']

@pytest.fixture
def prepared(sandbox):
    root,cfg=sandbox
    shutil.copyfile(ROOT/'scripts/prepare_development_sections_v2.py',root/'scripts/prepare_development_sections_v2.py')
    result=fixture.m.run(root,fixture.stage(root),cfg)
    with psycopg.connect(**cfg,autocommit=True) as c:batch=m.prepare(c,root,result['solicitation_id'],result['extraction_run_id'])
    folder,config,jobs,manifest=m.load_batch(root,batch['batch_path'])
    run=folder/'runs/synthetic-test';run.mkdir(parents=True)
    rc=dict(batch_path=batch['batch_path'],batch_manifest=manifest,model_id=m.MODEL,revision=m.REVISION,gpu='SYNTHETIC TEST - NO INFERENCE',
        generation=dict(max_new_tokens=2048,do_sample=False,num_beams=1,repetition_penalty=1.0,use_cache=True),compute_dtype='float32',attention='eager',quantization=config['quantization'])
    m.save(run/'run_config.json',rc)
    for i,j in enumerate(jobs,1):
        p=prediction();p['evidence_ids']=[next(iter(j['evidence_map']))]
        m.save(run/f'{i:04d}.json',dict(status='completed',passage_id=j['passage_id'],job_sha256=m.sha(m.encode(j)),raw_response=json.dumps([p]),input_tokens=10,output_tokens=30,generation_seconds=0.1,validation={'schema_valid':False}))
    finish(run,jobs)
    return root,cfg,run,result,jobs

def finish(run,jobs):
    m.save(run/'completion.json',dict(status='complete',run_config_sha256=m.sha((run/'run_config.json').read_bytes()),response_hashes={f'{i:04d}.json':m.sha((run/f'{i:04d}.json').read_bytes()) for i in range(1,len(jobs)+1)},receipt=None))

def test_preview_then_repeat_import_and_review(prepared):
    root,cfg,run,source,jobs=prepared
    with psycopg.connect(**cfg,autocommit=True) as c:
        before=c.execute('SELECT count(*) FROM core.model_runs').fetchone()[0]
        result=m.import_run(c,root,run)
        assert result['mode']=='preview_rolled_back' and c.execute('SELECT count(*) FROM core.model_runs').fetchone()[0]==before
        result=m.import_run(c,root,run,True);again=m.import_run(c,root,run,True)
        assert result==again and result['counts']['candidate_spans']==1
        q=[x for x in review.queue(c,source['solicitation_id']) if x['approach']=='qwen_sections_v2']
        assert len(q)==1 and q[0]['review_status']=='unreviewed'
        snap=review.snapshot(c,q[0]['candidate_id'])
        payload=dict(requirement='Sign the proposal.',condition=None,deadline_text=None,evidence=[dict(page_number=1,quote='Vendors must sign the proposal.')])
        review.save_review(c,q[0]['candidate_id'],snap['token'],'accepted','synthetic reviewer','Source checked',payload,approved=True)
        assert len(review.checklist(c,source['solicitation_id']))==1

def test_unknown_id_preserved_without_candidate(prepared):
    root,cfg,run,_,jobs=prepared;r=m.read(run/'0001.json');p=prediction();p['evidence_ids']=['T999'];r['raw_response']=json.dumps([p]);m.save(run/'0001.json',r);finish(run,jobs)
    with psycopg.connect(**cfg,autocommit=True) as c:
        result=m.import_run(c,root,run,True)
        assert result['counts']['invalid_responses']==1 and result['counts']['candidate_spans']==0
        row=c.execute('SELECT raw_response,schema_valid FROM core.model_responses WHERE model_run_id=%s',(result['model_run_id'],)).fetchone()
        assert 'T999' in row[0] and row[1] is False

def test_tampered_response_stops(prepared):
    root,cfg,run,_,_=prepared;(run/'0001.json').write_text('{}')
    with psycopg.connect(**cfg,autocommit=True) as c:
        with pytest.raises(ValueError,match='artifact changed'):m.import_run(c,root,run,True)

def test_missing_job_stops(prepared):
    root,cfg,run,_,_=prepared;completion=m.read(run/'completion.json');completion['response_hashes']={};m.save(run/'completion.json',completion)
    with psycopg.connect(**cfg,autocommit=True) as c:
        with pytest.raises(ValueError,match='Missing'):m.import_run(c,root,run,True)

def test_source_change_stops_all_inserts(prepared):
    root,cfg,run,source,_=prepared
    with psycopg.connect(**cfg,autocommit=True) as c:
        c.execute("UPDATE core.page_extractions SET clean_text='Changed' WHERE extraction_run_id=%s",(source['extraction_run_id'],))
        before=c.execute('SELECT count(*) FROM core.model_runs').fetchone()[0]
        with pytest.raises(ValueError,match='Warehouse source'):m.import_run(c,root,run,True)
        assert c.execute('SELECT count(*) FROM core.model_runs').fetchone()[0]==before

def test_changed_settings_rejected(prepared):
    root,cfg,run,_,jobs=prepared;rc=m.read(run/'run_config.json');rc['compute_dtype']='bfloat16';m.save(run/'run_config.json',rc);finish(run,jobs)
    with psycopg.connect(**cfg,autocommit=True) as c:
        with pytest.raises(ValueError,match='settings differ'):m.import_run(c,root,run,True)

def test_batch_changed_rejected(prepared):
    root,cfg,run,_,_=prepared;batch=run.parents[1];(batch/'jobs.json').write_text('[]')
    with psycopg.connect(**cfg,autocommit=True) as c:
        with pytest.raises(ValueError,match='checksum'):m.import_run(c,root,run,True)

def test_app_prepares_chosen_source(prepared,monkeypatch):
    pytest.importorskip('streamlit')
    from streamlit.testing.v1 import AppTest
    root,cfg,run,source,jobs=prepared;calls=[]
    monkeypatch.setattr(review,'settings',lambda:cfg)
    def record(conn,project,sid,runid):
        calls.append((sid,runid));return dict(batch_path='synthetic-test-only',pages=1,sections=1)
    monkeypatch.setattr(m,'prepare',record)
    app=AppTest.from_file(str(ROOT/'app/ai_app.py'),default_timeout=20).run()
    assert not app.exception
    next(x for x in app.button if x.label=='Prepare AI batch').click().run()
    assert not app.exception and calls==[(source['solicitation_id'],source['extraction_run_id'])]
    assert any('Prepared 1 sections' in x.value for x in app.success)

def test_app_separates_methods(prepared,monkeypatch):
    pytest.importorskip('streamlit')
    from streamlit.testing.v1 import AppTest
    root,cfg,run,source,jobs=prepared
    with psycopg.connect(**cfg,autocommit=True) as c:m.import_run(c,root,run,True)
    monkeypatch.setattr(review,'settings',lambda:cfg)
    app=AppTest.from_file(str(ROOT/'app/ai_app.py'),default_timeout=20).run()
    app.switch_page('app_pages/review_checklist_v3.py').run()
    assert not app.exception
    app.radio[0].set_value('Review candidates').run()
    methods=next(x for x in app.selectbox if x.label=='Extraction method')
    assert 'qwen_sections_v2' in methods.options and 'rules_v1' in methods.options
    methods.set_value('qwen_sections_v2').run()
    assert not app.exception
    assert len(next(x for x in app.selectbox if x.label=='Candidate').options)==1
