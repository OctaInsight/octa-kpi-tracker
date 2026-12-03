"""KPI Tracker pages (Streamlit).

Standalone:   render_app(user, APP)                      — used by app.py
Inside another Octa app (e.g. the future writing app), with the same [kpi_db] secrets:
              render_project(project_id, user, view="edit" | "dashboard", key="kpi")
              new_project_form(user, key="kpi")           — returns the new project's id once created
"""
from __future__ import annotations

import base64
import datetime as dt
import html
from pathlib import Path

import pandas as pd
import streamlit as st

from . import db, status, reminders

VERSION = "1.0.0"
S = st.session_state
ICON = {"deliverable": "📄", "milestone": "🏁", "kpi": "📊"}
WEBSITE_URL = "https://{slug}.cloudearthi.com/KPI/"

CSS = """<style>
.block-container{padding-top:1.6rem}
.kp-pill{display:inline-block;font-size:.74rem;border-radius:9px;padding:1px 9px;margin-right:6px;
  border:1px solid #d9d7d1;color:#52514e;white-space:nowrap}
.kp-pill.project{background:#e7f5ec;border-color:#b8e0c6;color:#1d6b3a}
.kp-pill.proposal{background:#fff6e0;border-color:#f0dca8;color:#7a5b00}
.kp-muted{color:#77756f;font-size:.86rem}
.kp-legend span{margin-right:14px;font-size:.84rem;color:#52514e;white-space:nowrap}
.kp-tile{border:1px solid #e4e3df;border-radius:12px;padding:12px 14px;background:#fff}
.kp-tile .hd{margin:0 0 4px 0;font-size:1rem;font-weight:600}
.kp-tile .big{font-size:1.7rem;font-weight:700;line-height:1.2}
.kp-bar{height:7px;background:#ecebe7;border-radius:4px;overflow:hidden;margin-top:6px}
.kp-bar>div{height:100%;border-radius:4px}
.kp-table{width:100%;border-collapse:collapse;font-size:.9rem}
.kp-table th{text-align:left;font-weight:600;color:#52514e;border-bottom:1px solid #e4e3df;padding:6px 8px;
  font-size:.8rem}
.kp-table td{border-bottom:1px solid #f1f0ed;padding:7px 8px;vertical-align:top}
.kp-table td.ref{font-family:ui-monospace,Menlo,monospace;font-size:.82rem;white-space:nowrap}
.kp-table .desc{color:#77756f;font-size:.8rem}
.kp-dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:middle}
</style>"""


# ================================================================================================ helpers
def _flash(kind: str, msg: str):
    S["kp_flash"] = (kind, msg)


def _show_flash():
    f = S.pop("kp_flash", None)
    if f:
        getattr(st, f[0], st.info)(f[1])


def _bump():
    """After a save: new editor keys (drops unsaved edits) and fresh data."""
    S["kp_ver"] = S.get("kp_ver", 0) + 1
    _project_items.clear()


def _e(s) -> str:
    return html.escape("" if s is None else str(s), quote=False)


def _n(v) -> str:
    f = status._num(v)
    if f is None:
        return "–"
    return f"{int(f):,}".replace(",", " ") if f == int(f) else f"{f:g}"


def _date(d) -> str:
    return d.strftime("%d %b %Y") if d else "–"


def _pill(p: dict) -> str:
    s = p.get("status", "proposal")
    return f"<span class='kp-pill {s}'>{'Project' if s == 'project' else 'Proposal'}</span>"


def _legend() -> str:
    return "<div class='kp-legend'>" + "".join(
        f"<span>{status.STATUS[k][1]} {status.STATUS[k][0]}</span>" for k in
        ["overdue", "due_soon", "on_track", "achieved", "planned"]) + "</div>"


def _counts_html(c: dict) -> str:
    parts = [f"{status.STATUS[k][1]} {c[k]}" for k in status.ORDER if c.get(k)]
    return " &nbsp; ".join(parts) or "<span class='kp-muted'>nothing yet</span>"


