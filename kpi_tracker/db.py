"""KPI Tracker data in the Data_and_Future database (tables KPI_*), through Supabase's REST API.

Settings (Streamlit secrets, or environment variables for scripts):

    [kpi_db]
    url = "https://elqdtcmewughlpwejtsn.supabase.co"
    service_key = "sb_secret_..."      # Data_and_Future -> Project Settings -> API Keys -> secret key

The secret key never leaves the server: Streamlit runs the Python here, the browser only sees the pages.
Row level security keeps the publishable key out of these tables. Who may see or change a project is
checked in this module (`role_in`) before any read or write the app makes for a user.
"""
from __future__ import annotations

import datetime as dt
import math
import os
import re

import requests

KINDS = {
    #             table               title           singular       ref prefix
    "deliverable": ("KPI_deliverables", "Deliverables", "deliverable", "@D"),
    "milestone":   ("KPI_milestones",   "Milestones",   "milestone",   "@MS"),
    "kpi":         ("KPI_kpis",         "KPIs",         "KPI",         "@KPI"),
}
ITEM_FIELDS = ["ref", "name", "description", "unit", "target_value", "achieved_value", "due_month", "due_date",
               "responsible_partner", "responsible_email", "reminder_weeks", "comment", "sort_order"]
PROJECT_FIELDS = ["name", "acronym", "status", "start_date", "duration_months", "coordinator_name",
                  "coordinator_email", "public_slug", "public_page"]
ROLES = {"manager": "Manager (edit and add people)", "editor": "Editor (edit the tables)",
         "viewer": "Viewer (dashboard only)"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
REF_RE = re.compile(r"^@[A-Za-z0-9._-]{1,30}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")


class KpiError(RuntimeError):
    """A readable message for the user. `code` is the database error code, if any (23505 = duplicate)."""

    def __init__(self, msg: str, code: str = ""):
        super().__init__(msg)
        self.code = code


# ------------------------------------------------------------------------------------------------ settings
def _secret(name: str) -> str:
    env = os.environ.get("KPI_DB_" + name.upper())
    if env:
        return env.strip()
    try:
        import streamlit as st
        return str(st.secrets["kpi_db"].get(name, "") or "").strip()
    except Exception:
        return ""


def enabled() -> bool:
    return bool(_secret("url") and _secret("service_key"))


_HTTP = None


def _http():
    global _HTTP
    if _HTTP is None:
        _HTTP = requests.Session()
    return _HTTP


def _headers(extra=None) -> dict:
    key = "".join(_secret("service_key").split())
    h = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):                 # legacy service_role JWT
        h["Authorization"] = f"Bearer {key}"
    h.update(extra or {})
    return h


def _call(method: str, path: str, params=None, json=None, prefer: str | None = None):
    url = _secret("url")
    if not enabled():
        raise KpiError("The KPI database is not set up: add [kpi_db] url and service_key to the Streamlit secrets.")
    try:
        r = _http().request(method, f"{url.rstrip('/')}/rest/v1/{path}", params=params, json=json, timeout=20,
                            headers=_headers({"Prefer": prefer} if prefer else None))
    except requests.RequestException as e:
        raise KpiError(f"The KPI database could not be reached ({type(e).__name__}). Please try again.") from None
    if r.status_code >= 400:
        try:
            code = r.json().get("code", "")
        except ValueError:
            code = ""
        raise KpiError(_explain(r), code)
    return r.json() if r.content else None


def _explain(r) -> str:
    try:
        j = r.json()
        msg, code = j.get("message", ""), j.get("code", "")
    except ValueError:
        msg, code = r.text[:200], ""
    if code == "23505":
        if "public_slug" in msg:
            return "Another project already uses this website name."
        return "Two rows have the same @ reference. Each @ reference must be unique within the project."
    if code == "23514":
        return f"A value is not allowed ({msg})."
    if r.status_code in (401, 403):
        return "The KPI database refused the key. Check [kpi_db] service_key in the Streamlit secrets."
    return f"The KPI database answered with an error ({r.status_code}): {msg}"


def _clean(v):
    """JSON-safe value: NaN/NaT -> None, dates -> ISO text, whole floats stay floats."""
    if v is None or type(v).__name__ in ("NaTType", "NAType"):
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()[:10]
    if hasattr(v, "item"):                     # numpy scalars
        return _clean(v.item())
    if type(v).__name__ in ("NaTType", "NAType"):
        return None
    return v


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


# ------------------------------------------------------------------------------------------------ access
def is_octa_admin(user: dict) -> bool:
    return (user or {}).get("role") == "admin"


def _email(user: dict) -> str:
    return ((user or {}).get("email") or "").strip().lower()


