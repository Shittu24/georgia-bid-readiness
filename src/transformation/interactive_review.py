"""Human review UI service; writes append-only review events, never raw predictions."""
import csv
import hashlib
import io
import json
import os
import uuid
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

STAGES = ['unknown', 'before_submission', 'at_submission', 'after_award']
CATEGORIES = ['unknown', 'submission', 'deadline', 'meeting', 'required_document', 'communication', 'other']

def settings():
    return dict(host=os.environ.get('PGHOST', '/home/jovyan/.gbr-pg-socket'),
                port=os.environ.get('PGPORT', '5432'), user=os.environ.get('PGUSER', 'jovyan'),
                dbname=os.environ.get('PGDATABASE', 'georgia_bid_readiness'), connect_timeout=10)

def rows(conn, sql, args=()):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, args)
        return cur.fetchall()

def queue(conn, sid):
    return rows(conn, '''SELECT q.*,p.document_id,p.page_number,m.approach,
        COALESCE(s.resolved_by_split,false) resolved_by_split
        FROM reporting.requirement_review_queue q
        JOIN core.model_responses r USING(response_id)
        JOIN core.model_runs m USING(model_run_id)
        JOIN core.response_pages p ON p.response_id=q.response_id AND p.page_role='target'
        JOIN core.documents d USING(document_id)
        LEFT JOIN reporting.split_parent_resolution s USING(candidate_id)
        WHERE d.solicitation_id=%s ORDER BY p.document_id,p.page_number,q.candidate_id''', (sid,))

def snapshot(conn, cid):
    candidates=rows(conn, 'SELECT * FROM core.requirement_candidates WHERE candidate_id=%s', (cid,))
    if not candidates: raise ValueError('Candidate no longer exists')
    candidate=candidates[0]
    pages=rows(conn, '''SELECT p.*,e.clean_text,e.document_sha256,v.local_path
        FROM core.response_pages p JOIN core.page_extractions e
        USING(extraction_run_id,document_id,page_number)
        JOIN core.document_versions v ON v.document_id=e.document_id AND v.sha256=e.document_sha256
        WHERE p.response_id=%s ORDER BY p.input_position''', (candidate['response_id'],))
    latest=rows(conn, '''SELECT * FROM core.requirement_reviews WHERE candidate_id=%s
        ORDER BY reviewed_at DESC,recorded_order DESC LIMIT 1''', (cid,))
    latest=latest[0] if latest else None
    claims=rows(conn, 'SELECT * FROM core.requirement_evidence WHERE candidate_id=%s ORDER BY evidence_index', (cid,))
    split=rows(conn, 'SELECT split_id FROM core.split_requirement_origins WHERE candidate_id=%s ORDER BY split_id', (cid,))
    state=dict(candidate=candidate,pages=pages,latest=latest,claims=claims,split_origins=split)
    state['token']=hashlib.sha256(json.dumps(state,sort_keys=True,default=str).encode()).hexdigest()
    return state

def validate_payload(payload, pages):
    if not isinstance(payload,dict) or set(payload)!={'requirement','condition','deadline_text','evidence'}:
        raise ValueError('Invalid reviewed fields')
    if not isinstance(payload['requirement'],str) or not payload['requirement'].strip():
        raise ValueError('Enter a reviewed requirement')
    for k in ['condition','deadline_text']:
        if payload[k] is not None and not isinstance(payload[k],str):raise ValueError('Invalid optional text')
    if not isinstance(payload['evidence'],list) or not payload['evidence']:raise ValueError('Add source evidence')
    target=False
    for e in payload['evidence']:
        if set(e)!={'page_number','quote'} or type(e['page_number']) is not int or not isinstance(e['quote'],str) or not e['quote'].strip():
            raise ValueError('Each evidence row needs a page number and nonempty exact quote')
        matches=[p for p in pages if p['page_number']==e['page_number'] and e['quote'] in p['clean_text']]
        if len(matches)!=1:raise ValueError('Evidence must match exactly one supplied source page; preserve line breaks')
        target=target or matches[0]['page_role']=='target'
    if not target:raise ValueError('Evidence must include the target page')

