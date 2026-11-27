from pathlib import Path
import argparse,json,hashlib,importlib.util,sys,time,subprocess

def sha(b):return hashlib.sha256(b).hexdigest()
def load(p,name):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def check(root):
 f=root/'experiments/final_evaluation_v1/frozen';h=json.loads((f/'hashes.json').read_text(encoding='utf-8'))
 for n in ['input_pages.json','protocol.json']:
  if sha((f/n).read_bytes())!=h[n]:raise ValueError('Frozen input changed: '+n)
 protocol=json.loads((f/'protocol.json').read_text(encoding='utf-8'))
 for n,v in protocol['code_hashes'].items():
  if sha((root/n).read_bytes())!=v['sha256']:raise ValueError('Frozen code changed: '+n)
 pages=json.loads((f/'input_pages.json').read_text(encoding='utf-8'))
 if len(pages)!=7 or len({p['target_page_id'] for p in pages})!=7:raise ValueError('Expected seven unique frozen pages')
 return f,protocol,pages

def prepare(root):
 f,protocol,items=check(root);sys.path.insert(0,str(root))
 from src.extraction import core_llm_bridge as b
 rules=load(root/'scripts/run_rules_baseline_v1.py','frozen_rules')
 out=root/'experiments/final_evaluation_v1/inference'
 if out.exists():raise ValueError('Inference preparation already exists; preserve it. Proceed to GPU rather than rerunning CPU.')
 source_run='final-eval-'+sha((f/'input_pages.json').read_bytes())[:20]
 pages=[]
 for i in items:
  target=[p for p in i['context_pages'] if p['is_target']]
  if len(target)!=1:raise ValueError('Invalid target')
  pages.append(dict(extraction_run_id=source_run,document_id=i['document_id'],document_sha256=i['document_sha256'],page_number=i['page_number'],clean_text=target[0]['text'],needs_review=i['needs_text_review'],quality_flags=['low_text'] if i['needs_text_review'] else []))
 jobs=b.make_jobs(root,pages);module,path=b.section_module(root)
 config=dict(format_version=1,solicitation_id=protocol['solicitation_id'],extraction_run_id=source_run,method='qwen_sections_v2',model_id=b.MODEL,revision=b.REVISION,max_new_tokens=2048,do_sample=False,repetition_penalty=1.0,quantization='NF4-double-quant',compute_dtype='float32',attention='eager',split='operational',section_script_sha256=sha(path.read_bytes()),system_prompt_sha256=sha(module.SYSTEM.encode()),schema=b.SCHEMA,scope='Frozen final evaluation, original RFP only. Operational field retained for compatibility; no database import.')
 files={'jobs.json':b.encode(jobs),'batch_config.json':b.encode(config)}
 files['batch_manifest.json']=b.encode({n:sha(v) for n,v in files.items()})
 out.mkdir();batch=out/'llm_batch';batch.mkdir()
 for n,v in files.items():(batch/n).write_bytes(v)
 b.load_batch(root,batch.relative_to(root))
 start=time.perf_counter();results=[dict(target_page_id=i['target_page_id'],document_id=i['document_id'],page_number=i['page_number'],candidates=rules.extract(i)) for i in items];seconds=time.perf_counter()-start
 b.save(out/'rules_predictions.json',results)
 mapping=[]
 for i in items:
  for j in jobs:
   if (i['document_id'],i['page_number'])==(j['document_id'],j['page_number']):mapping.append(dict(passage_id=j['passage_id'],runner_page_id=j['target_page_id'],frozen_page_id=i['target_page_id']))
 b.save(out/'page_mapping.json',mapping)
 summary=dict(pages=len(items),qwen_jobs=len(jobs),rules_candidates=sum(len(r['candidates']) for r in results),rules_seconds=seconds,answer_key_read=False,accuracy='Not scored',batch_path=batch.relative_to(root).as_posix(),scope='Original RFP only; frozen submission/eligibility scope. Gold ambiguity exclusions must be applied consistently during scoring.')
 b.save(out/'preparation_summary.json',summary)
 b.save(out/'prepared_hashes.json',{p.name:sha(p.read_bytes()) for p in out.iterdir() if p.is_file()})
 print(json.dumps(summary,indent=2));print('CPU complete. No database access or GPU inference.')

def gpu(root,netid):
 check(root)
 out=root/'experiments/final_evaluation_v1/inference'
 hashes=json.loads((out/'prepared_hashes.json').read_text(encoding='utf-8'))
 for n,h in hashes.items():
  if sha((out/n).read_bytes())!=h:raise ValueError('Prepared artifact changed: '+n)
 s=json.loads((out/'preparation_summary.json').read_text(encoding='utf-8'))
 runs=out/'llm_batch/runs'
 if runs.exists() and any(runs.iterdir()):raise ValueError('Existing GPU run found. Preserve and inspect it; do not silently rerun.')
 subprocess.run([sys.executable,str(root/'scripts/run_core_llm_gpu.py'),s['batch_path'],'--netid',netid],cwd=root,check=True)
 print('Final evaluation outputs ready. Do not import into the app before scoring.')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('action',choices=['prepare','gpu']);p.add_argument('--project',type=Path,default=Path('/home/jovyan/project/georgia-bid-readiness'));p.add_argument('--netid',default='ishittu1');a=p.parse_args()
 (prepare(a.project) if a.action=='prepare' else gpu(a.project,a.netid))