def role_in(project_id: str, user: dict) -> str | None:
    """'admin' (Octa admin), 'manager', 'editor', 'viewer' or None (no access)."""
    if is_octa_admin(user):
        return "admin"
    rows = _call("GET", "KPI_members", {"project_id": f"eq.{project_id}", "email": f"eq.{_email(user)}",
                                         "select": "role"})
    return rows[0]["role"] if rows else None


def can_edit(role: str | None) -> bool:
    return role in ("admin", "manager", "editor")


def can_manage(role: str | None) -> bool:
    return role in ("admin", "manager")


def _need(project_id: str, user: dict, check) -> str:
    role = role_in(project_id, user)
    if not check(role):
        raise KpiError("You do not have permission for this in this project.")
    return role


# ------------------------------------------------------------------------------------------------ projects
def list_projects(user: dict) -> list[dict]:
    """Projects and proposals this user may open, each with `my_role`."""
    if is_octa_admin(user):
        out = [{**p, "my_role": "admin"} for p in _call("GET", "KPI_projects", {"select": "*"})]
    else:
        mine = _call("GET", "KPI_members", {"email": f"eq.{_email(user)}", "select": "role,KPI_projects(*)"})
        out = [{**m["KPI_projects"], "my_role": m["role"]} for m in mine if m.get("KPI_projects")]
    return sorted(out, key=lambda p: (p["status"] != "project", p["name"].lower()))


def get_project(project_id: str, user: dict) -> dict:
    role = _need(project_id, user, bool)
    rows = _call("GET", "KPI_projects", {"id": f"eq.{project_id}", "select": "*"})
    if not rows:
        raise KpiError("This project no longer exists.")
    return {**rows[0], "my_role": role}


def check_project_fields(f: dict) -> list[str]:
    problems = []
    if not (f.get("name") or "").strip():
        problems.append("a name")
    if f.get("status") not in ("proposal", "project"):
        problems.append("whether it is a proposal or a project")
    if f.get("status") == "project" and not f.get("start_date"):
        problems.append("the start date (needed to turn month numbers into dates)")
    ce = (f.get("coordinator_email") or "").strip()
    if ce and not EMAIL_RE.match(ce):
        problems.append("a valid coordinator email")
    slug = (f.get("public_slug") or "").strip()
    if slug and not SLUG_RE.match(slug):
        problems.append("a website name of small letters, numbers and dashes (e.g. watershield)")
    if f.get("public_page") and not slug:
        problems.append("a website name for the public KPI page")
    return problems


def _project_payload(f: dict) -> dict:
    p = {k: _clean(f.get(k)) for k in PROJECT_FIELDS if k in f}
    for k in ("name", "acronym", "coordinator_name"):
        if k in p:
            p[k] = (p[k] or "").strip()
    if "coordinator_email" in p:
        p["coordinator_email"] = (p["coordinator_email"] or "").strip().lower()
    if "public_slug" in p:
        p["public_slug"] = (p["public_slug"] or "").strip().lower() or None
    return p


def create_project(fields: dict, user: dict) -> dict:
    problems = check_project_fields(fields)
    if problems:
        raise KpiError("Please give " + ", ".join(problems) + ".")
    p = _project_payload(fields)
    p["created_by"] = _email(user)
    if p.get("status") == "project":
        p["became_project_at"] = _now()
    row = _call("POST", "KPI_projects", json=p, prefer="return=representation")[0]
    _call("POST", "KPI_members", json={"project_id": row["id"], "email": _email(user), "role": "manager",
                                       "added_by": _email(user)}, prefer="resolution=merge-duplicates")
    return row


def update_project(project_id: str, fields: dict, user: dict) -> dict:
    _need(project_id, user, can_manage)
    problems = check_project_fields(fields)
    if problems:
        raise KpiError("Please give " + ", ".join(problems) + ".")
    p = _project_payload(fields)
    p["updated_at"] = _now()
    return _call("PATCH", "KPI_projects", {"id": f"eq.{project_id}"}, json=p, prefer="return=representation")[0]


def make_project(project_id: str, start_date: dt.date, user: dict, duration_months=None) -> dict:
    """Turn a proposal into a funded project (keeps all its KPIs, deliverables and milestones)."""
    _need(project_id, user, can_manage)
    if not start_date:
        raise KpiError("Please give the project's start date.")
    p = {"status": "project", "start_date": _clean(start_date), "became_project_at": _now(), "updated_at": _now()}
    if duration_months:
        p["duration_months"] = int(duration_months)
    return _call("PATCH", "KPI_projects", {"id": f"eq.{project_id}"}, json=p, prefer="return=representation")[0]


def delete_project(project_id: str, user: dict) -> None:
    _need(project_id, user, can_manage)
    _call("DELETE", "KPI_projects", {"id": f"eq.{project_id}"})


