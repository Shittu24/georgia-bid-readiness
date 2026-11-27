from pathlib import Path
import io,os,shutil,sys,json,uuid
import pytest
import psycopg
from psycopg import sql
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from src.ingestion import upload_packet as m
from src.transformation import interactive_review as reviews

def pdf(text='Vendors must sign the proposal.'):
    w=PdfWriter();page=w.add_blank_page(width=612,height=792)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):w._add_object(font)})})
    stream=DecodedStreamObject();stream.set_data(('BT /F1 12 Tf 50 700 Td ('+text+') Tj ET').encode())
    page[NameObject('/Contents')]=w._add_object(stream);b=io.BytesIO();w.write(b);return b.getvalue()
def uploads(text='Vendors must sign the proposal.'):
    return [dict(filename='original.pdf',data=pdf(text),document_type='original',amendment_number=None)]
def stage(root,items=None):return m.stage(root,'Test agency','TEST-1','Synthetic solicitation','',items or uploads())

def test_duplicate_role_rejected(tmp_path):
    with pytest.raises(ValueError,match='Exactly one'):stage(tmp_path,uploads()+uploads('Another original.'))
def test_non_pdf_rejected(tmp_path):
    u=uploads();u[0]['data']=b'not a pdf'
    with pytest.raises(ValueError,match='must be a PDF'):stage(tmp_path,u)
def test_duplicate_file_rejected(tmp_path):
    u=uploads();u.append(dict(u[0],document_type='addendum',amendment_number=1))
    with pytest.raises(ValueError,match='same PDF'):stage(tmp_path,u)
def test_path_escape_rejected(tmp_path):
    with pytest.raises(ValueError,match='outside'):m.checked(tmp_path,'../outside.pdf')
def test_staging_hash_checked(tmp_path):
    request=stage(tmp_path);data=json.loads(request.read_text());p=tmp_path/data['documents'][0]['path'];p.write_bytes(b'changed')
    with pytest.raises(ValueError,match='hash mismatch'):stage(tmp_path)

@pytest.fixture
def sandbox(tmp_path):
    if os.environ.get('GBR_RUN_DB_TESTS')!='1':pytest.skip('Opt-in isolated database tests')
    cfg=reviews.settings();admin=dict(cfg,dbname='postgres');name='gbr_upload_test_'+uuid.uuid4().hex[:16]
    with psycopg.connect(**admin,autocommit=True) as conn:conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    testcfg=dict(cfg,dbname=name)
    try:
        with psycopg.connect(**testcfg) as conn:
            for n in ['001_core_schema.sql','002_requirement_processing.sql','003_canonical_requirements.sql','004_split_requirements.sql','005_split_closeout.sql']:
                conn.execute((ROOT/'warehouse/ddl'/n).read_text(encoding='utf-8'))
            conn.execute((ROOT/'warehouse/models/001_reporting_views.sql').read_text(encoding='utf-8'))
        for n in ['scripts/run_rules_baseline_v1.py','src/extraction/pdf_text.py']:
            dest=tmp_path/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,dest)
        yield tmp_path,testcfg
    finally:
        with psycopg.connect(**admin,autocommit=True) as conn:
            conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))

def test_repeat_and_review_export(sandbox):
    root,cfg=sandbox;request=stage(root);first=m.run(root,request,cfg);again=m.run(root,request,cfg)
    assert first==again and first['candidate_spans']==1
    with psycopg.connect(**cfg,autocommit=True) as c:
        assert c.execute('SELECT count(*) FROM core.requirement_candidates').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM core.pipeline_runs').fetchone()[0]==2
        q=reviews.queue(c,first['solicitation_id']);s=reviews.snapshot(c,q[0]['candidate_id'])
        p=s['candidate']['original_prediction']
        reviews.save_review(c,q[0]['candidate_id'],s['token'],'accepted','test reviewer','Checked synthetic PDF',p,approved=True)
        assert len(reviews.checklist(c,first['solicitation_id']))==1
        assert reviews.csv_bytes(reviews.checklist(c,first['solicitation_id']))

