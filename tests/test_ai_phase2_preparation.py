import importlib.util
from pathlib import Path
import pytest
path=Path(__file__).resolve().parents[1]/'scripts/prepare_ai_phase2.py'
spec=importlib.util.spec_from_file_location('prep',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def job():
 return m.make_job(dict(document_id='test',page_number=2,target_page_id='b',context_pages=[dict(page_id='a',page_number=1,is_target=False,text='Earlier instruction.'),dict(page_id='b',page_number=2,is_target=True,text='  Sign the form.\nReturn it.')]))
def prediction(ids):return [dict(requirement='Sign the form.',condition=None,deadline_text=None,evidence_ids=ids)]
def test_exact_source_preserved():
 result=m.resolve_evidence(prediction(['T001']),job())
 assert result[0]['evidence']==[dict(page_number=2,quote='  Sign the form.')]
def test_unknown_id_rejected():
 with pytest.raises(ValueError,match='Unknown'):m.resolve_evidence(prediction(['T999']),job())
def test_context_only_rejected():
 with pytest.raises(ValueError,match='Context-only'):m.resolve_evidence(prediction(['C001']),job())
def test_cross_page_support_allowed():
 assert len(m.resolve_evidence(prediction(['C001','T001']),job())[0]['evidence'])==2
def test_negative_page_output_allowed():assert m.resolve_evidence([],job())==[]
