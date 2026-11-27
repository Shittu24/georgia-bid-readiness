"""UI tests use synthetic service responses; database behavior is tested separately."""
from pathlib import Path
import sys
import copy
from contextlib import nullcontext
import pytest
pytest.importorskip('streamlit')
from streamlit.testing.v1 import AppTest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.transformation import interactive_review as service

class Connection:
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def transaction(self):return nullcontext()
    def execute(self,*args):pass

@pytest.fixture
def app(monkeypatch):
    import psycopg
    monkeypatch.setattr(psycopg,'connect',lambda **kw:Connection())
    monkeypatch.setattr(service,'rows',lambda conn,sql,args=():[dict(solicitation_id='sample',title='Sample solicitation')] if 'FROM core.solicitations' in sql else [])
    q=dict(candidate_id='candidate',document_id='sample-original',page_number=1,review_status='unreviewed',resolved_by_split=False,requirement_text='Sign the proposal.')
    monkeypatch.setattr(service,'queue',lambda *args:[q])
    item=dict(item_id='review-1',canonical_id=None,document_id='sample-original',page_number=1,source_type='accepted_ungrouped',stage='unknown',category='unknown',requirement='Sign the proposal.',condition=None,deadline_text=None,evidence=[dict(page_number=1,quote='Sign the proposal.')])
    monkeypatch.setattr(service,'checklist',lambda *args:[item])
    snap=dict(candidate=dict(original_prediction={'requirement':'Sign the proposal.'},requirement_text='Sign the proposal.',condition_text=None,deadline_text=None),
       pages=[dict(page_number=1,page_role='target',clean_text='Sign the proposal.',local_path='missing.pdf',document_id='sample-original',input_position=1)],
       latest=None,claims=[dict(claimed_page_number=1,quote_text='Sign the proposal.')],split_origins=[],token='test-token')
    monkeypatch.setattr(service,'snapshot',lambda *args:copy.deepcopy(snap))
    at=AppTest.from_file(str(ROOT/'app/core_app.py'),default_timeout=20).run()
    return at,snap

def test_checklist_renders_and_downloads(app):
    at,_=app
    assert not at.exception
    assert at.metric[0].value=='1'
    assert len(at.get('download_button'))==2

def test_amendment_empty_state(app):
    at,_=app;at.radio[0].set_value('Amendment history').run()
    assert not at.exception and any('No amendment' in i.value for i in at.info)

def test_review_form_requires_approval(app):
    at,_=app;at.radio[0].set_value('Review candidates').run()
    assert not at.exception
    at.button[-1].click().run()
    assert not at.exception and any('Confirm' in e.value for e in at.error)

def test_review_save_passes_edited_content(app,monkeypatch):
    at,_=app;calls=[]
    monkeypatch.setattr(service,'save_review',lambda *a,**kw:calls.append((a,kw)) or 'event')
    at.radio[0].set_value('Review candidates').run()
    next(w for w in at.text_input if w.label=='Reviewer name or NetID').set_value('reviewer')
    next(w for w in at.selectbox if w.label=='Decision').set_value('accepted')
    next(w for w in at.text_area if w.label=='Reviewed requirement').set_value('Sign the proposal.')
    next(w for w in at.text_area if w.label=='Reason for this decision').set_value('Checked source')
    at.checkbox[0].check();at.button[-1].click().run()
    assert not at.exception and len(calls)==1
    assert calls[0][0][6]['evidence']==[dict(page_number=1,quote='Sign the proposal.')]
    assert at.success

def test_split_parent_has_no_save_form(app):
    at,snap=app;snap['split_origins']=[dict(split_id='split')]
    at.radio[0].set_value('Review candidates').run()
    assert not at.exception and not at.get('form')
    assert any('split requirements' in i.value for i in at.info)

def test_connection_failure_visible(monkeypatch):
    import psycopg
    def fail(**kw):raise psycopg.OperationalError('offline')
    monkeypatch.setattr(psycopg,'connect',fail)
    at=AppTest.from_file(str(ROOT/'app/core_app.py'),default_timeout=20).run()
    assert not at.exception and any('PostgreSQL is unavailable' in e.value for e in at.error)