def _role_word(r: str) -> str:
    return {"admin": "Octa admin", "manager": "manager", "editor": "editor", "viewer": "viewer"}.get(r, r)


def _current_month(p: dict) -> int | None:
    s = status._date(p.get("start_date"))
    if p.get("status") != "project" or not s:
        return None
    today = dt.date.today()
    return max(0, (today.year - s.year) * 12 + today.month - s.month + (1 if today.day >= s.day else 0))


@st.cache_data(ttl=60, show_spinner=False)
def _project_items(project_id: str, _user: dict, user_key: str) -> dict:
    """{kind: [items with status]} — cached a minute; cleared on every save."""
    p = db.get_project(project_id, _user)
    return {k: status.enrich(db.items(k, project_id, _user), p) for k in db.KINDS}


def _items(project_id: str, user: dict) -> dict:
    return _project_items(project_id, user, (user.get("email") or "") + str(S.get("kp_ver", 0)))


def _guard(fn, *args, **kwargs):
    """Run a database call; show its message instead of a crash. Returns the answer or None."""
    try:
        return fn(*args, **kwargs)
    except db.KpiError as e:
        st.error(str(e))
        return None


def _open(project_id: str | None, view: str = "dashboard", key: str = "kpi"):
    S[f"{key}_open"] = (project_id, view) if project_id else None
    if key == "kpi":                    # standalone app: keep it in the address bar (survives a refresh)
        if project_id:
            st.query_params["p"], st.query_params["view"] = project_id, view
        else:
            for k in ("p", "view"):
                if k in st.query_params:
                    del st.query_params[k]


# ================================================================================================ standalone
def render_app(user: dict, app) -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    if not db.enabled():
        st.error("The KPI database is not set up. Add the [kpi_db] section (url and service_key of the "
                 "Data_and_Future database) to the Streamlit secrets.")
        st.stop()
    qp = st.query_params
    if qp.get("p") and not S.get("kpi_open"):
        S["kpi_open"] = (qp["p"], qp.get("view", "dashboard"))
    if S.get("kp_goto"):
        S["kp_page"] = S.pop("kp_goto")
    is_admin = db.is_octa_admin(user)
    pages = ["📁 Projects and proposals", "➕ New project or proposal"] + (["⚙️ KPI admin"] if is_admin else [])
    with st.sidebar:
        st.markdown("### 🎯 KPI Tracker\n<span style='color:#52514e'>KPIs, deliverables and milestones of "
                    "proposals and projects</span>", unsafe_allow_html=True)
        page = st.radio("Go to", pages, key="kp_page", label_visibility="collapsed",
                        on_change=lambda: _open(None))
        st.divider()
        from octa_auth import sidebar as account_box
        account_box(app)
        _sidebar_footer()
    if page == pages[1]:
        pid = new_project_form(user)
        if pid:
            _open(pid, "edit")
            S["kp_goto"] = pages[0]
            st.rerun()
    elif is_admin and page == pages[-1]:
        _page_admin(user)
    elif S.get("kpi_open"):
        pid, view = S["kpi_open"]
        render_project(pid, user, view)
    else:
        _page_projects(user)


def _sidebar_footer():
    st.divider()
    st.markdown("<div style='font-size:.82rem;line-height:1.5;color:#52514e'>"
                f"<b style='color:#0b0b0b'>KPI Tracker {VERSION}</b><br>"
                "© 2026 Octa Insight · Produced by Octa Systems</div>", unsafe_allow_html=True)
    logo = Path(__file__).resolve().parent.parent / "octa_auth" / "octa_logo.png"
    if logo.exists():
        b64 = base64.b64encode(logo.read_bytes()).decode()
        st.markdown(f"<img src='data:image/png;base64,{b64}' alt='Octa Insight' "
                    "style='width:150px;height:auto;margin-top:8px'>", unsafe_allow_html=True)