def save_review(conn, cid, expected_token, decision, reviewer, rationale, payload,
                stage='unknown', category='unknown', approved=False):
    if approved is not True:raise ValueError('Confirm your review before saving')
    if decision not in ['accepted','rejected','needs_followup']:raise ValueError('Invalid decision')
    if not reviewer.strip() or not rationale.strip():raise ValueError('Reviewer and reason are required')
    if stage not in STAGES or category not in CATEGORIES:raise ValueError('Invalid classification')
    with conn.transaction():
        # Compatible with the batch importer's lock; short lock only at save time.
        conn.execute('LOCK TABLE core.requirement_reviews IN SHARE ROW EXCLUSIVE MODE')
        conn.execute('LOCK TABLE core.split_requirement_origins IN SHARE MODE')
        conn.execute('''SELECT e.document_id FROM core.page_extractions e JOIN core.response_pages p
            USING(extraction_run_id,document_id,page_number) JOIN core.requirement_candidates c USING(response_id)
            WHERE c.candidate_id=%s FOR SHARE OF e,p,c''', (cid,))
        current=snapshot(conn,cid)
        if current['token']!=expected_token:raise ValueError('Source or review changed. Reload the candidate before saving.')
        if current['split_origins']:raise ValueError('This candidate has split requirements. Use the split-review workflow to avoid double counting.')
        if decision=='accepted':validate_payload(payload,current['pages'])
        elif payload is not None:raise ValueError('Only acceptance can contain a reviewed payload')
        event='interactive-'+uuid.uuid4().hex
        notes=json.dumps(dict(ui_version=1,source_token=expected_token,rationale=rationale.strip(),
                              stage=stage if decision=='accepted' else 'unknown',
                              category=category if decision=='accepted' else 'unknown',
                              classification_origin='human_review',approval='Explicit save confirmation'),sort_keys=True)
        conn.execute('''INSERT INTO core.requirement_reviews
            (review_event_id,candidate_id,decision,reviewer,review_method,reviewed_at,approved_payload,notes)
            VALUES(%s,%s,%s,%s,'human',GREATEST(clock_timestamp(),COALESCE(
              (SELECT max(reviewed_at) FROM core.requirement_reviews WHERE candidate_id=%s),clock_timestamp())),%s,%s)''',
            (event,cid,decision,reviewer.strip(),cid,Jsonb(payload) if payload else None,notes))
    return event

def classification(notes):
    try: value=json.loads(notes)
    except (TypeError,ValueError):return dict(stage='unknown',category='unknown')
    if not isinstance(value,dict):return dict(stage='unknown',category='unknown')
    return dict(stage=value.get('stage','unknown'),category=value.get('category','unknown'))

def checklist(conn,sid):
    assertions=rows(conn, 'SELECT * FROM reporting.current_requirement_assertions WHERE solicitation_id=%s ORDER BY canonical_id,assertion_key', (sid,))
    out=[]
    for a in assertions:
        out.append(dict(item_id=a['assertion_key'],canonical_id=a['canonical_id'],document_id=a['document_id'],
            page_number=a['page_number'],source_type=a['source_type'],stage='unknown',category='unknown',**a['payload']))
    # Newly accepted/revised candidates have not yet been grouped. Include them as
    # separate reviewed rows, never silently reattach stale canonical assertions.
    for q in queue(conn,sid):
        if q['review_status']!='accepted':continue
        linked=rows(conn, '''SELECT 1 FROM reporting.canonical_assertion_status WHERE candidate_id=%s AND review_is_current
            UNION ALL SELECT 1 FROM core.split_requirement_origins o JOIN reporting.canonical_split_assertion_status s USING(split_id)
            WHERE o.candidate_id=%s AND s.review_is_current''', (q['candidate_id'],q['candidate_id']))
        if linked:continue
        latest=rows(conn, '''SELECT review_event_id,notes FROM core.requirement_reviews WHERE candidate_id=%s
            ORDER BY reviewed_at DESC,recorded_order DESC LIMIT 1''', (q['candidate_id'],))[0]
        out.append(dict(item_id=latest['review_event_id'],canonical_id=None,document_id=q['document_id'],page_number=q['page_number'],
            source_type='accepted_ungrouped',**classification(latest['notes']),**q['approved_payload']))
    return out

def csv_bytes(items):
    buf=io.StringIO(newline='')
    fields=['item_id','canonical_id','document_id','page_number','source_type','stage','category','requirement','condition','deadline_text','evidence']
    w=csv.DictWriter(buf,fieldnames=fields);w.writeheader()
    for item in items:
        row={k:item.get(k) for k in fields};row['evidence']=json.dumps(row['evidence'],ensure_ascii=False)
        # Prevent spreadsheet formula interpretation of source-provided text.
        for k,v in row.items():
            if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')):row[k]="'"+v
        w.writerow(row)
    return buf.getvalue().encode('utf-8-sig')
