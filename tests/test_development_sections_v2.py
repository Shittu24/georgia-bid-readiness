import copy,importlib.util,json,hashlib
from pathlib import Path
import pytest
spec=importlib.util.spec_from_file_location('passages',Path(__file__).resolve().parents[1]/'scripts/prepare_development_sections_v2.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def item(text,context='Previous instruction.'):
 return dict(target_page_id='p2',document_id='test',page_number=2,context_pages=[dict(page_id='p1',page_number=1,is_target=False,text=context),dict(page_id='p2',page_number=2,is_target=True,text=text)])
def test_coverage_and_whitespace():
 i=item('  First line.\nSecond line.\n\nHeading\n\nLast line.');jobs=m.make_passages(i,20)
 assert m.verify_coverage([i],jobs)['target_lines']==4
 assert jobs[0]['evidence_map']['T001']['quote']=='  First line.'
def test_heading_not_filtered():
 jobs=m.make_passages(item('Required Forms for Submission'))
 assert len(jobs)==1 and len(jobs[0]['evidence_map'])==1
def test_blank_page_retained():
 i=item(' \n\n');jobs=m.make_passages(i)
 assert len(jobs)==1 and m.verify_coverage([i],jobs)['target_lines']==0
def test_context_excluded_from_prompt():
 j=m.make_passages(item('Target text.',context='SECRET CONTEXT ONLY'))[0]
 assert j['boundary_context'] and 'SECRET CONTEXT ONLY' not in j['messages'][-1]['content']
def test_long_line_not_truncated():
 i=item('A'*100);j=m.make_passages(i,10)
 assert j[0]['oversized_line'] and m.verify_coverage([i],j)['target_lines']==1
def test_duplicate_coverage_rejected():
 i=item('One');j=m.make_passages(i)
 with pytest.raises(ValueError,match='duplicate'):m.verify_coverage([i],j+j)
def test_missing_coverage_rejected():
 i=item('One\n\n1.1 Submission\nTwo');j=m.make_passages(i)
 with pytest.raises(ValueError,match='Dropped'):m.verify_coverage([i],j[:1])
def test_changed_text_rejected():
 i=item('One');j=m.make_passages(i);j[0]['evidence_map']['T001']['quote']='Changed'
 with pytest.raises(ValueError,match='changed'):m.verify_coverage([i],j)
def test_deterministic_ids():
 i=item('One\n\nTwo');assert m.make_passages(i)==m.make_passages(copy.deepcopy(i))
def test_false_target_identity_rejected():
 i=item('One');i['target_page_id']='wrong'
 with pytest.raises(ValueError,match='identity'):m.make_passages(i)
def test_invalid_preceding_page_rejected():
 i=item('One');i['context_pages'][0]['page_number']=9
 with pytest.raises(ValueError,match='preceding'):m.make_passages(i)

def fixture_root(tmp_path):
 folder=tmp_path/'data/labels/requirement_pilot_v1/snapshots'/m.SNAPSHOT;folder.mkdir(parents=True)
 items=[]
 for n in range(5):
  p=item('Synthetic text.');p['document_id']='commerce-ga-25-012-original'
  p['target_page_id']=f'p-{n}';p['context_pages'][-1]['page_id']=f'p-{n}';items.append(p)
 raw='\n'.join(json.dumps(p) for p in items).encode();(folder/'development_inputs.jsonl').write_bytes(raw)
 (folder/'snapshot_manifest.json').write_text(json.dumps({'snapshot_hashes':{'development_inputs.jsonl':hashlib.sha256(raw).hexdigest()}}))
 return folder
def test_source_checksum_rejected(tmp_path):
 folder=fixture_root(tmp_path);(folder/'development_inputs.jsonl').write_text('tampered')
 with pytest.raises(ValueError,match='checksum'):m.prepare(tmp_path)
def test_repeat_safe_and_changed_output_blocked(tmp_path):
 fixture_root(tmp_path);first=m.prepare(tmp_path);assert m.prepare(tmp_path)==first
 output=tmp_path/'experiments/requirement_phase2_passages_v2/prepared/development_passages.json';output.write_text('user changes')
 with pytest.raises(ValueError,match='overwrite'):m.prepare(tmp_path)
 assert output.read_text()=='user changes'

def test_deadline_and_address_stay_with_instruction():
 i=item('SUBMISSIONS ARE DUE NO LATER THAN\n\nDecember 22 at 2 pm\n\nCity Hall\n110 State Street')
 jobs=m.make_passages(i,10)
 assert len(jobs)==1 and len(jobs[0]['evidence_map'])==4
 assert jobs[0]['section_over_advisory_limit']

def test_timetable_and_submission_are_separate_intact_sections():
 i=item('1.1 INFORMATION\n\nMandatory meeting May 13\n\nDeadline May 30\n\n1.2 SUBMISSION\nOne original\n\nDelivery address')
 jobs=m.make_passages(i,5)
 assert len(jobs)==2
 assert [len(j['evidence_map']) for j in jobs]==[3,3]
 assert m.verify_coverage([i],jobs)['all_target_lines_covered_once']

def test_prompt_has_no_copyable_answer_or_fake_evidence_id():
 assert 'one actionable obligation' not in m.SYSTEM
 assert 'T024' not in m.SYSTEM
