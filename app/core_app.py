from pathlib import Path
import sys
import streamlit as st

PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT))
st.set_page_config(page_title='Georgia Bid Readiness',layout='wide')
page=st.navigation([
    st.Page('app_pages/review_checklist.py',title='Review & checklist',icon=':material/checklist:',default=True),
    st.Page('dashboard.py',title='Document explorer',icon=':material/description:'),
])
page.run()