# ------------------------------------------------------------------------------------------------ people
def members(project_id: str, user: dict) -> list[dict]:
    _need(project_id, user, bool)
    return _call("GET", "KPI_members", {"project_id": f"eq.{project_id}", "select": "*", "order": "added_at.asc"})


def add_member(project_id: str, email: str, role: str, user: dict) -> None:
    _need(project_id, user, can_manage)
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise KpiError("Please give a valid email address (the one the person uses for their Octa account).")
    if role not in ROLES:
        raise KpiError("Unknown role.")
    _call("POST", "KPI_members", json={"project_id": project_id, "email": email, "role": role,
                                       "added_by": _email(user)}, prefer="resolution=merge-duplicates")


def remove_member(project_id: str, email: str, user: dict) -> None:
    _need(project_id, user, can_manage)
    others = [m for m in members(project_id, user) if m["role"] == "manager" and m["email"] != email]
    if not others and not is_octa_admin(user) and email == _email(user):
        raise KpiError("You are the last manager of this project. Make someone else manager first.")
    _call("DELETE", "KPI_members", {"project_id": f"eq.{project_id}", "email": f"eq.{email}"})


# ------------------------------------------------------------------------------------------------ items
def items(kind: str, project_id: str, user: dict | None) -> list[dict]:
    """KPIs, deliverables or milestones of a project, in table order. `user=None` is for trusted scripts."""
    if user is not None:
        _need(project_id, user, bool)
    return _call("GET", KINDS[kind][0], {"project_id": f"eq.{project_id}", "select": "*",
                                         "order": "sort_order.asc,id.asc"})


def all_refs(project_id: str) -> dict:
    """{ref: kind} for every row of the project (all three tables)."""
    out = {}
    for kind, (table, *_rest) in KINDS.items():
        for r in _call("GET", table, {"project_id": f"eq.{project_id}", "select": "ref"}):
            out[r["ref"]] = kind
    return out


def normalise_ref(ref, kind: str, number: int) -> str:
    """'D1.1' -> '@D1.1'; empty -> prefix + number (e.g. @KPI4); spaces removed."""
    r = "".join(str(ref or "").split())
    if r.lower() in ("", "nan", "none"):
        return f"{KINDS[kind][3]}{number}"
    return r if r.startswith("@") else "@" + r


def check_rows(kind: str, rows: list[dict], other_refs: dict) -> list[str]:
    """Problems in the edited rows (empty list = fine). `other_refs` = refs used by the other two tables."""
    problems, seen = [], set()
    word = KINDS[kind][2]
    for i, r in enumerate(rows, 1):
        label = f"Row {i}" + (f" ({r['ref']})" if r.get("ref") else "")
        if not (r.get("name") or "").strip():
            problems.append(f"{label}: the {word} needs a name.")
        if not REF_RE.match(r["ref"]):
            problems.append(f"{label}: the @ reference may use letters, numbers, dots, dashes and underscores only.")
        if r["ref"] in seen:
            problems.append(f"{label}: {r['ref']} is used twice.")
        elif r["ref"] in other_refs:
            problems.append(f"{label}: {r['ref']} is already used by a {KINDS[other_refs[r['ref']]][2]}.")
        seen.add(r["ref"])
        em = (r.get("responsible_email") or "").strip()
        if em and not EMAIL_RE.match(em):
            problems.append(f"{label}: '{em}' is not a valid email.")
        m = r.get("due_month")
        if m is not None and not (1 <= m <= 120):
            problems.append(f"{label}: the month must be between 1 and 120.")
        w = r.get("reminder_weeks")
        if w is not None and not (0 <= w <= 26):
            problems.append(f"{label}: the reminder must be between 0 and 26 weeks before the deadline.")
    return problems


def _row_payload(r: dict, kind: str, index: int) -> dict:
    p = {k: _clean(r.get(k)) for k in ITEM_FIELDS}
    if "reminder_weeks" not in r:            # not given at all: the default; an emptied cell means no reminder
        p["reminder_weeks"] = 2
    for k in ("name", "description", "unit", "responsible_partner", "comment"):
        p[k] = "" if p.get(k) is None else str(p[k]).strip()
    p["responsible_email"] = (p.get("responsible_email") or "").strip().lower()
    p["ref"] = normalise_ref(p.get("ref"), kind, index)
    for k in ("due_month", "reminder_weeks"):
        if p.get(k) is not None:
            p[k] = int(float(p[k]))
    if p.get("achieved_value") is None:
        p["achieved_value"] = 0
    p["sort_order"] = index
    return p


