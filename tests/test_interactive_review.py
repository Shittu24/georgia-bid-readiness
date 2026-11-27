import copy
import importlib.util
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('interactive_review',ROOT/'src/transformation/interactive_review.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def payload():return dict(requirement='Sign the proposal.',condition=None,deadline_text=None,evidence=[dict(page_number=1,quote='Sign the proposal.')])
def pages():return [dict(page_number=1,page_role='target',clean_text='Sign the proposal.')]

def test_wrong_evidence_rejected():
    p=payload();p['evidence'][0]['quote']='Made up'
    with pytest.raises(ValueError,match='match exactly'):m.validate_payload(p,pages())
def test_context_only_rejected():
    p=pages();p[0]['page_role']='context'
    with pytest.raises(ValueError,match='target'):m.validate_payload(payload(),p)
def test_ambiguous_page_rejected():
    with pytest.raises(ValueError,match='exactly one'):m.validate_payload(payload(),pages()*2)
def test_csv_formula_guard():
    result=m.csv_bytes([dict(requirement='=1+1',evidence=[])])
    assert "'=1+1" in result.decode('utf-8-sig')
def test_classification_defaults():assert m.classification('old free text')==dict(stage='unknown',category='unknown')
def test_explicit_approval_required():
    with pytest.raises(ValueError,match='Confirm'):m.save_review(None,'c','token','accepted','human','reason',payload())

# Reuse the existing synthetic, rolled-back database fixture. No production
# candidates are selected or changed by these tests.
spec=importlib.util.spec_from_file_location('canonical_test_fixture',ROOT/'tests/test_canonical_requirements.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
bundle=fixture.bundle
setup=fixture.setup

def save(ctx,decision='accepted',p=None,token=None):
    snap=m.snapshot(ctx['conn'],ctx['original'])
    return m.save_review(ctx['conn'],ctx['original'],token or snap['token'],decision,'test reviewer','Reviewed synthetic source',p if p is not None else (payload() if decision=='accepted' else None),stage='at_submission',category='submission',approved=True)

def test_accept_and_export(setup):
    c=setup;save(c)
    found=m.checklist(c['conn'],c['sid'])
    assert len(found)==1 and found[0]['requirement']=='Sign the proposal.'
    assert found[0]['stage']=='at_submission' and found[0]['canonical_id'] is None

def test_reject_removes_current_checklist_preserves_history(setup):
    c=setup;save(c);save(c,'rejected')
    assert m.checklist(c['conn'],c['sid'])==[]
    assert c['conn'].execute('SELECT count(*) FROM core.requirement_reviews WHERE candidate_id=%s',(c['original'],)).fetchone()[0]==2

def test_stale_review_fails(setup):
    c=setup;old=m.snapshot(c['conn'],c['original'])['token'];save(c)
    with pytest.raises(ValueError,match='changed'):save(c,'rejected',token=old)

def test_invalid_quote_does_not_save(setup):
    c=setup;p=payload();p['evidence'][0]['quote']='Not the source'
    with pytest.raises(ValueError,match='match exactly'):save(c,p=p)
    assert c['conn'].execute('SELECT count(*) FROM core.requirement_reviews WHERE candidate_id=%s',(c['original'],)).fetchone()[0]==0

def test_changed_source_rejected(setup):
    c=setup;old=m.snapshot(c['conn'],c['original'])['token']
    c['conn'].execute('''UPDATE core.page_extractions SET clean_text='Different source'
        WHERE document_id=(SELECT p.document_id FROM core.response_pages p JOIN core.requirement_candidates x USING(response_id)
        WHERE x.candidate_id=%s AND p.page_role='target') AND page_number=1''',(c['original'],))
    with pytest.raises(ValueError,match='changed'):save(c,token=old)

def test_revised_canonical_is_not_duplicated(setup):
    c=setup;rid=fixture.review(c,c['original'],'first');fixture.assertion(c,fixture.group(c),rid,'first-assertion')
    assert len(m.checklist(c['conn'],c['sid']))==1
    save(c)
    rows=m.checklist(c['conn'],c['sid'])
    assert len(rows)==1 and rows[0]['source_type']=='accepted_ungrouped'

def test_split_parent_blocked(setup):
    from psycopg.types.json import Jsonb
    c=setup
    c['conn'].execute('''INSERT INTO core.split_requirements(split_id,anchor_candidate_id,proposed_payload,proposed_by,rationale)
        VALUES(%s,%s,%s,'test','split')''',(c['prefix'],c['original'],Jsonb(payload())))
    c['conn'].execute('INSERT INTO core.split_requirement_origins VALUES(%s,%s)',(c['prefix'],c['original']))
    with pytest.raises(ValueError,match='split requirements'):save(c)

def test_new_review_invalidates_old_relation(setup):
    c=setup;a,b=fixture.pair(c);lid=fixture.relation(c,a,b);fixture.relation_review(c,lid,'confirmed')
    assert fixture.usable(c,lid)
    save(c)
    assert not fixture.usable(c,lid)
