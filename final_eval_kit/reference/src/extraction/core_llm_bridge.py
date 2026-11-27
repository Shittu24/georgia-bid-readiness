"""CPU preparation/import for a fixed Qwen operational extraction workflow."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,importlib.util,json,math
import jsonschema

MODEL='Qwen/Qwen2.5-3B-Instruct'
REVISION='aa8e72537993ba99e69dfaafa59ed015b17504d1'
SCHEMA={'type':'array','items':{'type':'object','additionalProperties':False,
    'required':['requirement','condition','deadline_text','evidence_ids'],
    'properties':{'requirement':{'type':'string','minLength':1,'pattern':r'\S'},'condition':{'type':['string','null']},
        'deadline_text':{'type':['string','null']},'evidence_ids':{'type':'array','minItems':1,'uniqueItems':True,'items':{'type':'string'}}}}}
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encode(obj):return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def stamp():return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
def local(root,path):
    p=(Path(root)/path).resolve()
    if not p.is_relative_to(Path(root).resolve()):raise ValueError('Artifact path outside project')
    return p
def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(encode(value))
def section_module(root):
    path=Path(root)/'scripts/prepare_development_sections_v2.py'
    spec=importlib.util.spec_from_file_location('fixed_sections_v2',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module,path
def make_jobs(root,pages):
    module,_=section_module(root);jobs=[]
    for p in pages:
        pid=sha(encode([p['extraction_run_id'],p['document_id'],p['document_sha256'],p['page_number']]))
        item=dict(target_page_id=pid,document_id=p['document_id'],page_number=p['page_number'],
            context_pages=[dict(page_id=pid,page_number=p['page_number'],is_target=True,text=p['clean_text'])])
        for job in module.make_passages(item):
            job['split']='operational';job['source']=p
            jobs.append(job)
    return jobs

def prepare(conn,root,sid,extraction_run_id):
    from src.transformation.interactive_review import rows
    with conn.transaction():
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        pages=rows(conn,'''SELECT p.extraction_run_id,p.document_id,p.document_sha256,p.page_number,p.clean_text,p.needs_review,p.quality_flags
            FROM core.page_extractions p JOIN core.documents d USING(document_id)
            JOIN core.pipeline_runs r ON r.run_id=p.extraction_run_id
            WHERE d.solicitation_id=%s AND p.extraction_run_id=%s AND p.status='ok' AND r.status='ok'
            ORDER BY p.document_id,p.page_number''',(sid,extraction_run_id))
    if not pages:raise ValueError('No successfully extracted pages in this solicitation/run')
    jobs=make_jobs(root,pages);module,path=section_module(root)
    config=dict(format_version=1,solicitation_id=sid,extraction_run_id=extraction_run_id,method='qwen_sections_v2',
        model_id=MODEL,revision=REVISION,max_new_tokens=2048,do_sample=False,repetition_penalty=1.0,
        quantization='NF4-double-quant',compute_dtype='float32',attention='eager',split='operational',
        section_script_sha256=sha(path.read_bytes()),system_prompt_sha256=sha(module.SYSTEM.encode()),
        schema=SCHEMA,scope='Target-only sections; cross-page completion and semantic evidence checks require human review. Category/stage are manually reviewed, not model outputs.')
    identity=sha(encode(dict(config=config,jobs=jobs)))
    folder=Path(root)/'experiments/core_finish/llm_batches'/identity
    files={'jobs.json':encode(jobs),'batch_config.json':encode(config)}
    manifest={n:sha(raw) for n,raw in files.items()}
    files['batch_manifest.json']=encode(manifest)
    for n,raw in files.items():
        p=folder/n
        if p.exists() and p.read_bytes()!=raw:raise ValueError('Existing prepared batch differs')
    folder.mkdir(parents=True,exist_ok=True)
    for n,raw in files.items():
        if not (folder/n).exists():(folder/n).write_bytes(raw)
    return dict(batch_path=folder.relative_to(Path(root)).as_posix(),pages=len(pages),sections=len(jobs),
        flagged_pages=sum(p['needs_review'] for p in pages),gpu_used=False,gold_labels_read=False)

def load_batch(root,batch):
    folder=local(root,batch);manifest=read(folder/'batch_manifest.json')
    if set(manifest)!={'jobs.json','batch_config.json'}:raise ValueError('Unexpected batch manifest')
    for n,h in manifest.items():
        if sha((folder/n).read_bytes())!=h:raise ValueError('Prepared batch checksum mismatch')
    config=read(folder/'batch_config.json');jobs=read(folder/'jobs.json')
    if config['model_id']!=MODEL or config['revision']!=REVISION or config['schema']!=SCHEMA:raise ValueError('Model or schema configuration differs')
    module,path=section_module(root)
    if sha(path.read_bytes())!=config['section_script_sha256'] or sha(module.SYSTEM.encode())!=config['system_prompt_sha256']:raise ValueError('Preparation code changed; create a new batch')
    pages=[];seen=set()
    for job in jobs:
        p=job['source'];key=(p['extraction_run_id'],p['document_id'],p['page_number'])
        if key not in seen:pages.append(p);seen.add(key)
    if jobs!=make_jobs(root,pages):raise ValueError('Job messages/evidence do not reproduce from source')
    return folder,config,jobs,manifest

def validate(raw,job,budget_reached=False):
    parsed=None;errors=[];json_valid=False
    def invalid_constant(value):raise ValueError('Nonstandard JSON constant: '+value)
    try:parsed=json.loads(raw,parse_constant=invalid_constant);json_valid=True
    except (ValueError,TypeError) as exc:errors.append('Invalid JSON: '+str(exc))
    if json_valid:
        try:jsonschema.validate(parsed,SCHEMA)
        except jsonschema.ValidationError as exc:errors.append('Schema: '+exc.message)
    if json_valid and not errors:
        unknown=sorted({e for p in parsed for e in p['evidence_ids'] if e not in job['evidence_map']})
        if unknown:errors.append('Unknown evidence IDs: '+str(unknown))
    if budget_reached:errors.append('Output token limit reached; retain response for review')
    return dict(parsed=parsed,json_valid=json_valid,schema_valid=json_valid and not errors,errors=errors)

def import_run(conn,root,run_path,commit=False):
    from psycopg.types.json import Jsonb
    import psycopg
    from src.transformation.warehouse_loader import insert_or_verify
    root=Path(root).resolve();folder=local(root,run_path)
    config=read(folder/'run_config.json');complete=read(folder/'completion.json')
    batch,bc,jobs,manifest=load_batch(root,config['batch_path'])
    if config['batch_manifest']!=manifest:raise ValueError('Run references a different input batch')
    if config['model_id']!=MODEL or config['revision']!=REVISION:raise ValueError('Run model identity mismatch')
    expected_generation=dict(max_new_tokens=bc['max_new_tokens'],do_sample=False,num_beams=1,repetition_penalty=1.0,use_cache=True)
    if config.get('generation')!=expected_generation or config.get('compute_dtype')!='float32' or config.get('attention')!='eager' or config.get('quantization')!=bc['quantization']:
        raise ValueError('Run settings differ from the fixed extraction configuration')
    if complete['status']!='complete':raise ValueError('GPU run is incomplete')
    expected={f"{i:04d}.json" for i in range(1,len(jobs)+1)}
    if set(complete['response_hashes'])!=expected:raise ValueError('Missing or extra response jobs')
    if complete['run_config_sha256']!=sha((folder/'run_config.json').read_bytes()):raise ValueError('Run configuration changed')
    records=[]
    for i,j in enumerate(jobs,1):
        file=folder/f'{i:04d}.json';raw=file.read_bytes()
        if sha(raw)!=complete['response_hashes'][file.name]:raise ValueError('Response artifact changed')
        r=json.loads(raw)
        if r['passage_id']!=j['passage_id'] or r['job_sha256']!=sha(encode(j)):raise ValueError('Response job identity mismatch')
        if r['status'] not in ['completed','failed']:raise ValueError('Invalid execution status')
        if r['status']=='completed' and not isinstance(r['raw_response'],str):raise ValueError('Completed response needs raw text')
        for name in ['input_tokens','output_tokens']:
            if type(r[name]) is not int or r[name]<0:raise ValueError('Invalid token count')
        if not isinstance(r['generation_seconds'],(int,float)) or not math.isfinite(r['generation_seconds']) or r['generation_seconds']<0:raise ValueError('Invalid timing')
        v=validate(r['raw_response'],j,r['output_tokens']>=bc['max_new_tokens'])
        if r['status']=='failed':v['schema_valid']=False;v['errors'].append(r.get('error') or 'Execution failed')
        records.append((file,raw,r,j,v))
    receipt=complete.get('receipt')
    if receipt:
        rp=local(root,receipt['path'])
        if sha(rp.read_bytes())!=receipt['sha256']:raise ValueError('Receipt changed')
    counts=dict(responses=len(records),valid_responses=0,invalid_responses=0,candidate_spans=0)
    modelrun='qwen-core-'+sha(str(folder.relative_to(root)).encode())
    with conn.transaction():
        # All source checks and inserts are in the same transaction. Preview rolls back.
        with conn.cursor() as cur:
            def put(table,values):insert_or_verify(cur,table,values)
            for _,_,_,job,_ in records:
                p=job['source']
                cur.execute('''SELECT e.document_sha256,e.clean_text,d.solicitation_id FROM core.page_extractions e
                    JOIN core.documents d USING(document_id) WHERE e.extraction_run_id=%s AND e.document_id=%s AND e.page_number=%s FOR SHARE OF e,d''',
                    (p['extraction_run_id'],p['document_id'],p['page_number']))
                if cur.fetchone()!=(p['document_sha256'],p['clean_text'],bc['solicitation_id']):raise ValueError('Warehouse source differs from GPU input')
            put('model_runs',dict(model_run_id=modelrun,model_id=MODEL,model_revision=REVISION,prompt_version='sections_v2',approach='qwen_sections_v2',
                config_sha256=sha((folder/'run_config.json').read_bytes()),configuration=Jsonb(config),dataset_snapshot_id=None,artifact_path=(folder/'run_config.json').relative_to(root).as_posix()))
            for i,(file,raw,r,j,v) in enumerate(records,1):
                rid=modelrun+'-'+str(i);p=j['source'];valid=v['schema_valid']
                counts['valid_responses' if valid else 'invalid_responses']+=1
                put('model_responses',dict(response_id=rid,model_run_id=modelrun,split='operational',status=r['status'],raw_response=r['raw_response'],parsed_response=Jsonb(v['parsed']) if v['json_valid'] else None,
                    json_valid=v['json_valid'],schema_valid=valid,error_message='; '.join(v['errors']) or None,generation_seconds=r['generation_seconds'],input_tokens=r['input_tokens'],output_tokens=r['output_tokens'],
                    output_budget_reached=r['output_tokens']>=bc['max_new_tokens'],receipt_id=receipt['id'] if receipt else None,receipt_path=receipt['path'] if receipt else None,
                    artifact_path=file.relative_to(root).as_posix(),artifact_sha256=sha(raw)))
                put('response_pages',dict(response_id=rid,input_position=1,page_role='target',extraction_run_id=p['extraction_run_id'],document_id=p['document_id'],page_number=p['page_number'],text_sha256=sha(p['clean_text'].strip().encode())))
                if not valid:continue
                for n,pred in enumerate(v['parsed'],1):
                    cid=rid+'-'+str(n);counts['candidate_spans']+=1
                    put('requirement_candidates',dict(candidate_id=cid,response_id=rid,response_schema_valid=True,output_index=n,requirement_text=pred['requirement'],condition_text=pred['condition'],deadline_text=pred['deadline_text'],original_prediction=Jsonb(pred)))
                    for ei,eid in enumerate(pred['evidence_ids'],1):
                        evidence=j['evidence_map'][eid]
                        put('requirement_evidence',dict(candidate_id=cid,response_id=rid,evidence_index=ei,claimed_page_number=p['page_number'],quote_text=evidence['quote'],mapped_input_position=1,exact_quote_match=True,validation_notes='Resolved supplied line ID; semantic support requires human review.'))
        if not commit:raise psycopg.Rollback()
    return dict(mode='committed' if commit else 'preview_rolled_back',model_run_id=modelrun,counts=counts,notice='Candidates remain unreviewed; invalid outputs preserved. Counts describe artifacts processed, not new inserts or accuracy.')