def prepare_rows(kind: str, rows: list[dict]) -> list[dict]:
    """Rows from the table editor -> clean payloads (blank rows dropped, refs filled in, order kept).
    New refs are numbered after the highest number already used with the same prefix."""
    rows = [r for r in rows if any(_clean(r.get(k)) not in (None, "") for k in ("ref", "name", "description"))]
    prefix = KINDS[kind][3]
    used = [int(m.group(1)) for r in rows
            for m in [re.match(re.escape(prefix) + r"(\d+)$", normalise_ref(r.get("ref"), kind, 0))] if m]
    nxt = max(used, default=0)
    out = []
    for i, r in enumerate(rows, 1):
        ref = _clean(r.get("ref"))
        if ref in (None, "") or str(ref).strip().lower() == "nan":
            nxt += 1
            r = {**r, "ref": f"{prefix}{nxt}"}
        p = _row_payload(r, kind, i)
        if r.get("id") is not None and _clean(r.get("id")) is not None:
            p["id"] = int(_clean(r["id"]))
        out.append(p)
    return out


def save_items(kind: str, project_id: str, rows: list[dict], user: dict) -> dict:
    """Save the whole table of one kind: update changed rows, add new ones, delete removed ones.
    Returns counts {'added', 'changed', 'deleted'}."""
    _need(project_id, user, can_edit)
    table = KINDS[kind][0]
    payload = prepare_rows(kind, rows)
    others = {r: k for r, k in all_refs(project_id).items() if k != kind}
    problems = check_rows(kind, payload, others)
    if problems:
        raise KpiError("Nothing was saved. Please fix:\n\n- " + "\n- ".join(problems))
    old = {r["id"]: r for r in items(kind, project_id, user)}
    keep_ids = {p["id"] for p in payload if "id" in p}
    stamp = {"updated_at": _now(), "updated_by": _email(user)}
    gone = [i for i in old if i not in keep_ids]
    # Refs must stay unique at every step: first delete, then park changed refs, then write.
    if gone:
        _call("DELETE", table, {"id": f"in.({','.join(str(i) for i in gone)})"})
    changed = [p for p in payload if "id" in p and p["id"] in old and _differs(p, old[p["id"]])]
    moving = [p for p in changed if p["ref"] != old[p["id"]]["ref"]]
    for p in moving:
        _call("PATCH", table, {"id": f"eq.{p['id']}"}, json={"ref": f"@tmp{p['id']}"})
    for p in changed:
        body = {k: v for k, v in p.items() if k != "id"}
        _call("PATCH", table, {"id": f"eq.{p['id']}"}, json={**body, **stamp})
    new = [{**{k: v for k, v in p.items() if k != "id"}, "project_id": project_id, **stamp}
           for p in payload if "id" not in p or p["id"] not in old]
    if new:
        _call("POST", table, json=new)
    _touch(project_id)
    return {"added": len(new), "changed": len(changed), "deleted": len(gone)}


def _differs(new: dict, old: dict) -> bool:
    for k in ITEM_FIELDS:
        a, b = new.get(k), old.get(k)
        if k in ("target_value", "achieved_value"):
            a = None if a is None else float(a)
            b = None if b is None else float(b)
        if (a if a not in ("",) else None) != (b if b not in ("",) else None):
            return True
    return False


def _touch(project_id: str):
    _call("PATCH", "KPI_projects", {"id": f"eq.{project_id}"}, json={"updated_at": _now()})


# ------------------------------------------------------------------------------------------------ reminders
def projects_running() -> list[dict]:
    return _call("GET", "KPI_projects", {"status": "eq.project", "select": "*"})


def claim_reminder(kind: str, item_id: int, deadline: dt.date, sent_to: str) -> bool:
    """Record that a reminder is being sent. False if one was already sent for this item and deadline,
    so two senders running at once never send the same reminder twice."""
    try:
        _call("POST", "KPI_reminders", json={"item_kind": kind, "item_id": item_id,
                                             "deadline": deadline.isoformat(), "sent_to": sent_to})
        return True
    except KpiError as e:
        if e.code == "23505":               # already sent
            return False
        raise


def release_reminder(kind: str, item_id: int, deadline: dt.date) -> None:
    _call("DELETE", "KPI_reminders", {"item_kind": f"eq.{kind}", "item_id": f"eq.{item_id}",
                                      "deadline": f"eq.{deadline.isoformat()}"})


def reminders_sent(ids_by_kind: dict) -> set:
    """{(kind, item_id, deadline_iso)} already sent, for the given item ids."""
    out = set()
    for kind, ids in ids_by_kind.items():
        if not ids:
            continue
        for r in _call("GET", "KPI_reminders", {"item_kind": f"eq.{kind}",
                                                "item_id": f"in.({','.join(str(i) for i in ids)})",
                                                "select": "item_kind,item_id,deadline"}):
            out.add((r["item_kind"], r["item_id"], r["deadline"]))
    return out


def recent_reminders(limit: int = 50) -> list[dict]:
    return _call("GET", "KPI_reminders", {"select": "*", "order": "sent_at.desc", "limit": str(limit)})