def test_changed_version_preserves_old(sandbox):
    root,cfg=sandbox;m.run(root,stage(root),cfg);m.run(root,stage(root,uploads('Vendors must return a signed proposal.')),cfg)
    with psycopg.connect(**cfg) as c:
        assert c.execute('SELECT count(*) FROM core.document_versions').fetchone()[0]==2
        assert c.execute('SELECT count(*) FROM core.documents').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM core.requirement_candidates').fetchone()[0]==2

def test_heading_has_no_candidates_and_flag_remains(sandbox):
    root,cfg=sandbox;r=m.run(root,stage(root,uploads('Required Forms for Submission')),cfg)
    assert r['candidate_spans']==0 and r['pages_needing_review']==1
    with psycopg.connect(**cfg) as c:
        assert c.execute('SELECT count(*) FROM core.model_responses').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM core.page_reviews').fetchone()[0]==0

def test_addendum_number_preserved(sandbox):
    root,cfg=sandbox;u=uploads();u.append(dict(filename='addendum.pdf',data=pdf('Bidders must sign this addendum.'),document_type='addendum',amendment_number=3))
    r=m.run(root,stage(root,u),cfg);assert r['documents']==2
    with psycopg.connect(**cfg) as c:assert c.execute("SELECT amendment_number FROM core.documents WHERE document_type='addendum'").fetchone()[0]==3

def test_candidate_transaction_failure_retry(sandbox,monkeypatch):
    from src.transformation import warehouse_loader as wl
    root,cfg=sandbox;request=stage(root);original=wl.insert_or_verify
    def fail(cur,table,data):
        if table=='requirement_evidence':raise ValueError('Synthetic mid-batch error')
        return original(cur,table,data)
    monkeypatch.setattr(wl,'insert_or_verify',fail)
    with pytest.raises(ValueError,match='mid-batch'):m.run(root,request,cfg)
    with psycopg.connect(**cfg) as c:
        assert c.execute('SELECT count(*) FROM core.requirement_candidates').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM core.page_extractions').fetchone()[0]==1
    monkeypatch.setattr(wl,'insert_or_verify',original)
    assert m.run(root,request,cfg)['candidate_spans']==1

def test_corrupt_upload_rejected_before_db(sandbox):
    root,cfg=sandbox;request=stage(root);req=json.loads(request.read_text());(root/req['documents'][0]['path']).write_bytes(b'corrupt')
    with pytest.raises(ValueError,match='changed'):m.run(root,request,cfg)
    with psycopg.connect(**cfg) as c:assert c.execute('SELECT count(*) FROM core.solicitations').fetchone()[0]==0

def test_uploaded_packet_visible_in_app(sandbox,monkeypatch):
    pytest.importorskip('streamlit')
    from streamlit.testing.v1 import AppTest
    root,cfg=sandbox;m.run(root,stage(root),cfg)
    monkeypatch.setattr(reviews,'settings',lambda:cfg)
    app=AppTest.from_file(str(ROOT/'app/upload_app.py'),default_timeout=20).run()
    assert not app.exception
    app.switch_page('app_pages/review_checklist_v2.py').run()
    assert not app.exception
    assert app.metric[1].value=='1'
    assert any('unresolved page flags' in x.value for x in app.warning)
    app.radio[0].set_value('Review candidates').run()
    assert not app.exception
    next(x for x in app.text_input if x.label=='Reviewer name or NetID').set_value('test reviewer')
    next(x for x in app.selectbox if x.label=='Decision').set_value('accepted')
    next(x for x in app.text_area if x.label=='Reason for this decision').set_value('Checked synthetic PDF')
    app.checkbox[0].check();app.button[-1].click().run()
    assert not app.exception and app.success
    app.radio[0].set_value('Checklist').run()
    assert not app.exception and app.metric[0].value=='1'
    assert len(app.get('download_button'))==2