# ================================================================================================ project list
def _page_projects(user: dict):
    st.title("🎯 KPI Tracker")
    st.caption("Choose a project or proposal to see its dashboard or to edit its deliverables, milestones and KPIs.")
    _show_flash()
    projects = _guard(db.list_projects, user)
    if projects is None:
        return
    if not projects:
        st.info("You have no projects or proposals yet. Create one with **➕ New project or proposal** in the menu, "
                f"or ask a project manager to add you with your account email (**{_e(user.get('email'))}**).")
        return
    c1, c2 = st.columns([1, 2])
    show = c1.segmented_control("Show", ["All", "Projects", "Proposals"], default="All", key="kp_filter",
                                label_visibility="collapsed") or "All"
    q = c2.text_input("Search", placeholder="Search by name or acronym", label_visibility="collapsed",
                      key="kp_search").strip().lower()
    st.markdown(_legend(), unsafe_allow_html=True)
    shown = [p for p in projects
             if (show == "All" or p["status"] == show[:-1].lower())
             and (not q or q in (p["name"] + " " + p.get("acronym", "")).lower())]
    if not shown:
        st.caption("No project matches.")
    for p in shown:
        with st.container(border=True):
            a, b, c = st.columns([3.2, 2, 1.6], vertical_alignment="center")
            title = (f"<b>{_e(p['acronym'])}</b> – " if p.get("acronym") else "") + _e(p["name"])
            facts = [f"you are {_role_word(p['my_role'])}"]
            if p["status"] == "project" and p.get("start_date"):
                m = _current_month(p)
                facts.insert(0, f"started {_date(status._date(p['start_date']))}" + (f" · month {m}" if m else ""))
            a.markdown(f"{_pill(p)} {title}<br><span class='kp-muted'>{' · '.join(facts)}</span>",
                       unsafe_allow_html=True)
            its = _guard(_items, p["id"], user) or {}
            allc = status.counts([i for k in its for i in its[k]])
            b.markdown(_counts_html(allc), unsafe_allow_html=True)
            c.button("📊 Dashboard", key=f"kp_dash_{p['id']}", width="stretch",
                     on_click=_open, args=(p["id"], "dashboard"))
            if db.can_edit(p["my_role"]):
                c.button("✏️ Edit", key=f"kp_edit_{p['id']}", width="stretch",
                         on_click=_open, args=(p["id"], "edit"))


# ================================================================================================ new project
def new_project_form(user: dict, key: str = "kpi") -> str | None:
    """Create a proposal or project. Returns its id when created (else None)."""
    st.title("➕ New project or proposal")
    st.caption("A **proposal** is still being written; turn it into a **project** when it is funded. "
               "You can add deliverables, milestones and KPIs on the next page.")
    kind = st.radio("This is a", ["proposal", "project"], horizontal=True, key=f"{key}_new_kind",
                    format_func=lambda s: "Proposal (in preparation)" if s == "proposal" else "Funded project")
    with st.form(f"{key}_new_form"):
        c1, c2 = st.columns([3, 1])
        name = c1.text_input("Name *", placeholder="e.g. Water resilience through shielding knowledge")
        acronym = c2.text_input("Acronym", placeholder="e.g. WATERSHIELD")
        c3, c4 = st.columns(2)
        coord = c3.text_input("Coordinator (person or organisation)")
        coord_email = c4.text_input("Coordinator email", help="Gets a copy of every deadline reminder.")
        start, duration = None, None
        if kind == "project":
            c5, c6 = st.columns(2)
            start = c5.date_input("Start date *", value=None, format="DD/MM/YYYY")
            duration = c6.number_input("Duration (months)", min_value=1, max_value=120, value=None, step=1)
        else:
            duration = st.number_input("Planned duration (months)", min_value=1, max_value=120, value=None, step=1)
        go = st.form_submit_button("Create", type="primary")
    if not go:
        return None
    fields = {"name": name, "acronym": acronym, "status": kind, "start_date": start, "duration_months": duration,
              "coordinator_name": coord, "coordinator_email": coord_email}
    row = _guard(db.create_project, fields, user)
    if not row:
        return None
    _bump()
    _flash("success", f"**{row['name']}** was created. Add its deliverables, milestones and KPIs below.")
    return row["id"]


