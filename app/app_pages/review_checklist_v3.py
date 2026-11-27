from pathlib import Path
import json
import psycopg
import streamlit as st
from src.transformation import interactive_review as service

PROJECT=Path(__file__).resolve().parents[2]
st.title('Review & checklist')
st.caption('Review extracted candidates against their source pages. Accepted items are a working checklist, not a certification of bid readiness.')

def connect():
    return psycopg.connect(**service.settings(),autocommit=True)

try:
    with connect() as conn:
        solicitations=service.rows(conn,'SELECT solicitation_id,title FROM core.solicitations ORDER BY title')
except psycopg.Error:
    st.error('PostgreSQL is unavailable. Start the project database, then refresh this page.')
    st.stop()
if not solicitations:
    st.info('Load a solicitation into the warehouse first.');st.stop()
sid=st.sidebar.selectbox('Solicitation',[s['solicitation_id'] for s in solicitations],format_func=lambda x:next(s['title'] for s in solicitations if s['solicitation_id']==x))
view=st.sidebar.radio('Workspace',['Checklist','Review candidates','Amendment history'])
st.sidebar.caption('CPU workspace • rules and LLM candidates')

try:
    with connect() as conn:
        with conn.transaction():
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            candidates=service.queue(conn,sid)
            items=service.checklist(conn,sid) if view=='Checklist' else []
except psycopg.Error as exc:
    st.error('The review schema could not be read. Verify migrations 002–005 are installed.')
    st.code(str(exc));st.stop()

with connect() as quality_conn:
    quality=service.rows(quality_conn,'SELECT COALESCE(sum(unresolved_flagged_pages),0) AS pending FROM reporting.extraction_quality WHERE solicitation_id=%s',(sid,))[0]
if quality['pending']:
    st.warning(f"{quality['pending']} unresolved page flags across stored extraction runs. Inspect these pages; the checklist may be incomplete.")

if view=='Checklist':
    outstanding=sum(q['review_status']=='unreviewed' or (q['review_status']=='needs_followup' and not q['resolved_by_split']) for q in candidates)
    a,b,c=st.columns(3)
    a.metric('Reviewed source items',len(items));b.metric('Pending candidate reviews',outstanding)
    c.metric('Rejected candidates',sum(q['review_status']=='rejected' for q in candidates))
    st.info('Multiple source items can describe the same obligation. Group IDs preserve that relationship; conflicting amendments are not automatically resolved. Missing requirements may still exist.')
    if not items:st.info('No accepted checklist items for this solicitation yet.')
    else:
        stage=st.selectbox('Stage filter',['all']+service.STAGES)
        visible=[r for r in items if stage=='all' or r['stage']==stage]
        st.dataframe([{k:v for k,v in r.items() if k!='evidence'} for r in visible],hide_index=True,width='stretch',alt='Reviewed requirement source items')
        st.caption('Unknown stage means it has not been classified. Stage filters affect the table; downloads contain the complete checklist.')
        st.download_button('Download checklist CSV',service.csv_bytes(items),file_name=f'{sid}_reviewed_checklist.csv',mime='text/csv')
        st.download_button('Download checklist with evidence',json.dumps(dict(solicitation_id=sid,notice='Reviewed source items; not complete bid readiness or model accuracy.',items=items),indent=2,ensure_ascii=False),file_name=f'{sid}_reviewed_checklist.json',mime='application/json')
        picked=st.selectbox('Inspect evidence',[r['item_id'] for r in items],format_func=lambda k:next(r['requirement'][:100] for r in items if r['item_id']==k))
        row=next(r for r in items if r['item_id']==picked)
        for e in row['evidence']:
            st.caption(f"{row['document_id']} • PDF page {e['page_number']}")
            st.code(e['quote'],language=None,wrap_lines=True)

elif view=='Amendment history':
    with connect() as conn:
        relations=service.rows(conn,'''SELECT r.* FROM reporting.amendment_relation_status r
            JOIN reporting.canonical_assertion_status a ON a.assertion_id=r.earlier_assertion_id
            WHERE a.solicitation_id=%s''',(sid,))
    if relations:st.dataframe(relations,hide_index=True,width='stretch',alt='Recorded amendment relationships and review status')
    else:st.info('No amendment relationships have been recorded for this solicitation. This does not mean that no conflicts exist.')
    st.caption('This view displays recorded relationships only. Creating or confirming amendment relationships is a later integration step.')

