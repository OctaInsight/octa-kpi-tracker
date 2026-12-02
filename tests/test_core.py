"""Status rules, saving tables, access, @ references and reminders (no network)."""
import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kpi_tracker import db, refs, reminders, status  # noqa: E402
from tests.fake_db import install  # noqa: E402

ADMIN = {"email": "octainsight@gmail.com", "role": "admin", "first_name": "Octa"}
ANNA = {"email": "anna@uni.eu", "role": "user", "first_name": "Anna"}
BOB = {"email": "bob@uni.eu", "role": "user"}
TODAY = dt.date(2026, 12, 2)


# ------------------------------------------------------------------------------------------------ status
@pytest.mark.parametrize("start,month,exact,expected", [
    ("2025-06-01", 12, None, dt.date(2026, 5, 31)),      # same as the database: M12 ends 31 May 2026
    ("2025-06-01", 3, None, dt.date(2025, 8, 31)),
    ("2025-01-31", 1, None, dt.date(2025, 2, 27)),       # Postgres: 31 Jan + 1 month = 28 Feb, minus a day
    ("2025-06-01", 12, "2026-01-15", dt.date(2026, 1, 15)),
    (None, 12, None, None),
])
def test_deadline(start, month, exact, expected):
    assert status.deadline(start, month, exact) == expected


@pytest.mark.parametrize("pstatus,target,achieved,due,weeks,expected", [
    ("project", 10, 10, dt.date(2025, 8, 31), 2, "achieved"),
    ("project", 10, 2, dt.date(2025, 8, 31), 2, "overdue"),
    ("project", 10, 2, dt.date(2028, 9, 30), 2, "on_track"),
    ("project", 1, 0, TODAY + dt.timedelta(days=5), 2, "due_soon"),
    ("project", 1, 0, TODAY + dt.timedelta(days=20), 2, "on_track"),
    ("project", 1, 0, TODAY + dt.timedelta(days=20), 4, "due_soon"),
    ("project", 1, 0, TODAY + dt.timedelta(days=10), None, "due_soon"),   # empty weeks: colours use 2 weeks
    ("project", 1, 0, TODAY, 2, "due_soon"),                               # due today is not late yet
    ("proposal", 10, 2, dt.date(2025, 8, 31), 2, "planned"),
    ("proposal", 10, 10, None, 2, "achieved"),
    ("project", None, 5, dt.date(2025, 8, 31), 2, "overdue"),
    ("project", 10, 2, None, 2, "planned"),
])
def test_status(pstatus, target, achieved, due, weeks, expected):
    assert status.item_status(pstatus, target, achieved, due, weeks, TODAY) == expected


# ------------------------------------------------------------------------------------------------ projects
@pytest.fixture
def fake(monkeypatch):
    return install(monkeypatch)


def make(user=ANNA, **kw):
    f = {"name": "Water Shield", "acronym": "WS", "status": "proposal"}
    f.update(kw)
    return db.create_project(f, user)


def test_creator_is_manager_and_others_see_nothing(fake):
    p = make()
    assert db.role_in(p["id"], ANNA) == "manager"
    assert db.role_in(p["id"], BOB) is None
    assert [x["id"] for x in db.list_projects(ANNA)] == [p["id"]]
    assert db.list_projects(BOB) == []
    assert db.list_projects(ADMIN)[0]["my_role"] == "admin"
    with pytest.raises(db.KpiError):
        db.items("kpi", p["id"], BOB)
    with pytest.raises(db.KpiError):
        db.save_items("kpi", p["id"], [{"name": "x"}], BOB)


def test_project_needs_start_date():
    assert "the start date" in " ".join(db.check_project_fields({"name": "A", "status": "project"}))
    assert db.check_project_fields({"name": "A", "status": "proposal"}) == []
    assert db.check_project_fields({"name": "A", "status": "proposal", "public_page": True})