# ================================================================================================ one project
def render_project(project_id: str, user: dict, view: str = "dashboard", key: str = "kpi") -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    if key != "kpi" and (S.get(f"{key}_open") or (None,))[0] == project_id:   # embedded: buttons switch the view
        view = S[f"{key}_open"][1]
    p = _guard(db.get_project, project_id, user)
    if not p:
        if key == "kpi":
            st.button("← All projects", on_click=_open, args=(None,))
        return
    role = p["my_role"]
    if view == "edit" and not db.can_edit(role):
        view = "dashboard"
    c1, c2, c3 = st.columns([4, 1.3, 1.3], vertical_alignment="center")
    title = (f"{_e(p['acronym'])} – " if p.get("acronym") else "") + _e(p["name"])
    c1.markdown(f"<h2 style='margin:0'>{title}</h2>{_pill(p)}"
                f"<span class='kp-muted'>you are {_role_word(role)}</span>", unsafe_allow_html=True)
    if key == "kpi":
        c2.button("← All projects", on_click=_open, args=(None,), width="stretch", key=f"{key}_back")
    if view == "edit":
        c3.button("📊 Dashboard", on_click=_open, args=(project_id, "dashboard", key), type="primary",
                  width="stretch", key=f"{key}_todash")
    elif db.can_edit(role):
        c3.button("✏️ Edit data", on_click=_open, args=(project_id, "edit", key), type="primary",
                  width="stretch", key=f"{key}_toedit")
    _show_flash()
    if view == "edit":
        _edit_view(p, user, key)
    else:
        _dashboard(p, user)


# ------------------------------------------------------------------------------------------------ edit
def _edit_view(p: dict, user: dict, key: str):
    role = p["my_role"]
    if p["status"] == "proposal" and db.can_manage(role):
        _make_project_box(p, user, key)
    if db.can_manage(role):
        with st.expander("⚙️ Project details and website page"):
            _details_form(p, user, key)
        with st.expander("👥 People who can open this project"):
            _people(p, user, key)
    st.markdown(_legend(), unsafe_allow_html=True)
    st.caption("Edit the cells like a spreadsheet. Add a row at the bottom of a table; select rows on the left and "
               "press the bin to remove them. Then press **Save**. Colours are updated when you save.")
    its = _guard(_items, p["id"], user)
    if its is None:
        return
    for kind in db.KINDS:
        _kind_editor(p, user, kind, its[kind], key)


def _make_project_box(p: dict, user: dict, key: str):
    with st.container(border=True):
        st.markdown("**🚀 Was this proposal funded?** Turn it into a project. Everything you entered is kept; month "
                    "numbers become dates from the start date, and deadline colours and reminders start.")
        with st.form(f"{key}_mkproj"):
            c1, c2, c3 = st.columns([1.2, 1, 1], vertical_alignment="bottom")
            start = c1.date_input("Project start date", value=None, format="DD/MM/YYYY")
            dur = c2.number_input("Duration (months)", 1, 120, value=p.get("duration_months"), step=1)
            go = c3.form_submit_button("Turn into a project", type="primary")
        if go:
            if _guard(db.make_project, p["id"], start, user, dur):
                _bump()
                _flash("success", "It is a project now. Deadlines and reminders are on.")
                st.rerun()


