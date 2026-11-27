from pathlib import Path
import sys
import streamlit as st
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
st.set_page_config(page_title='Georgia Bid Readiness',layout='wide')
page=st.navigation([
    st.Page('app_pages/upload_packet.py',title='Upload PDFs',icon=':material/upload_file:'),
    st.Page('app_pages/ai_batches.py',title='AI extraction',icon=':material/science:',default=True),
    st.Page('app_pages/review_checklist_v3.py',title='Review & checklist',icon=':material/checklist:'),
    st.Page('dashboard.py',title='Document explorer',icon=':material/description:'),
])
page.run()
