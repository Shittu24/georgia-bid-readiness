"""Final-evaluation preparation. No model inference or database writes."""
from pathlib import Path
import json, hashlib, argparse, html, importlib.util

def sha(b): return hashlib.sha256(b).hexdigest()
def write(p,x): p.write_text(json.dumps(x,indent=2,ensure_ascii=False),encoding='utf-8')
def load_module(p,name):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def verify(root):
 expected=json.loads((Path(__file__).parent/'expected_source_hashes.json').read_text())['files']
 result={}
 for name,h in expected.items():
  p=root/name
  if not p.is_file():raise ValueError('Missing project file: '+name)
  b=p.read_bytes();actual=sha(b)
  # Downloads can normalize line endings; compare code text without changing either file.
  ref=(Path(__file__).parent/'reference'/name).read_bytes()
  normalized=lambda v:v.decode('utf-8-sig').replace('\r\n','\n').replace('\r','\n')
  if actual!=h and normalized(b)!=normalized(ref):raise ValueError('Code differs from supplied snapshot: '+name)
  result[name]={'sha256':actual,'reference_sha256':h,'line_endings_only':actual!=h}
 return result

def prepare(root,packet,sid,out,unseen):
 if not unseen:raise ValueError('Confirm this solicitation was not used to tune prompts or rules with --confirm-unseen')
 if out.exists():raise ValueError('Output already exists; preserve it and choose a new folder')
 hashes=verify(root)
 files=sorted(packet.glob('*.pdf'))
 if not files:raise ValueError('Put original PDF and any addenda in the packet folder')
 from pypdf import PdfReader
 pages=[];sources=[];seen=set()
 for f in files:
  digest=sha(f.read_bytes())
  if digest in seen:raise ValueError('Duplicate PDF content: '+f.name)
  seen.add(digest);reader=PdfReader(f)
  doc=sid+'-'+f.stem
  sources.append({'filename':f.name,'sha256':digest,'pages':len(reader.pages)})
  for n,p in enumerate(reader.pages,1):
   text=p.extract_text() or ''
   pid=sha(json.dumps([sid,doc,digest,n]).encode())
   pages.append({'target_page_id':pid,'document_id':doc,'page_number':n,'document_sha256':digest,
    'context_pages':[{'page_id':pid,'page_number':n,'is_target':True,'text':text}],
    'needs_text_review':len(''.join(text.split()))<40})
 out.mkdir(parents=True)
 write(out/'input_pages.json',pages)
 write(out/'gold_working.json',{'status':'draft','reviewer':None,'pages':[{'page_id':p['target_page_id'],'page_number':p['page_number'],'document_id':p['document_id'],'reviewed':False,'text_verified':False,'requirements':[]} for p in pages]})
 protocol={'status':'prepared_for_labeling_not_run','solicitation_id':sid,'unseen_attestation':unseen,
 'scope':'Explicit bidder submission/eligibility obligations; exclude service scope, agency actions, permissions, recommendations and precedence rules. Include should only if tied to rejection.',
 'selection':'All pages in supplied packet, including negative pages. No selection based on predictions.',
 'methods':['unchanged rules_v1','unchanged Qwen sections_v2'],
 'model':'Qwen/Qwen2.5-3B-Instruct','revision':'aa8e72537993ba99e69dfaafa59ed015b17504d1',
 'source_files':sources,'code_hashes':hashes,'input_sha256':sha((out/'input_pages.json').read_bytes()),
 'scoring':'One prediction to at most one atomic gold requirement and vice versa. Compound outputs earn at most one match. Report action and evidence-grounded precision/recall/F1 separately. Invalid outputs yield zero usable predictions; gold omissions remain FN.',
 'limitations':'One solicitation is a small case study, not broad reliability. Human review of labels and semantic matches required. No database changes.'}
 write(out/'protocol.json',protocol)
 parts=['<!doctype html><meta charset="utf-8"><title>Final evaluation source review</title><style>body{font:17px system-ui;margin:35px;max-width:1000px}pre{white-space:pre-wrap;background:#f3f3f3;padding:20px}</style><h1>Label sources before inference</h1><p>Verify each extracted page against the PDF. Blank requirements lists are unfinished labels, not negative-page approvals.</p>']
 for p in pages:
  parts.append('<h2>'+html.escape(p['document_id'])+' — PDF page '+str(p['page_number'])+'</h2><p>Text review flag: '+str(p['needs_text_review'])+'</p><pre>'+html.escape(p['context_pages'][0]['text'])+'</pre>')
 (out/'source_review.html').write_text(''.join(parts),encoding='utf-8')
 print('Prepared',len(files),'PDFs;',len(pages),'pages. No inference or gold approval occurred.')
 print('Output:',out)

def freeze(root,out):
 protocol=json.loads((out/'protocol.json').read_text());current=verify(root)
 if current!=protocol['code_hashes']:raise ValueError('Code changed since preparation')
 if sha((out/'input_pages.json').read_bytes())!=protocol['input_sha256']:raise ValueError('Input pages changed')
 gold=json.loads((out/'gold_working.json').read_text());pages=json.loads((out/'input_pages.json').read_text());lookup={p['target_page_id']:p for p in pages}
 if gold.get('status')!='approved' or not (gold.get('reviewer') or '').strip():raise ValueError('Explicit human label approval and reviewer required')
 gp=gold['pages']
 if len(gp)!=len(lookup) or {p['page_id'] for p in gp}!=set(lookup):raise ValueError('Gold page coverage differs')
 ids=set()
 for p in gp:
  if p.get('reviewed') is not True or p.get('text_verified') is not True:raise ValueError('Every page must be reviewed and text verified')
  for r in p['requirements']:
   if not r.get('gold_id') or r['gold_id'] in ids:raise ValueError('Missing/duplicate gold ID')
   ids.add(r['gold_id'])
   if not r.get('requirement','').strip() or not r.get('evidence'):raise ValueError('Requirement and evidence required')
   for e in r['evidence']:
    source=lookup.get(e['page_id'])
    if source is None or not e.get('quote') or e['quote'] not in source['context_pages'][0]['text']:raise ValueError('Evidence does not match source')
 frozen=out/'frozen'
 if frozen.exists():raise ValueError('Frozen snapshot already exists')
 frozen.mkdir()
 for n in ['protocol.json','input_pages.json']:(frozen/n).write_bytes((out/n).read_bytes())
 (frozen/'gold.json').write_bytes((out/'gold_working.json').read_bytes())
 write(frozen/'hashes.json',{p.name:sha(p.read_bytes()) for p in frozen.iterdir()})
 print('Frozen approved labels:',len(ids),'requirements;',len(gp),'pages. Ready for inference package.')

if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('action',choices=['verify','prepare','freeze']);ap.add_argument('--project',type=Path,default=Path('/home/jovyan/project/georgia-bid-readiness'));ap.add_argument('--packet',type=Path);ap.add_argument('--solicitation');ap.add_argument('--out',type=Path);ap.add_argument('--confirm-unseen',action='store_true');a=ap.parse_args()
 if a.action=='verify':print(json.dumps(verify(a.project),indent=2))
 elif a.action=='prepare':
  if not a.packet or not a.out or not a.solicitation:ap.error('prepare requires --packet --solicitation --out')
  prepare(a.project,a.packet,a.solicitation,a.out,a.confirm_unseen)
 else:
  if not a.out:ap.error('freeze requires --out')
  freeze(a.project,a.out)