def _details_form(p: dict, user: dict, key: str):
    with st.form(f"{key}_details"):
        c1, c2 = st.columns([3, 1])
        name = c1.text_input("Name *", p["name"])
        acronym = c2.text_input("Acronym", p.get("acronym") or "")
        c3, c4 = st.columns(2)
        coord = c3.text_input("Coordinator (person or organisation)", p.get("coordinator_name") or "")
        coord_email = c4.text_input("Coordinator email (gets a copy of every reminder)",
                                    p.get("coordinator_email") or "")
        c5, c6, c7 = st.columns(3)
        status_ = c5.selectbox("Type", ["proposal", "project"], index=0 if p["status"] == "proposal" else 1,
                               format_func=str.capitalize)
        start = c6.date_input("Start date", value=status._date(p.get("start_date")), format="DD/MM/YYYY")
        dur = c7.number_input("Duration (months)", 1, 120, value=p.get("duration_months"), step=1)
        st.markdown("**Public KPI page on the project website**")
        c8, c9 = st.columns([1, 2], vertical_alignment="bottom")
        public = c8.toggle("Show on the website", value=bool(p.get("public_page")))
        slug = c9.text_input("Website name", p.get("public_slug") or "",
                             placeholder="e.g. watershield  →  watershield.cloudearthi.com/KPI/",
                             help="Small letters, numbers and dashes. The page shows names, numbers, deadlines and "
                                  "partners, never emails or comments.")
        go = st.form_submit_button("Save details", type="primary")
    if p.get("public_page") and p.get("public_slug"):
        st.caption(f"Public page: {WEBSITE_URL.format(slug=p['public_slug'])} (once the page file is on that site)")
    if go:
        fields = {"name": name, "acronym": acronym, "coordinator_name": coord, "coordinator_email": coord_email,
                  "status": status_, "start_date": start, "duration_months": dur, "public_page": public,
                  "public_slug": slug}
        if _guard(db.update_project, p["id"], fields, user):
            _bump()
            _flash("success", "Saved.")
            st.rerun()
    st.divider()
    sure = st.checkbox(f"I want to delete {p.get('acronym') or p['name']} with all its rows", key=f"{key}_delsure")
    if st.button("🗑 Delete this project", disabled=not sure, key=f"{key}_del"):
        try:
            db.delete_project(p["id"], user)
        except db.KpiError as e:
            st.error(str(e))
        else:
            _bump()
            _flash("success", f"{p['name']} was deleted.")
            _open(None, key=key)
            st.rerun()


def _people(p: dict, user: dict, key: str):
    ms = _guard(db.members, p["id"], user) or []
    st.caption("People need an Octa account with this email address. Octa admins see every project.")
    for m in ms:
        c1, c2, c3 = st.columns([3, 2, 1], vertical_alignment="center")
        c1.markdown(f"{_e(m['email'])}")
        c2.markdown(f"<span class='kp-muted'>{_e(db.ROLES[m['role']])}</span>", unsafe_allow_html=True)
        if c3.button("Remove", key=f"{key}_rm_{m['email']}"):
            try:
                db.remove_member(p["id"], m["email"], user)
            except db.KpiError as e:
                st.error(str(e))
            else:
                st.rerun()
    with st.form(f"{key}_addm", clear_on_submit=True):
        c1, c2, c3 = st.columns([3, 2, 1], vertical_alignment="bottom")
        email = c1.text_input("Email of the person to add")
        role = c2.selectbox("Can", list(db.ROLES), format_func=db.ROLES.get, index=1)
        go = c3.form_submit_button("Add")
    if go:
        try:
            db.add_member(p["id"], email, role, user)
        except db.KpiError as e:
            st.error(str(e))
            return
        _notify_member(p, email.strip().lower(), role, user)
        _flash("success", f"{email.strip()} can now open this project ({role}).")
        st.rerun()


def _notify_member(p: dict, email: str, role: str, user: dict):
    try:
        from octa_auth import mail
        if not mail.enabled():
            return
        who = " ".join(x for x in (user.get("first_name"), user.get("last_name")) if x) or user.get("username", "")
        mail.send(email, f"You have access to {p.get('acronym') or p['name']} in the KPI Tracker",
                  ["Dear colleague,",
                   f"{_e(who)} gave you access to <b>{_e(p['name'])}</b> in the Octa KPI Tracker as "
                   f"<b>{_e(role)}</b>.",
                   "Log in with your Octa account (the same one for all Octa Insight apps). If you do not have one "
                   "yet, create it with this email address."],
                  button=("Open the KPI Tracker", reminders.app_url()))
    except Exception:  # noqa: BLE001 - adding the person worked; the email is a courtesy
        pass