def test_viewer_cannot_edit_and_member_roles(fake):
    p = make()
    db.add_member(p["id"], " Bob@Uni.eu ", "viewer", ANNA)
    assert db.role_in(p["id"], BOB) == "viewer"
    with pytest.raises(db.KpiError):
        db.save_items("kpi", p["id"], [{"name": "x"}], BOB)
    with pytest.raises(db.KpiError):
        db.add_member(p["id"], "c@x.org", "editor", BOB)
    db.add_member(p["id"], "bob@uni.eu", "editor", ANNA)            # change role, no duplicate
    assert len(db.members(p["id"], ANNA)) == 2 and db.role_in(p["id"], BOB) == "editor"
    with pytest.raises(db.KpiError, match="last manager"):
        db.remove_member(p["id"], "anna@uni.eu", ANNA)


def test_save_add_change_delete_and_refs(fake):
    p = make()
    out = db.save_items("kpi", p["id"], [
        {"ref": None, "name": "Teachers trained", "target_value": 120, "unit": "people", "due_month": 24},
        {"ref": "KPI7", "name": "Events", "target_value": 6.0},
        {"ref": float("nan"), "name": "Downloads", "target_value": 1000},
        {"ref": None, "name": None, "description": None},           # blank row is ignored
    ], ANNA)
    assert out == {"added": 3, "changed": 0, "deleted": 0}
    rows = db.items("kpi", p["id"], ANNA)
    assert [r["ref"] for r in rows] == ["@KPI8", "@KPI7", "@KPI9"]   # numbered after the highest used
    # change one, delete one, swap a ref into a freed one
    rows[0]["achieved_value"] = 45
    out = db.save_items("kpi", p["id"], [rows[0], {**rows[2], "ref": "@KPI7"}], ANNA)
    assert out == {"added": 0, "changed": 2, "deleted": 1}
    assert {r["ref"]: r["achieved_value"] for r in db.items("kpi", p["id"], ANNA)} == {"@KPI8": 45, "@KPI7": 0}


def test_refs_unique_across_tables_and_bad_input(fake):
    p = make()
    db.save_items("deliverable", p["id"], [{"ref": "D1.1", "name": "Plan"}], ANNA)
    with pytest.raises(db.KpiError, match="already used by a deliverable"):
        db.save_items("milestone", p["id"], [{"ref": "@D1.1", "name": "Kick-off"}], ANNA)
    with pytest.raises(db.KpiError) as e:
        db.save_items("kpi", p["id"], [{"ref": "@A", "name": "x"}, {"ref": "@A", "name": "y"},
                                       {"ref": "@B", "name": "", "responsible_email": "nope"},
                                       {"ref": "@C", "name": "z", "due_month": 200}], ANNA)
    msg = str(e.value)
    assert "used twice" in msg and "needs a name" in msg and "not a valid email" in msg and "between 1 and 120" in msg
    assert db.items("kpi", p["id"], ANNA) == []                     # nothing saved


def test_make_project_and_delete(fake):
    p = make()
    db.save_items("deliverable", p["id"], [{"ref": "@D1", "name": "Plan", "due_month": 6, "target_value": 1}], ANNA)
    db.make_project(p["id"], dt.date(2026, 1, 1), ANNA, 36)
    p2 = db.get_project(p["id"], ANNA)
    assert p2["status"] == "project" and p2["duration_months"] == 36
    assert db.items("deliverable", p["id"], ANNA)[0]["name"] == "Plan"      # data kept
    db.delete_project(p["id"], ANNA)
    assert db.list_projects(ANNA) == [] and fake.t["KPI_deliverables"] == []


# ------------------------------------------------------------------------------------------------ @ references
def test_refs_fill(fake):
    p = make(status="project", start_date=dt.date(2025, 6, 1))
    db.save_items("kpi", p["id"], [{"ref": "@KPI3", "name": "Teachers trained", "description": "Trained in Egypt",
                                    "target_value": 120, "achieved_value": 45, "unit": "people", "due_month": 24,
                                    "responsible_partner": "Octa"}], ANNA)
    db.save_items("deliverable", p["id"], [{"ref": "@D2.1", "name": "Training plan", "due_month": 6,
                                            "target_value": 1}], ANNA)
    t = refs.fill("We train @KPI3.value @KPI3.unit (now @KPI3.achieved) by M@KPI3.month; see @D2.1. "
                  "@KPI3.description. @D2.1.deadline. @KPI3 / @X9 stays.", p["id"], ANNA)
    assert t == ("We train 120 people (now 45) by M24; see Training plan: 1 (M6). Trained in Egypt. 2025-11-30. "
                 "Teachers trained: 120 people (M24) / @X9 stays.")
    assert refs.lookup(p["id"], "kpi3", ANNA)["responsible_partner"] == "Octa"


