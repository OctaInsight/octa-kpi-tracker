"""In-memory stand-in for the Supabase REST calls kpi_tracker.db makes (only the parts it uses).

Mirrors the database rules that matter: unique @ codes per project, unique website names, one membership per
email, one reminder per item and deadline, and deleting a project deletes its rows.
"""
from __future__ import annotations

import copy
import datetime as dt
import itertools
import re
import uuid

from kpi_tracker import db

ITEM_TABLES = ("KPI_kpis", "KPI_deliverables", "KPI_milestones")
UNIQUE = {"KPI_projects": [("public_slug",)], "KPI_members": [("project_id", "email")],
          "KPI_reminders": [("item_kind", "item_id", "deadline")],
          **{t: [("project_id", "ref")] for t in ITEM_TABLES}}
DEFAULTS = {"KPI_projects": dict(acronym="", status="proposal", start_date=None, duration_months=None,
                                 coordinator_name="", coordinator_email="", public_slug=None, public_page=False,
                                 created_by="", became_project_at=None),
            "KPI_members": dict(role="editor", added_by=""),
            "KPI_reminders": dict(sent_to=""),
            **{t: dict(description="", unit="", target_value=None, achieved_value=0, due_month=None, due_date=None,
                       responsible_partner="", responsible_email="", reminder_weeks=2, comment="", sort_order=0,
                       updated_by="") for t in ITEM_TABLES}}


class FakeDB:
    def __init__(self):
        self.t = {k: [] for k in UNIQUE}
        self.ids = itertools.count(1)
        self.calls = []

    # ---------------------------------------------------------------- filters
    @staticmethod
    def _match(row, params):
        for k, v in (params or {}).items():
            if k in ("select", "order", "limit"):
                continue
            op, _, val = v.partition(".")
            cell = row.get(k)
            cell_s = "" if cell is None else str(cell)
            if op == "eq" and cell_s != val:
                return False
            if op == "in" and cell_s not in val.strip("()").split(","):
                return False
        return True

    def _select(self, table, rows, sel):
        out = []
        for r in rows:
            r = copy.deepcopy(r)
            m = re.match(r"^(.*?),?KPI_projects\(\*\)$", sel or "")
            if m:
                p = next((x for x in self.t["KPI_projects"] if x["id"] == r["project_id"]), None)
                keep = [c for c in m.group(1).split(",") if c]
                r = {c: r[c] for c in keep}
                r["KPI_projects"] = copy.deepcopy(p)
            elif sel and sel != "*":
                r = {c: r.get(c) for c in sel.split(",")}
            out.append(r)
        return out

    @staticmethod
    def _order(rows, order):
        for part in reversed((order or "").split(",")):
            if not part:
                continue
            col, _, d = part.partition(".")
            rows.sort(key=lambda r: (r.get(col) is None, r.get(col) if r.get(col) is not None else 0),
                      reverse=(d == "desc"))
        return rows

    def _unique_ok(self, table, row, ignore=None):
        for cols in UNIQUE[table]:
            if any(row.get(c) is None for c in cols):
                continue
            for other in self.t[table]:
                if other is ignore:
                    continue
                if all(str(other.get(c)) == str(row.get(c)) for c in cols):
                    return cols, other
        return None, None

    def _dup(self, table, cols):
        raise db.KpiError("Another project already uses this website name." if cols == ("public_slug",) else
                          "Two rows have the same @ reference. Each @ reference must be unique within the project.",
                          "23505")

    # ---------------------------------------------------------------- the call
    def __call__(self, method, path, params=None, json=None, prefer=None):
        self.calls.append((method, path, params, json))
        table = path
        rows = self.t[table]
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        if method == "GET":
            got = [r for r in rows if self._match(r, params)]
            got = self._order(got, (params or {}).get("order"))
            if (params or {}).get("limit"):
                got = got[:int(params["limit"])]
            return self._select(table, got, (params or {}).get("select"))
        if method == "POST":
            new = json if isinstance(json, list) else [json]
            made = []
            for n in new:
                row = {**DEFAULTS[table], **copy.deepcopy(n)}
                if table == "KPI_projects":
                    row.setdefault("id", str(uuid.uuid4()))
                elif table != "KPI_members":
                    row["id"] = next(self.ids)
                row.setdefault("created_at", now)
                row.setdefault("updated_at", now)
                row.setdefault("added_at", now)
                row.setdefault("sent_at", now)
                cols, other = self._unique_ok(table, row)
                if cols:
                    if prefer and "merge-duplicates" in prefer:
                        other.update(n)
                        made.append(other)
                        continue
                    self._dup(table, cols)
                self._check(table, row)
                rows.append(row)
                made.append(row)
            return copy.deepcopy(made) if prefer and "representation" in prefer else None
        if method == "PATCH":
            out = []
            for r in [r for r in rows if self._match(r, params)]:
                trial = {**r, **copy.deepcopy(json)}
                cols, _ = self._unique_ok(table, trial, ignore=r)
                if cols:
                    self._dup(table, cols)
                self._check(table, trial)
                r.update(copy.deepcopy(json))
                out.append(copy.deepcopy(r))
            return out if prefer and "representation" in prefer else None
        if method == "DELETE":
            gone = [r for r in rows if self._match(r, params)]
            self.t[table] = [r for r in rows if r not in gone]
            if table == "KPI_projects":
                ids = {r["id"] for r in gone}
                for t in ("KPI_members",) + ITEM_TABLES:
                    self.t[t] = [r for r in self.t[t] if r["project_id"] not in ids]
            return None
        raise AssertionError(method)

    @staticmethod
    def _check(table, row):
        if table in ITEM_TABLES and not re.match(r"^@[A-Za-z0-9._-]{1,30}$", row["ref"]):
            raise db.KpiError(f"A value is not allowed (ref {row['ref']}).", "23514")
        if table == "KPI_projects" and row.get("public_slug") and \
                not re.match(r"^[a-z0-9][a-z0-9-]{1,40}$", row["public_slug"]):
            raise db.KpiError("A value is not allowed (slug).", "23514")


def install(monkeypatch=None) -> FakeDB:
    fake = FakeDB()
    if monkeypatch is not None:
        monkeypatch.setattr(db, "_call", fake)
        monkeypatch.setattr(db, "enabled", lambda: True)
    else:
        db._call = fake
        db.enabled = lambda: True
    return fake