def _kind_editor(p: dict, user: dict, kind: str, rows: list[dict], key: str):
    table, title, word, prefix = db.KINDS[kind]
    c = status.counts(rows)
    label = f"{ICON[kind]} {title} ({len(rows)})" + ("   " + "  ".join(
        f"{status.STATUS[k][1]} {c[k]}" for k in status.ORDER if c.get(k)) if rows else "")
    with st.expander(label, expanded=S.get(f"{key}_lastkind") == kind):
        cols = ["id", "status_label", "ref", "name", "description"] + (["unit"] if kind == "kpi" else []) + \
               ["target_value", "achieved_value", "due_month", "due_date", "deadline", "responsible_partner",
                "responsible_email", "reminder_weeks", "comment"]
        data = [{**r, "status_label": f"{status.STATUS[r['status']][1]} {status.STATUS[r['status']][0]}"}
                for r in rows]
        df = pd.DataFrame(data, columns=cols)
        df["id"] = pd.array(df["id"], dtype="Int64")
        for k in ("due_month", "reminder_weeks"):
            df[k] = pd.array(pd.to_numeric(df[k], errors="coerce").round(), dtype="Int64")
        for k in ("target_value", "achieved_value"):
            df[k] = pd.to_numeric(df[k], errors="coerce").astype("float64")
        for k in ("due_date", "deadline"):
            df[k] = pd.to_datetime(df[k], errors="coerce")
        for k in ("status_label", "ref", "name", "description", "unit", "responsible_partner",
                  "responsible_email", "comment"):
            if k in df:
                df[k] = df[k].astype("object").where(df[k].notna(), None)
        is_kpi = kind == "kpi"
        cfg = {
            "id": None,
            "status_label": st.column_config.TextColumn("Status", disabled=True, width="medium", pinned=True),
            "ref": st.column_config.TextColumn("@ code", width="small", pinned=True,
                                               help=f"Unique code to call this {word} from other apps, e.g. "
                                                    f"{prefix}1. Left empty, it is filled in for you."),
            "name": st.column_config.TextColumn("Name *", width="medium", required=True, pinned=True),
            "description": st.column_config.TextColumn("Description", width="medium"),
            "unit": st.column_config.TextColumn("Unit", width="small", help="e.g. people, events, downloads"),
            "target_value": st.column_config.NumberColumn(
                "Target" if is_kpi else "Target (1 = done)", default=None if is_kpi else 1.0, width="small",
                help="The value we promised." if is_kpi else "Usually 1: the deliverable or milestone itself."),
            "achieved_value": st.column_config.NumberColumn("Achieved so far", default=0.0, width="medium"),
            "due_month": st.column_config.NumberColumn("Month", min_value=1, max_value=120, step=1, width="small",
                                                       help="Project month when it is due (M12 = end of month 12)."),
            "due_date": st.column_config.DateColumn("Exact date", format="DD/MM/YYYY", width="small",
                                                    help="Optional. If set, it is used instead of the month."),
            "deadline": st.column_config.DateColumn("Deadline", format="DD/MM/YYYY", disabled=True, width="small",
                                                    help="From the month and the project start date."),
            "responsible_partner": st.column_config.TextColumn("Responsible partner", width="medium"),
            "responsible_email": st.column_config.TextColumn("Responsible email", width="medium",
                                                             help="Gets the reminder email."),
            "reminder_weeks": st.column_config.NumberColumn(
                "Reminder (weeks before)", min_value=0, max_value=26, step=1, default=2, width="small",
                help="How many weeks before the deadline the reminder is emailed to the responsible person and "
                     "the coordinator. 0 or empty = no reminder."),
            "comment": st.column_config.TextColumn("Comment", width="medium"),
        }
        edited = st.data_editor(df, column_config=cfg, num_rows="dynamic", hide_index=True,
                                width="stretch", key=f"{key}_ed_{kind}_{p['id']}_{S.get('kp_ver', 0)}")
        b1, b2, _ = st.columns([1, 1.4, 4])
        if b1.button(f"💾 Save {title.lower() if kind != 'kpi' else 'KPIs'}", type="primary",
                     key=f"{key}_save_{kind}"):
            records = edited.drop(columns=["status_label", "deadline"]).to_dict("records")
            out = _guard(db.save_items, kind, p["id"], records, user)
            if out is not None:
                S[f"{key}_lastkind"] = kind
                _bump()
                done = [f"{n} {w}" for n, w in ((out["added"], "added"), (out["changed"], "changed"),
                                                (out["deleted"], "removed")) if n]
                _flash("success", f"{title} saved" + (f": {', '.join(done)}." if done else " (no changes)."))
                st.rerun()
        if b2.button("↺ Undo unsaved changes", key=f"{key}_undo_{kind}"):
            S[f"{key}_lastkind"] = kind
            _bump()
            st.rerun()


