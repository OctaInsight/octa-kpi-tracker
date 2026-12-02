"""KPI Tracker — Octa Suite. KPIs, deliverables and milestones of proposals and projects.

Login, registration and password reset are the shared Octa account (octa_auth, the same as MOOC Studio and
IgneoSuite; users in the Octa_projects database). The KPI data is in the Data_and_Future database (KPI_* tables).
"""
import streamlit as st

st.set_page_config(page_title="KPI Tracker", page_icon="🎯", layout="wide")

from octa_auth import App, require_login  # noqa: E402
from kpi_tracker import ui, reminders  # noqa: E402

APP = App(id="octa_kpi_tracker", name="KPI Tracker", family="cloudearthi", url=reminders.app_url(),
          tagline="KPIs, deliverables and milestones of proposals and projects", icon="🎯")

user = require_login(APP)
if user is None:
    st.error("The Octa user database is not configured. Add the [octa_users] section to the Streamlit secrets.")
    st.stop()

ui.render_app(user, APP)