# ------------------------------------------------------------------------------------------------ reminders
def test_reminders_once_to_responsible_and_coordinator(fake):
    p = make(status="project", start_date=dt.date(2025, 6, 1), coordinator_email="coord@uni.eu")
    soon = TODAY + dt.timedelta(days=10)
    db.save_items("deliverable", p["id"], [
        {"ref": "@D1", "name": "Due soon", "due_date": soon, "target_value": 1, "responsible_email": "r@x.org"},
        {"ref": "@D2", "name": "Done", "due_date": soon, "target_value": 1, "achieved_value": 1,
         "responsible_email": "r@x.org"},
        {"ref": "@D3", "name": "Far", "due_date": soon + dt.timedelta(days=60), "target_value": 1,
         "responsible_email": "r@x.org"},
        {"ref": "@D4", "name": "No reminder", "due_date": soon, "target_value": 1, "reminder_weeks": 0,
         "responsible_email": "r@x.org"},
        {"ref": "@D5", "name": "Late", "due_date": TODAY - dt.timedelta(days=1), "target_value": 1,
         "responsible_email": "r@x.org"},
    ], ANNA)
    db.save_items("milestone", p["id"], [{"ref": "@MS1", "name": "Window 4w", "due_date": TODAY + dt.timedelta(27),
                                          "reminder_weeks": 4, "target_value": 1}], ANNA)
    sent = []
    r = reminders.run(today=TODAY, send=lambda to, subj, paras, button: sent.append((to, subj)))
    assert r["failed"] == [] and len(r["sent"]) == 2
    assert sorted(t for t, _ in sent) == ["coord@uni.eu", "coord@uni.eu", "r@x.org"]
    assert any("D1 Due soon is due 12 December 2026 (WS)" in s for _, s in sent)
    again = reminders.run(today=TODAY, send=lambda *a, **k: sent.append(a))
    assert again["due"] == 0 and len(sent) == 3                     # never twice
    # proposals never get reminders
    q = make(name="Prop", acronym="PR", coordinator_email="c@x.org")
    db.save_items("kpi", q["id"], [{"ref": "@K1", "name": "x", "due_date": soon, "target_value": 3}], ANNA)
    assert reminders.due(TODAY) == []


def test_reminder_failure_is_retried(fake):
    p = make(status="project", start_date=dt.date(2025, 6, 1))
    db.save_items("kpi", p["id"], [{"ref": "@K1", "name": "x", "due_date": TODAY, "target_value": 3,
                                    "responsible_email": "r@x.org"}], ANNA)

    def boom(*a, **k):
        raise RuntimeError("provider down")
    r = reminders.run(today=TODAY, send=boom)
    assert len(r["failed"]) == 1 and fake.t["KPI_reminders"] == []
    assert reminders.due(TODAY)                                     # still waiting for the next run


def test_website_page_is_built_from_the_block():
    import importlib.util
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("bw", root / "tools" / "build_website.py")
    bw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bw)
    assert (root / "website" / "KPI" / "index.html").read_text() == bw.build(), "run python tools/build_website.py"
    assert "service_key" not in bw.build() and "sb_secret" not in bw.build()


def test_octa_suite_link_always_opens_the_suite(monkeypatch):
    from octa_auth import ui as oui, client
    app = oui.App(id="octa_kpi_tracker", name="KPI Tracker", url="https://octakpi.streamlit.app/")
    for wrong in ("https://octakpi.streamlit.app/", "octakpi.streamlit.app", "", "https://igneosuite.streamlit.app"):
        monkeypatch.setattr(client, "setting", lambda name, default=None, w=wrong: w or default)
        assert oui.suite_link(app) == "https://octa-suite.streamlit.app/"