# ------------------------------------------------------------------------------------------------ dashboard
def _dashboard(p: dict, user: dict):
    its = _guard(_items, p["id"], user)
    if its is None:
        return
    facts = []
    if p["status"] == "project":
        if p.get("start_date"):
            facts.append(f"Started {_date(status._date(p['start_date']))}")
            m = _current_month(p)
            if m:
                facts.append(f"now in month {m}" + (f" of {p['duration_months']}" if p.get("duration_months") else ""))
    elif p.get("duration_months"):
        facts.append(f"{p['duration_months']} months planned")
    if p.get("coordinator_name"):
        facts.append(f"Coordinator: {_e(p['coordinator_name'])}")
    if p.get("public_page") and p.get("public_slug"):
        url = WEBSITE_URL.format(slug=p["public_slug"])
        facts.append(f"<a href='{url}' target='_blank'>Website KPI page ↗</a>")
    if facts:
        st.markdown(f"<span class='kp-muted'>{' · '.join(facts)}</span>", unsafe_allow_html=True)
    if p["status"] == "proposal":
        st.info("This is a proposal: no deadline colours yet. They start when it is turned into a project.")
    cols = st.columns(3)
    for col, kind in zip(cols, db.KINDS):
        rows = its[kind]
        c = status.counts(rows)
        n = len(rows)
        share = c["achieved"] / n if n else 0
        col.markdown(
            f"<div class='kp-tile'><div class='hd'>{ICON[kind]} {db.KINDS[kind][1]}</div>"
            f"<div class='big'>{c['achieved']}<span class='kp-muted' style='font-size:1rem'> of {n} achieved</span>"
            f"</div><div class='kp-bar'><div style='width:{share * 100:.0f}%;background:#1d8a4a'></div></div>"
            f"<div style='margin-top:8px;font-size:.88rem'>{_counts_html(c)}</div></div>", unsafe_allow_html=True)
    st.markdown("<div style='height:10px'></div>" + _legend(), unsafe_allow_html=True)
    only = st.toggle("Show only what needs attention (overdue and due soon)", key="kp_only_attention")
    for kind in db.KINDS:
        rows = its[kind]
        if only:
            rows = [r for r in rows if r["status"] in ("overdue", "due_soon")]
        st.subheader(f"{ICON[kind]} {db.KINDS[kind][1]}")
        if not rows:
            st.caption("Nothing here." if only else "None yet.")
            continue
        st.markdown(_table_html(rows, kind), unsafe_allow_html=True)


