"""@ references: call a KPI, deliverable or milestone by its @ code from other Octa apps (e.g. the writing app).

Every row has a code that starts with @ and is unique within its project: @KPI3, @D2.1, @MS4 ...
Add a field after a dot to get one value:

    @KPI3              -> "Number of trained teachers: 120 people (M24)"   (short summary)
    @KPI3.name         -> "Number of trained teachers"
    @KPI3.description  -> the description
    @KPI3.value        -> "120"            (the target; .target is the same)
    @KPI3.achieved     -> "45"
    @KPI3.unit         -> "people"
    @KPI3.month        -> "24"
    @KPI3.deadline     -> "2027-05-31"
    @KPI3.partner      -> "Octa Insight"

Usage in another app (same [kpi_db] secrets):

    from kpi_tracker import refs
    refs.lookup(project_id, "@KPI3")             # the row as a dict (None if unknown)
    refs.fill("We will train @KPI3.value teachers by M@KPI3.month.", project_id)
    refs.catalogue(project_id)                   # all codes, for an autocomplete list
"""
from __future__ import annotations

import re

from . import db, status

PATTERN = re.compile(r"@([A-Za-z0-9_-]+(?:\.\d+)*)(?:\.(name|description|value|target|achieved|unit|month|"
                     r"deadline|partner|status))?\b")
FIELDS = {"name": "name", "description": "description", "value": "target_value", "target": "target_value",
          "achieved": "achieved_value", "unit": "unit", "month": "due_month", "deadline": "deadline",
          "partner": "responsible_partner", "status": "status"}


def _num(v) -> str:
    f = status._num(v)
    if f is None:
        return ""
    return str(int(f)) if f == int(f) else f"{f:g}"


def catalogue(project_id: str, user: dict | None = None) -> list[dict]:
    """Every KPI, deliverable and milestone of the project with its kind, deadline and status."""
    proj = db._call("GET", "KPI_projects", {"id": f"eq.{project_id}", "select": "*"})
    if not proj:
        return []
    out = []
    for kind in db.KINDS:
        for it in status.enrich(db.items(kind, project_id, user), proj[0]):
            out.append({**it, "kind": kind})
    return out


def lookup(project_id: str, ref: str, user: dict | None = None) -> dict | None:
    ref = ref if ref.startswith("@") else "@" + ref
    return next((r for r in catalogue(project_id, user) if r["ref"].lower() == ref.lower()), None)


def value(row: dict, field: str | None) -> str:
    if field is None:
        target = _num(row.get("target_value"))
        unit = f" {row['unit']}" if row.get("unit") else ""
        month = f" (M{row['due_month']})" if row.get("due_month") else ""
        return f"{row['name']}" + (f": {target}{unit}" if target else "") + month
    v = row.get(FIELDS[field])
    if field in ("value", "target", "achieved", "month"):
        return _num(v)
    return "" if v is None else str(v)


def fill(text: str, project_id: str, user: dict | None = None, rows: list[dict] | None = None) -> str:
    """Replace every known @ code in `text`. Unknown codes are left as they are."""
    rows = rows if rows is not None else catalogue(project_id, user)
    by_ref = {r["ref"].lower(): r for r in rows}

    def sub(m):
        row = by_ref.get("@" + m.group(1).lower())
        return value(row, m.group(2)) if row else m.group(0)
    return PATTERN.sub(sub, text)
