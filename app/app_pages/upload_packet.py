from pathlib import Path
import subprocess,json
import streamlit as st
from src.ingestion.upload_packet import stage
ROOT=Path(__file__).resolve().parents[2]
st.title('Upload solicitation PDFs')
st.caption('CPU rules baseline → source evidence → human review → checklist. No LLM inference is performed here.')
st.info('Upload one original solicitation and any addenda. Enter each addendum number explicitly. Scanned pages can be saved but require OCR before a complete text-based review.')
with st.form('upload_packet',clear_on_submit=False):
    agency=st.text_input('Agency name')
    number=st.text_input('Solicitation number')
    title=st.text_input('Solicitation title')
    source=st.text_input('Official source page URL (optional)')
    original=st.file_uploader('Original solicitation',type=['pdf'],max_upload_size=50)
    extras=st.file_uploader('Addenda (optional)',type=['pdf'],accept_multiple_files=True,max_upload_size=50)
    st.caption('After selecting addenda, click Show addendum fields, then enter their printed numbers before processing.')
    refresh=st.form_submit_button('Show addendum fields')
    numbers={}
    for i,f in enumerate(extras):numbers[i]=st.number_input(f'Addendum number for {f.name}',min_value=1,step=1,value=None,key=f'addendum-number-{i}-{f.name}')
    confirmed=st.checkbox('I checked the solicitation details and the printed addendum numbers.')
    submitted=st.form_submit_button('Process PDFs',type='primary')
if submitted:
    if not confirmed:st.error('Check the document details and confirm before processing.')
    elif original is None:st.error('Select the original solicitation PDF.')
    elif any(value is None for value in numbers.values()):st.error('Enter each printed addendum number before processing.')
    else:
        uploads=[dict(filename=original.name,data=original.getvalue(),document_type='original',amendment_number=None)]
        uploads.extend(dict(filename=f.name,data=f.getvalue(),document_type='addendum',amendment_number=int(numbers[i])) for i,f in enumerate(extras))
        try:
            request=stage(ROOT,agency,number,title,source,uploads)
            py=ROOT/'.venv-de/bin/python'
            if not py.is_file():raise ValueError('DE environment missing; run the setup notebook.')
            with st.spinner('Extracting pages and selecting candidate requirements…'):
                result=subprocess.run([str(py),str(ROOT/'scripts/process_uploaded_packet.py'),str(request)],cwd=ROOT,capture_output=True,text=True,timeout=600)
            report=ROOT/'reports/upload_processing';report.mkdir(parents=True,exist_ok=True)
            log=report/(request.stem+'.log');log.write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
            if result.returncode!=0:raise ValueError('Processing stopped. Details: '+result.stderr[-2500:])
            summary=json.loads(next(line.split('=',1)[1] for line in result.stdout.splitlines() if line.startswith('UPLOAD_RESULT_JSON=')))
            st.success('Packet processed. Open Review & checklist and select your solicitation. Candidates are awaiting your review.')
            a,b,c=st.columns(3)
            a.metric('Documents',summary['documents']);b.metric('Pages',summary['pages']);c.metric('Unreviewed candidate spans',summary['candidate_spans'])
            if summary['pages_needing_review']:st.warning(f"{summary['pages_needing_review']} pages have text-quality flags. Inspect them in Document explorer; OCR may be needed.")
            if not summary['candidate_spans']:st.info('The rules selected no candidates. This does not establish that the packet has no requirements.')
            with st.expander('Processing record'):st.json(summary)
        except (ValueError,OSError,subprocess.TimeoutExpired) as e:st.error(str(e))
st.caption('Repeated identical packets reuse stored versions and processing records. Changed PDF bytes create a new version; earlier versions and reviews remain visible. No automatic supersession is inferred.')
