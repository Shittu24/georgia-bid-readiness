import importlib.util
from pathlib import Path
import pytest
s=importlib.util.spec_from_file_location('baseline',Path(__file__).resolve().parents[1]/'scripts/run_rules_baseline_v1.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def item(text):return dict(target_page_id='p',document_id='doc',page_number=2,context_pages=[dict(page_id='p',page_number=2,is_target=True,text=text)])
def test_negative_heading():assert m.extract(item('Required Forms for Submission'))==[]
def test_source_exact():
 r=m.extract(item('  Vendors must sign.\nReturn the form.'))[0]
 assert r['evidence'][0]['quote']=='  Vendors must sign.'
 assert r['evidence'][1]['line_number']==2
def test_context_not_extracted():
 i=item('Introduction');i['context_pages'].insert(0,dict(page_id='old',page_number=1,is_target=False,text='Vendors must sign.'));assert m.extract(i)==[]
def test_conditional_not_invented():
 r=m.extract(item('Vendors must sign if selected.'))[0];assert 'if selected' in r['requirement'];assert r['condition'] is None
def test_unknown_stage():assert m.extract(item('Vendors shall sign.'))[0]['stage']=='unknown'
def test_agency_action():assert m.extract(item('The City shall publish an addendum.'))==[]
def test_identity():
 i=item('Vendors must sign.');i['target_page_id']='wrong'
 with pytest.raises(ValueError):m.extract(i)
