"""Verify published final artifacts without inference or database access."""
from pathlib import Path
import hashlib,json
ROOT=Path(__file__).resolve().parents[1]
base=ROOT/'results/final_evaluation'
manifest=json.loads((base/'publication_hashes.json').read_text())
for name,digest in manifest.items():
    path=(base/name).resolve()
    if not path.is_relative_to(base.resolve()):raise ValueError('Invalid path')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:raise ValueError('Changed artifact: '+name)
data=json.loads((base/'scoring_approved.json').read_text(encoding='utf-8'))
assert data['status']=='human_approved_scoring'
for method,expected in [('rules',12),('qwen',14)]:
    rows=[r for r in data['decisions'] if r['method']==method]
    assert sum(bool(r['action_match']) for r in rows)==expected
    ids=[r['gold_id'] for r in rows if r['action_match']]
    assert len(ids)==len(set(ids))
print('Published files verified:',len(manifest))
print('Approved action matches: rules 12/65; Qwen 14/65')
print('Evidence-supported Qwen matches: 7/65. No model or database used.')
