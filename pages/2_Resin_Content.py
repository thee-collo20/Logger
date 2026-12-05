"""Redirect the retired Resin Content page to the unified production entry page."""

import streamlit as st

from auth import require_role

st.set_page_config(page_title="Resin Content | Biashara Masters Sawmill", page_icon="🪵")
require_role({"Admin", "Supervisor", "Operator", "Production Manager"})
st.switch_page("pages/1_Paper_ID.py")
