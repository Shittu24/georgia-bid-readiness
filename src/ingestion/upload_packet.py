"""Content-addressed staging and CPU upload pipeline. Never creates approvals."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,importlib.util,io,json,re,uuid

def sha(data):return hashlib.sha256(data).hexdigest()
def now():return datetime.now(timezone.utc).isoformat()
def stamp():return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    temp.write_text(json.dumps(value,indent=2,ensure_ascii=False,default=str),encoding='utf-8');temp.replace(path)
def checked(root,name):
    p=(root/name).resolve()
    if not p.is_relative_to(root.resolve()):raise ValueError('Path outside project')
    return p

def stage(root,agency,number,title,source_url,uploads):
    root=Path(root).resolve()
    if not all(isinstance(v,str) and v.strip() for v in [agency,number,title]):raise ValueError('Agency, solicitation number and title are required')
    if source_url and not re.match(r'^https?://[^\s]+$',source_url):raise ValueError('Use an HTTP(S) source URL or leave it blank')
    if not 1<=len(uploads)<=12:raise ValueError('Upload one original and at most eleven addenda')
    if sum(len(u['data']) for u in uploads)>50*1024**2:raise ValueError('Packet exceeds 50 MiB')
    roles=[(u['document_type'],u.get('amendment_number')) for u in uploads]
    if roles.count(('original',None))!=1 or len(set(roles))!=len(roles):raise ValueError('Exactly one original and unique addendum numbers are required')
    for typ,n in roles:
        if typ=='original' and n is None:continue
        if typ!='addendum' or type(n) is not int or n<=0:raise ValueError('Invalid document role or addendum number')
    hashes=[sha(u['data']) for u in uploads]
    if len(set(hashes))!=len(hashes):raise ValueError('The same PDF was selected more than once')
    if any(not u['data'] or b'%PDF-' not in u['data'][:1024] for u in uploads):raise ValueError('Each upload must be a PDF')
    request=dict(agency=agency.strip(),solicitation_number=number.strip(),title=title.strip(),source_url=source_url.strip(),documents=[])
    for u,h in zip(uploads,hashes):
        dest=root/'data/raw/upload_staging'/f'{h}.pdf';dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.exists():
            if sha(dest.read_bytes())!=h:raise ValueError('Stored upload hash mismatch')
        else:
            try:
                with dest.open('xb') as f:f.write(u['data'])
            except FileExistsError:
                if sha(dest.read_bytes())!=h:raise ValueError('Concurrent upload mismatch')
        request['documents'].append(dict(document_type=u['document_type'],amendment_number=u.get('amendment_number'),sha256=h,path=dest.relative_to(root).as_posix(),filename=Path(u['filename']).name))
    request['documents'].sort(key=lambda d:d['amendment_number'] or 0)
    path=root/'data/processed/upload_requests'/f'{uuid.uuid4().hex}.json';dump(path,request)
    return path

def run(root,request_path,settings):
    import psycopg
    from psycopg.types.json import Jsonb
    from pypdf import PdfReader
    from src.extraction.pdf_text import extract_packet
    from src.transformation.warehouse_loader import load_packet,insert_or_verify
    root=Path(root).resolve();request_path=checked(root,str(request_path))
    req=json.loads(request_path.read_text(encoding='utf-8'))
    pdfs=[]
    for d in req['documents']:
        raw=checked(root,d['path']).read_bytes()
        if sha(raw)!=d['sha256']:raise ValueError('Uploaded PDF changed')
        reader=PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:raise ValueError('Encrypted PDF requires an unencrypted copy')
        count=len(reader.pages)
        if count<1:raise ValueError('Empty PDF')
        pdfs.append((d,raw,count))
    if sum(n for _,_,n in pdfs)>250:raise ValueError('This prototype accepts up to 250 pages per packet')
    spec=importlib.util.spec_from_file_location('upload_rules_v1',root/'scripts/run_rules_baseline_v1.py')
    rules=importlib.util.module_from_spec(spec);spec.loader.exec_module(rules)
    recipe=dict(version=1,rules_sha256=sha((root/'scripts/run_rules_baseline_v1.py').read_bytes()),
        worker_sha256=sha(Path(__file__).read_bytes()),extractor_sha256=sha((root/'src/extraction/pdf_text.py').read_bytes()))
    import pypdf
    recipe['pypdf_version']=pypdf.__version__
    identity=dict(agency=req['agency'],number=req['solicitation_number'],title=req['title'],source=req['source_url'],recipe=recipe,
        documents=[{k:d[k] for k in ['document_type','amendment_number','sha256']} for d,_,_ in pdfs])
    key=sha(json.dumps(identity,sort_keys=True).encode())
    folder=root/'experiments/core_finish/uploads'/key;folder.mkdir(parents=True,exist_ok=True)
    result_path=folder/'result.json'
    with psycopg.connect(**settings,autocommit=True) as lock:
        # Serialize all UI upload imports; separate warehouse commits remain retryable.
        if not lock.execute('SELECT pg_try_advisory_lock(7050,91)').fetchone()[0]:raise ValueError('Another upload is processing. Retry after it finishes.')
        dump(folder/'status.json',dict(status='processing',started_at=now(),request_path=request_path.relative_to(root).as_posix()))
        try:
            existing=lock.execute('SELECT solicitation_id,title,source_page_url FROM core.solicitations WHERE agency_name=%s AND solicitation_number=%s',(req['agency'],req['solicitation_number'])).fetchone()
            sid=existing[0] if existing else 'upload-'+sha((req['agency']+'\0'+req['solicitation_number']).encode())[:24]
            if existing and existing[1]!=req['title']:raise ValueError('This agency and solicitation number already exist with a different title. Use the existing title.')
            manifest_path=folder/'upload_manifest.json'
            if not manifest_path.exists():
                runid=stamp();when=now();records=[]
                for d,raw,count in pdfs:
                    did=sid+('-original' if d['document_type']=='original' else f"-addendum-{d['amendment_number']:02d}")
                    dest=root/'data/raw'/sid/f"{did}__{d['sha256']}.pdf";dest.parent.mkdir(parents=True,exist_ok=True)
                    if dest.exists():
                        if sha(dest.read_bytes())!=d['sha256']:raise ValueError('Source PDF storage mismatch')
                    else:dest.write_bytes(raw)
                    records.append(dict(solicitation_id=sid,document_id=did,document_type=d['document_type'],amendment_number=d['amendment_number'],
                        sha256=d['sha256'],local_path=dest.relative_to(root).as_posix(),size_bytes=len(raw),page_count=count,status='ok',
                        source_url='upload://sha256/'+d['sha256'],source_filename=d['filename'],attempted_at_utc=when,retrieved_at_utc=when,
                        storage_action='uploaded_content_addressed',http_status=None))
                manifest=dict(solicitation_id=sid,agency=req['agency'],solicitation_number=req['solicitation_number'],title=req['title'],
                    source_page=existing[2] if existing else (req['source_url'] or 'upload://user-supplied'),ingestion_run_id=runid,started_at_utc=when,completed_at_utc=now(),
                    expected_document_count=len(records),source_listing_sha256=sha(json.dumps(identity,sort_keys=True).encode()),records=records,
                    total_pages=sum(d['page_count'] for d in records),packet_download_complete=True,acquisition_method='user_upload')
                dump(manifest_path,manifest)
            checkpoint=folder/'extraction_location.json'
            if checkpoint.exists():output=checked(root,json.loads(checkpoint.read_text())['path'])
            else:
                output,summary=extract_packet(root,manifest_path)
                if not summary['all_pages_extracted']:raise ValueError('Extraction failed. Inspect the saved extraction report; no candidates were imported.')
                dump(checkpoint,dict(path=output.relative_to(root).as_posix()))
            loaded=load_packet(root,output,settings)
            pages=[json.loads(x) for x in (output/'pages.jsonl').read_text(encoding='utf-8').splitlines() if x.strip()]
            summary=json.loads((output/'extraction_summary.json').read_text(encoding='utf-8'))
            modelrun='rules-upload-'+key;config_hash=sha(json.dumps(recipe,sort_keys=True).encode())
            artifact=folder/'rules_predictions.json'
            if not artifact.exists():
                responses=[]
                for p in pages:
                    pid=sha(json.dumps([p['document_id'],p['document_sha256'],p['page_number']]).encode())
                    item=dict(target_page_id=pid,document_id=p['document_id'],page_number=p['page_number'],context_pages=[dict(page_id=pid,page_number=p['page_number'],is_target=True,text=p['clean_text'])])
                    found=rules.extract(item)
                    predictions=[dict(requirement=c['requirement'],condition=c['condition'],deadline_text=c['deadline_text'],evidence=[dict(page_number=e['page_number'],quote=e['quote']) for e in c['evidence']]) for c in found]
                    responses.append(dict(page=p,predictions=predictions))
                dump(artifact,responses)
            responses=json.loads(artifact.read_text(encoding='utf-8'));artifact_hash=sha(artifact.read_bytes());count=0
            with lock.transaction():
                with lock.cursor() as cur:
                    def put(table,data):insert_or_verify(cur,table,data)
                    put('model_runs',dict(model_run_id=modelrun,model_id='deterministic/rules-v1',model_revision=recipe['rules_sha256'],prompt_version='not-applicable',approach='rules_v1',
                        config_sha256=config_hash,configuration=Jsonb(dict(**recipe,method_kind='deterministic_rules',gpu_used=False)),dataset_snapshot_id=None,artifact_path=artifact.relative_to(root).as_posix()))
                    for i,response in enumerate(responses,1):
                        p=response['page'];pred=response['predictions'];rid=modelrun+'-'+str(i)
                        put('model_responses',dict(response_id=rid,model_run_id=modelrun,split='operational',status='completed',raw_response=json.dumps(pred,ensure_ascii=False),parsed_response=Jsonb(pred),json_valid=True,schema_valid=True,error_message=None,generation_seconds=None,input_tokens=None,output_tokens=None,output_budget_reached=False,receipt_id=None,receipt_path=None,artifact_path=artifact.relative_to(root).as_posix(),artifact_sha256=artifact_hash))
                        put('response_pages',dict(response_id=rid,input_position=1,page_role='target',extraction_run_id=p['extraction_run_id'],document_id=p['document_id'],page_number=p['page_number'],text_sha256=sha(p['clean_text'].strip().encode())))
                        for n,c in enumerate(pred,1):
                            cid=rid+'-'+str(n);count+=1
                            put('requirement_candidates',dict(candidate_id=cid,response_id=rid,response_schema_valid=True,output_index=n,requirement_text=c['requirement'],condition_text=c['condition'],deadline_text=c['deadline_text'],original_prediction=Jsonb(c)))
                            for e,claim in enumerate(c['evidence'],1):
                                put('requirement_evidence',dict(candidate_id=cid,response_id=rid,evidence_index=e,claimed_page_number=claim['page_number'],quote_text=claim['quote'],mapped_input_position=1,exact_quote_match=True,validation_notes='Exact extracted line; semantic correctness requires review.'))
            result=dict(status='complete',solicitation_id=sid,documents=loaded['input_documents'],pages=len(pages),candidate_spans=count,
                pages_needing_review=summary['pages_needing_review'],method='rules_v1',model_run_id=modelrun,extraction_run_id=loaded['extraction_run_id'],gpu_used=False,
                warning='Rule-selected spans are unapproved; low-text pages may need OCR. No completeness or eligibility decision.',artifact_path=artifact.relative_to(root).as_posix())
            dump(result_path,result);dump(folder/'status.json',dict(status='complete',completed_at=now()));return result
        except Exception as e:
            dump(folder/'status.json',dict(status='failed',error=str(e),completed_at=now(),note='Source/text may already be committed. Retry the same packet; candidate import is transactional.'));raise
