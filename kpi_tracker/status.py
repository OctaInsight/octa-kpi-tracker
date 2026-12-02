"""Deadlines and traffic-light colours of KPIs, deliverables and milestones.

The same rules are in the database (functions "KPI_deadline" and "KPI_status") for the project websites.
Keep both in step; tests/test_status.py checks the cases.

    achieved  green   achieved so far >= target
    overdue   red     the deadline has passed and the target is not reached
    due_soon  amber   the reminder window has started (default 2 weeks before the deadline)
    on_track  blue    a project item whose deadline is still ahead
    planned   grey    a proposal, or no deadline set yet
"""
from __future__ import annotations

import calendar
import datetime as dt
import math

STATUS = {
    #            label            emoji  colour     light background
    "achieved": ("Achieved",      "🟢", "#1d8a4a", "#e7f5ec"),
    "overdue":  ("Overdue",       "🔴", "#c62828", "#fdecea"),
    "due_soon": ("Due soon",      "🟠", "#b26a00", "#fff4e0"),
    "on_track": ("On the way",    "🔵", "#2a78d6", "#e9f1fc"),
    "planned":  ("Planned",       "⚪", "#77756f", "#f1f0ed"),
}
ORDER = ["overdue", "due_soon", "on_track", "planned", "achieved"]
DEFAULT_WEEKS = 2


def _num(v):
    """A number, or None for empty cells (None, NaN, '')."""
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def _date(v):
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        if isinstance(v, float) and math.isnan(v):
            return None
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def add_months(d: dt.date, months: int) -> dt.date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def deadline(start_date, due_month, due_date) -> dt.date | None:
    """The exact date if one is set, otherwise the last day of project month `due_month`
    (month 1 starts on the start date, so M12 of a project starting 1 June 2025 ends on 31 May 2026)."""
    d = _date(due_date)
    if d:
        return d
    s, m = _date(start_date), _num(due_month)
    if s is None or m is None:
        return None
    return add_months(s, int(m)) - dt.timedelta(days=1)


def item_status(project_status: str, target, achieved, due: dt.date | None, weeks, today: dt.date) -> str:
    t, a = _num(target), _num(achieved) or 0.0
    if t is not None and t > 0 and a >= t:
        return "achieved"
    if project_status != "project" or due is None:
        return "planned"
    if today > due:
        return "overdue"
    w = _num(weeks)
    w = int(w) if w else DEFAULT_WEEKS
    if today >= due - dt.timedelta(days=7 * w):
        return "due_soon"
    return "on_track"


def enrich(items: list[dict], project: dict, today: dt.date | None = None) -> list[dict]:
    """Add `deadline` and `status` to each item (new dicts)."""
    today = today or dt.date.today()
    out = []
    for it in items:
        d = deadline(project.get("start_date"), it.get("due_month"), it.get("due_date"))
        out.append({**it, "deadline": d,
                    "status": item_status(project.get("status", "proposal"), it.get("target_value"),
                                          it.get("achieved_value"), d, it.get("reminder_weeks"), today)})
    return out


def counts(items: list[dict]) -> dict:
    c = {k: 0 for k in STATUS}
    for it in items:
        c[it["status"]] = c.get(it["status"], 0) + 1
    return c


def progress(target, achieved) -> float | None:
    """Share of the target reached, 0..1 (None when there is no target)."""
    t, a = _num(target), _num(achieved) or 0.0
    if not t or t <= 0:
        return None
    return max(0.0, min(1.0, a / t))