def _table_html(rows: list[dict], kind: str) -> str:
    head = ("<tr><th>Status</th><th>@ code</th><th>Name</th><th>Target</th><th>Achieved</th><th>Progress</th>"
            "<th>Deadline</th><th>Responsible</th></tr>")
    body = []
    for r in rows:
        label, emoji, colour, bg = status.STATUS[r["status"]]
        pr = status.progress(r.get("target_value"), r.get("achieved_value"))
        bar = (f"<div class='kp-bar' style='width:90px'><div style='width:{pr * 100:.0f}%;background:{colour}'>"
               f"</div></div><span class='kp-muted'>{pr * 100:.0f}%</span>") if pr is not None else "–"
        unit = f" {_e(r['unit'])}" if kind == "kpi" and r.get("unit") else ""
        dl = _date(r.get("deadline")) + (f" <span class='kp-muted'>(M{r['due_month']})</span>"
                                         if r.get("due_month") else "")
        desc = f"<div class='desc'>{_e(r['description'])}</div>" if r.get("description") else ""
        comment = f"<div class='desc'>💬 {_e(r['comment'])}</div>" if r.get("comment") else ""
        body.append(
            f"<tr style='background:{bg}'><td style='white-space:nowrap;border-left:4px solid {colour}'>"
            f"<span class='kp-dot' style='background:{colour}'></span>{label}</td>"
            f"<td class='ref'>{_e(r['ref'])}</td><td><b>{_e(r['name'])}</b>{desc}{comment}</td>"
            f"<td>{_n(r.get('target_value'))}{unit}</td><td>{_n(r.get('achieved_value'))}{unit}</td><td>{bar}</td>"
            f"<td style='white-space:nowrap'>{dl}</td><td>{_e(r.get('responsible_partner') or '')}</td></tr>")
    return f"<table class='kp-table'>{head}{''.join(body)}</table>"


# ================================================================================================ admin
def _page_admin(user: dict):
    st.title("⚙️ KPI admin")
    st.caption("Projects, deadline reminders and email for the KPI Tracker. Requests and user access for all Octa apps are under 🛡️ Octa admin in the sidebar.")
    _show_flash()
    projects = _guard(db.list_projects, user) or []
    st.subheader("All projects and proposals")
    if projects:
        st.dataframe(pd.DataFrame([{"Acronym": p.get("acronym"), "Name": p["name"], "Type": p["status"],
                                    "Start": p.get("start_date"), "Coordinator email": p.get("coordinator_email"),
                                    "Website page": p.get("public_slug") if p.get("public_page") else "",
                                    "Created by": p.get("created_by")} for p in projects]),
                     hide_index=True, width="stretch")
    else:
        st.caption("None yet.")
    st.subheader("Deadline reminders")
    st.caption("Reminders are sent every morning by the GitHub job in the app's repository (see README). You can "
               "also send today's reminders from here. Each reminder is sent only once per deadline.")
    c1, c2 = st.columns(2)
    if c1.button("👀 Preview today's reminders"):
        r = _guard(reminders.run, dry_run=True)
        if r is not None:
            st.write(f"{r['due']} reminder(s) due today.")
            for x in r["planned"]:
                st.markdown(f"- {_e(x)}")
    if c2.button("✉️ Send today's reminders now", type="primary"):
        with st.spinner("Sending…"):
            r = _guard(reminders.run)
        if r is not None:
            if r.get("error"):
                st.error(r["error"])
            else:
                st.success(f"Sent {len(r['sent'])} of {r['due']}.")
                for x in r["sent"]:
                    st.markdown(f"- ✅ {_e(x)}")
                for x in r["failed"]:
                    st.markdown(f"- ❌ {_e(x)}")
    log = _guard(db.recent_reminders, 30) or []
    if log:
        st.caption("Last reminders sent")
        st.dataframe(pd.DataFrame(log)[["sent_at", "item_kind", "item_id", "deadline", "sent_to"]],
                     hide_index=True, width="stretch")
    st.subheader("Email")
    from octa_auth import mail
    st.caption(mail.diagnose())
    if st.button("Send a test email to me"):
        try:
            mail.send(user["email"], "KPI Tracker: test email", ["This is a test email from the KPI Tracker.",
                                                                  "If you can read it, reminders can be sent."])
            st.success(f"Sent to {user['email']}. Check the inbox and spam folder.")
        except mail.MailError as e:
            st.error(str(e))