else:
    method=st.selectbox('Extraction method',['all']+sorted({q['approach'] for q in candidates}))
    candidates=[q for q in candidates if method=='all' or q['approach']==method]
    status=st.selectbox('Review status',['all','unreviewed','accepted','rejected','needs_followup'])
    available=[q for q in candidates if status=='all' or q['review_status']==status]
    if not available:st.info('No candidates match this filter.');st.stop()
    cid=st.selectbox('Candidate',[q['candidate_id'] for q in available],format_func=lambda k:next(f"{q['document_id']} p{q['page_number']} · {q['review_status']} · {q['requirement_text'][:65]}" for q in available if q['candidate_id']==k))
    cache_key='review_snapshot_'+cid
    if st.button('Reload candidate') or cache_key not in st.session_state:
        with connect() as conn:
            with conn.transaction():
                conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                st.session_state[cache_key]=service.snapshot(conn,cid)
    snap=st.session_state[cache_key]
    st.subheader('Original extraction candidate')
    st.json(snap['candidate']['original_prediction'])
    st.caption('An exact quote match only verifies that the words occur on the page. You must check whether they support the requirement.')
    for p in snap['pages']:
        with st.expander(f"Source PDF page {p['page_number']} ({p['page_role']})",expanded=p['page_role']=='target'):
            st.code(p['clean_text'],language=None,wrap_lines=True)
            pdf=(PROJECT/p['local_path']).resolve()
            if pdf.is_relative_to(PROJECT.resolve()) and pdf.is_file():
                st.download_button('Download source PDF',pdf.read_bytes(),file_name=f"{p['document_id']}.pdf",mime='application/pdf',key=f"pdf-{cid}-{p['input_position']}")
    with connect() as conn:
        history=service.rows(conn,'''SELECT decision,reviewer,reviewed_at,approved_payload,notes FROM core.requirement_reviews
            WHERE candidate_id=%s ORDER BY reviewed_at DESC,recorded_order DESC''',(cid,))
    with st.expander('Review history'):st.json(history,expanded=False)
    if snap['split_origins']:
        st.info('This candidate has separately reviewed split requirements. Its parent cannot be edited here; the checklist includes the current split assertions.');st.stop()
    prior=snap['latest'];payload=(prior or {}).get('approved_payload') or dict(requirement=snap['candidate']['requirement_text'],condition=snap['candidate']['condition_text'],deadline_text=snap['candidate']['deadline_text'],evidence=[dict(page_number=e['claimed_page_number'],quote=e['quote_text']) for e in snap['claims']])
    tags=service.classification((prior or {}).get('notes',''))
    formkey=cid+snap['token']
    with st.form('review-'+formkey):
        reviewer=st.text_input('Reviewer name or NetID',key='name-'+formkey)
        decision=st.selectbox('Decision',['needs_followup','accepted','rejected'],key='decision-'+formkey)
        requirement=st.text_area('Reviewed requirement',value=payload['requirement'],key='requirement-'+formkey)
        condition=st.text_input('Condition (leave blank if absent)',value=payload.get('condition') or '',key='condition-'+formkey)
        deadline=st.text_input('Deadline as written (leave blank if absent)',value=payload.get('deadline_text') or '',key='deadline-'+formkey)
        stage=st.selectbox('Obligation stage',service.STAGES,index=service.STAGES.index(tags['stage']) if tags['stage'] in service.STAGES else 0,key='stage-'+formkey)
        category=st.selectbox('Category',service.CATEGORIES,index=service.CATEGORIES.index(tags['category']) if tags['category'] in service.CATEGORIES else 0,key='category-'+formkey)
        evidence=st.data_editor(payload['evidence'] or [dict(page_number=next(p['page_number'] for p in snap['pages'] if p['page_role']=='target'),quote='')],num_rows='dynamic',hide_index=True,key='evidence-'+formkey,alt='Editable page references and exact source quotes')
        rationale=st.text_area('Reason for this decision',key='reason-'+formkey)
        approval=st.checkbox('I reviewed the source and confirm this decision.',key='approval-'+formkey)
        submitted=st.form_submit_button('Save review',type='primary')
    if submitted:
        reviewed=dict(requirement=requirement.strip(),condition=condition.strip() or None,deadline_text=deadline.strip() or None,evidence=evidence) if decision=='accepted' else None
        try:
            with connect() as conn:event=service.save_review(conn,cid,snap['token'],decision,reviewer,rationale,reviewed,stage,category,approval)
        except (ValueError,psycopg.Error) as exc:st.error(str(exc))
        else:
            del st.session_state[cache_key]
            st.success('Review saved. History is preserved. Open Checklist to see the current accepted items.')
            st.caption(f'Review event: {event}')
