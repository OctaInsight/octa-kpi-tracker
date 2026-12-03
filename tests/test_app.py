"""Click through the Streamlit pages with a test user and the in-memory database."""
import datetime as dt
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import octa_auth  # noqa: E402
from kpi_tracker import db  # noqa: E402
from tests.fake_db import install  # noqa: E402

USERS = {"admin": {"email": "octainsight@gmail.com", "role": "admin", "first_name": "Octa", "username": "octa"},
         "anna": {"email": "anna@uni.eu", "role": "user", "first_name": "Anna", "username": "anna"},
         "bob": {"email": "bob@uni.eu", "role": "user", "username": "bob"}}
CURRENT = {"user": USERS["anna"]}


@pytest.fixture
def fake(monkeypatch):
    f = install(monkeypatch)
    monkeypatch.setattr(octa_auth, "require_login", lambda app, required=True: CURRENT["user"])
    monkeypatch.setattr(octa_auth, "sidebar", lambda app: None)
    return f


def app(user="anna"):
    CURRENT["user"] = USERS[user]
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    return at


def texts(at) -> str:
    return "\n".join(m.value for m in at.markdown) + "\n".join(str(i.value) for i in at.info) + \
        "\n".join(str(e.value) for e in at.error)


def seed(fake):
    p = db.create_project({"name": "Water Shield", "acronym": "WS", "status": "project",
                           "start_date": dt.date(2025, 6, 1), "coordinator_email": "c@x.org"}, USERS["anna"])
    db.save_items("kpi", p["id"], [
        {"ref": "@KPI1", "name": "Teachers trained", "target_value": 120, "achieved_value": 130, "due_month": 12},
        {"ref": "@KPI2", "name": "Events", "target_value": 6, "achieved_value": 1, "due_month": 12},
        {"ref": "@KPI3", "name": "Downloads", "target_value": 1000, "due_month": 30}], USERS["anna"])
    db.save_items("deliverable", p["id"], [{"ref": "@D1.1", "name": "Plan", "due_month": 3, "target_value": 1,
                                            "achieved_value": 1}], USERS["anna"])
    db.add_member(p["id"], "bob@uni.eu", "viewer", USERS["anna"])
    return p


def test_empty_list_then_create_proposal(fake):
    at = app()
    assert "You have no projects" in texts(at)
    at.sidebar.radio(key="kp_page").set_value("➕ New project or proposal").run()
    at.text_input[0].input("Inspiring proposal")
    at.button(key="FormSubmitter:kpi_new_form-Create").click().run()
    assert not at.exception, at.exception
    assert fake.t["KPI_projects"][0]["name"] == "Inspiring proposal"
    assert fake.t["KPI_members"][0]["role"] == "manager"
    # we land in the edit view with the three tables and the "turn into a project" box
    page = texts(at)
    assert "Was this proposal funded" in page
    labels = [e.label for e in at.expander]
    assert any(l.startswith("📄 Deliverables") for l in labels) and any(l.startswith("📊 KPIs") for l in labels)
    assert any(l.startswith("🏁 Milestones") for l in labels)


def test_list_dashboard_and_edit(fake):
    p = seed(fake)
    at = app()
    page = texts(at)
    # KPI2 overdue (M12 = May 2026), KPI3 on the way (M30), KPI1 and D1.1 achieved
    assert "Water Shield" in page and "🔴 1" in page and "🔵 1" in page and "🟢 2" in page
    at.button(key=f"kp_dash_{p['id']}").click().run()
    assert not at.exception, at.exception
    page = texts(at)
    assert "of 3 achieved" in page and "Teachers trained" in page and "Overdue" in page
    at.button(key="kpi_toedit").click().run()
    assert not at.exception, at.exception
    # save the KPI table unchanged via the button: nothing changes
    at.button(key="kpi_save_kpi").click().run()
    assert not at.exception, at.exception
    assert any("KPIs saved (no changes)" in s.value for s in at.success), [s.value for s in at.success]
    before = {r["ref"]: (r["target_value"], r["achieved_value"], r["due_month"], r["due_date"], r["reminder_weeks"])
              for r in fake.t["KPI_kpis"]}
    assert before["@KPI2"] == (6, 1, 12, None, 2)


def test_viewer_sees_dashboard_only_and_stranger_nothing(fake):
    p = seed(fake)
    at = app("bob")
    assert "Water Shield" in texts(at)
    assert not [b for b in at.button if b.key == f"kp_edit_{p['id']}"]
    at.button(key=f"kp_dash_{p['id']}").click().run()
    assert not [b for b in at.button if b.key == "kpi_toedit"]
    CURRENT["user"] = {"email": "eve@x.org", "role": "user", "username": "eve"}
    at2 = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at2.query_params["p"] = p["id"]
    at2.run()
    assert "You do not have permission" in texts(at2)


def test_turn_into_project_and_admin_page(fake):
    p = db.create_project({"name": "Prop", "status": "proposal"}, USERS["anna"])
    at = app()
    at.button(key=f"kp_edit_{p['id']}").click().run()
    at.date_input[0].set_value(dt.date(2026, 1, 1))
    at.button(key="FormSubmitter:kpi_mkproj-Turn into a project").click().run()
    assert not at.exception, at.exception
    assert fake.t["KPI_projects"][0]["status"] == "project"
    adm = app("admin")
    adm.sidebar.radio(key="kp_page").set_value("⚙️ KPI admin").run()
    assert not adm.exception, adm.exception
    adm.button[0].click().run()          # preview reminders
    assert not adm.exception, adm.exception
