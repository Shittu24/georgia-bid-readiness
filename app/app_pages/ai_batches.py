from pathlib import Path
import json,os
from urllib.parse import quote
import psycopg
import streamlit as st
from src.transformation.interactive_review import settings,rows
from src.extraction.core_llm_bridge import prepare,import_run,read
ROOT=Path(__file__).resolve().parents[2]
st.title('AI extraction')
st.caption('Prepare on CPU → run the GPU notebook → import on CPU → review the candidates.')
st.info('The fixed Qwen 3B approach still makes extraction errors. Imported candidates require human review. This is an operational workflow, not a new accuracy evaluation.')
try:
    with psycopg.connect(**settings(),autocommit=True) as conn:
        runs=rows(conn,'''SELECT d.solicitation_id,s.title,p.extraction_run_id,count(*) AS pages
            FROM core.page_extractions p JOIN core.documents d USING(document_id) JOIN core.solicitations s USING(solicitation_id)
            JOIN core.pipeline_runs r ON r.run_id=p.extraction_run_id WHERE p.status='ok' AND r.status='ok'
            GROUP BY d.solicitation_id,s.title,p.extraction_run_id ORDER BY p.extraction_run_id DESC''')
except psycopg.Error:
    st.error('Start PostgreSQL in your CPU environment, then refresh.');st.stop()
if not runs:st.info('Upload and extract a PDF packet first.');st.stop()
chosen=st.selectbox('Source extraction run',range(len(runs)),format_func=lambda i:f"{runs[i]['title']} · {runs[i]['pages']} pages · {runs[i]['extraction_run_id']}")
r=runs[chosen]
if st.button('Prepare AI batch',type='primary'):
    try:
        with psycopg.connect(**settings(),autocommit=True) as conn:prepared=prepare(conn,ROOT,r['solicitation_id'],r['extraction_run_id'])
        st.session_state['last_ai_preparation']=prepared
        st.session_state['last_ai_source']=(r['solicitation_id'],r['extraction_run_id'])
    except (ValueError,psycopg.Error) as exc:st.error(str(exc))
prepared=st.session_state.get('last_ai_preparation')
if st.session_state.get('last_ai_source')!=(r['solicitation_id'],r['extraction_run_id']):prepared=None
if prepared:
    st.success(f"Prepared {prepared['sections']} sections across {prepared['pages']} pages. No GPU inference has run yet.")
    st.caption('Copy this batch path into the GPU notebook:')
    st.code(prepared['batch_path'],language=None)
    st.write('Switch to the school GPU environment and run notebooks/19_core_llm_gpu.ipynb. PostgreSQL is not needed there. Then return to CPU and restart PostgreSQL to import.')
    prefix=os.environ.get('JUPYTERHUB_SERVICE_PREFIX','/').rstrip('/')
    st.link_button('Open GPU notebook file',prefix+'/files/'+quote('project/georgia-bid-readiness/notebooks/19_core_llm_gpu.ipynb',safe='/'))
st.subheader('Import a completed GPU run')
completed=[]
for path in sorted((ROOT/'experiments/core_finish/llm_batches').glob('*/runs/*/completion.json'),reverse=True):
    try:
        config=read(path.parent/'run_config.json');batch=read(ROOT/config['batch_path']/'batch_config.json')
        if batch['solicitation_id']==r['solicitation_id'] and read(path)['status']=='complete':completed.append(path.parent.relative_to(ROOT).as_posix())
    except (OSError,ValueError,KeyError):continue
if not completed:st.info('No completed AI runs for this solicitation yet. Finish the GPU notebook first.')
else:
    selected=st.selectbox('Completed run',completed)
    if st.button('Preview import'):
        try:
            with psycopg.connect(**settings(),autocommit=True) as conn:report=import_run(conn,ROOT,selected,False)
            st.session_state['previewed_ai_run']=selected;st.json(report)
        except (ValueError,psycopg.Error,OSError) as exc:st.error(str(exc))
    if st.button('Import candidates into review queue',disabled=st.session_state.get('previewed_ai_run')!=selected):
        try:
            with psycopg.connect(**settings(),autocommit=True) as conn:report=import_run(conn,ROOT,selected,True)
            st.success('Imported. Open Review & checklist, select this solicitation and filter method to qwen_sections_v2. No candidates were automatically approved.')
            st.json(report)
        except (ValueError,psycopg.Error,OSError) as exc:st.error(str(exc))
st.caption('Repeat imports reuse identical records. Invalid responses remain in the warehouse but do not become checklist candidates. Import does not replace rules results or earlier reviews.')
