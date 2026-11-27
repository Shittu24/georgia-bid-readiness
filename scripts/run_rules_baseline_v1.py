"""Deterministic development baseline. No model, answer key or database access."""
from pathlib import Path
import argparse,json,re,hashlib
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1]
SNAPSHOT='20261020T195757276774Z'
TRIGGER=re.compile(r'\b(must|shall|may not|required to|are to be|no later than|deadline|mandatory|will not be considered|only between|responsib(?:le|ility))\b',re.I)
AGENCY=re.compile(r'^\s*(?:the\s+)?(?:city|county|agency|owner)\b',re.I)

def extract(item):
 targets=[p for p in item['context_pages'] if p['is_target']]
 if len(targets)!=1 or targets[0]['page_id']!=item['target_page_id']:raise ValueError('Target mismatch')
 page=targets[0];blocks=[]
 for n,line in enumerate(page['text'].splitlines(),1):
  if not line.strip():continue
  if not blocks or n!=blocks[-1][-1]['line_number']+1:blocks.append([])
  blocks[-1].append(dict(page_id=page['page_id'],page_number=page['page_number'],line_number=n,quote=line))
 candidates=[]
 for block in blocks:
  text=' '.join(x['quote'].strip() for x in block)
  # A section label is not by itself a bidder action. Keep all other text
  # intact; rules intentionally select spans rather than inventing paraphrases.
  if re.fullmatch(r'(?:SECTION\s+\w+|\d+(?:\.\d+)+)\s+[^.!?]+',text,re.I) and len(block)==1:continue
  if not TRIGGER.search(text) or AGENCY.match(text):continue
  identity=json.dumps([page['page_id'],[x['line_number'] for x in block]],separators=(',',':'))
  candidates.append(dict(candidate_id='rules-'+hashlib.sha256(identity.encode()).hexdigest()[:20],
   target_page_id=page['page_id'],document_id=item['document_id'],page_number=page['page_number'],
   requirement=text,category='unknown',stage='unknown',condition=None,deadline_text=None,
   evidence=block,review_status='unreviewed',method='rules_v1',
   limitations=['May contain multiple obligations or non-obligation text.','Dates and conditions are not normalized; null means not extracted.']))
 return candidates

def run(root):
 folder=root/'data/labels/requirement_pilot_v1/snapshots'/SNAPSHOT
 source=folder/'development_inputs.jsonl';raw=source.read_bytes()
 manifest=json.loads((folder/'snapshot_manifest.json').read_text(encoding='utf-8'))
 if hashlib.sha256(raw).hexdigest()!=manifest['snapshot_hashes']['development_inputs.jsonl']:raise ValueError('Input hash mismatch')
 items=[json.loads(s) for s in raw.decode('utf-8').splitlines() if s.strip()]
 results=[dict(target_page_id=i['target_page_id'],document_id=i['document_id'],page_number=i['page_number'],candidates=extract(i)) for i in items]
 run_id=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
 out=root/'experiments/core_finish/rules_v1'/run_id;out.mkdir(parents=True,exist_ok=False)
 def save(n,v):(out/n).write_text(json.dumps(v,indent=2,ensure_ascii=False),encoding='utf-8')
 save('predictions.json',results)
 save('input_pages.json',items)
 summary=dict(method='rules_v1',pages=len(items),candidate_spans=sum(len(x['candidates']) for x in results),
  empty_pages=sum(not x['candidates'] for x in results),accuracy='Not scored',gold_labels_read=False,
  input_sha256=hashlib.sha256(raw).hexdigest(),script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
  limitations='Paragraph trigger baseline; no atomic splitting, cross-page completion, date normalization or stage classification. Unknown/absent fields count as misses on applicable field evaluations.')
 save('summary.json',summary)
 save('review_template.json',dict(status='pending',instructions='Use docs/core_scoring_protocol_v1.md. Do not infer accuracy from span counts.',decisions=[dict(candidate_id=c['candidate_id'],page_id=c['target_page_id'],matched_gold_id=None,action_supported=None,evidence_sufficient=None,condition_correct=None,deadline_correct=None,notes='') for x in results for c in x['candidates']]))
 print(json.dumps(summary,indent=2));print('Results:',out)
 return out
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--project',type=Path,default=ROOT);run(p.parse_args().project)
