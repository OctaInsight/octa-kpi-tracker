"""Deadline reminders for KPIs, deliverables and milestones of running projects.

An item gets one reminder email when its reminder window opens (`reminder_weeks` before the deadline,
2 weeks by default) and it is not achieved yet. It goes to the responsible person and to the project
coordinator. Empty or 0 weeks = no reminder for that row. Proposals get no reminders.

If a deadline changes, the item can be reminded again for the new date. The log is KPI_reminders.
Emails go through octa_auth.mail (Resend, like the other Octa apps).
"""
from __future__ import annotations

import datetime as dt
import html

from . import db, status

APP_URL_DEFAULT = "https://octa-kpi-tracker.streamlit.app/"


def app_url() -> str:
    try:
        import streamlit as st
        return str(st.secrets.get("kpi_app", {}).get("url", "") or APP_URL_DEFAULT)
    except Exception:
        return APP_URL_DEFAULT


def due(today: dt.date | None = None) -> list[dict]:
    """Reminders that should go out today and have not been sent yet."""
    today = today or dt.date.today()
    out = []
    for p in db.projects_running():
        rows = []
        for kind in db.KINDS:
            for it in status.enrich(db.items(kind, p["id"], None), p, today):
                rows.append((kind, it))
        sent = db.reminders_sent({k: [it["id"] for kk, it in rows if kk == k] for k in db.KINDS})
        for kind, it in rows:
            weeks = status._num(it.get("reminder_weeks"))
            d = it["deadline"]
            if not weeks or d is None or it["status"] == "achieved":
                continue
            if not (d - dt.timedelta(days=7 * int(weeks)) <= today <= d):
                continue
            if (kind, it["id"], d.isoformat()) in sent:
                continue
            to = []
            for e in (it.get("responsible_email"), p.get("coordinator_email")):
                e = (e or "").strip().lower()
                if e and db.EMAIL_RE.match(e) and e not in to:
                    to.append(e)
            if to:
                out.append({"project": p, "kind": kind, "item": it, "to": to})
    return out


def _fmt_date(d: dt.date) -> str:
    return f"{d.day} {d.strftime('%B %Y')}"


def compose(r: dict, today: dt.date) -> tuple[str, list[str]]:
    p, it, kind = r["project"], r["item"], r["kind"]
    word = db.KINDS[kind][2]
    proj = p.get("acronym") or p["name"]
    days = (it["deadline"] - today).days
    when = "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"
    e = lambda s: html.escape(str(s), quote=False)  # noqa: E731
    paras = [
        "Dear colleague,",
        f"this is a friendly reminder from the {e(proj)} KPI Tracker: the {word} "
        f"<b>{e(it['ref'][1:])} – {e(it['name'])}</b> is due {when}, on <b>{_fmt_date(it['deadline'])}</b>"
        + (f" (project month {it['due_month']})" if it.get("due_month") else "") + ".",
    ]
    if it.get("description"):
        paras.append(f"<i>{e(it['description'])}</i>")
    if kind == "kpi" and status._num(it.get("target_value")) is not None:
        unit = f" {e(it['unit'])}" if it.get("unit") else ""
        paras.append(f"Target: <b>{_n(it['target_value'])}{unit}</b>. Achieved so far: "
                     f"<b>{_n(it.get('achieved_value'))}{unit}</b>.")
    who = it.get("responsible_partner") or it.get("responsible_email") or ""
    if who:
        paras.append(f"Responsible: {e(who)}." + (f" Project coordinator: {e(p['coordinator_name'])}."
                                                  if p.get("coordinator_name") else ""))
    paras.append("When it is done, please update “achieved so far” in the KPI Tracker so the project dashboard "
                 "and website show it.")
    subject = f"Reminder: {it['ref'][1:]} {it['name']} is due {_fmt_date(it['deadline'])} ({proj})"
    return subject, paras


def _n(v) -> str:
    f = status._num(v) or 0
    return str(int(f)) if f == int(f) else f"{f:g}"


def run(dry_run: bool = False, today: dt.date | None = None, send=None) -> dict:
    """Send today's reminders. Returns {'due': n, 'sent': [...], 'failed': [...]}.
    `send(to, subject, paragraphs, button)` defaults to octa_auth.mail.send."""
    today = today or dt.date.today()
    if send is None:
        from octa_auth import mail
        if not dry_run and not mail.enabled():
            return {"due": 0, "sent": [], "failed": [], "error": "Email is not set up: " + mail.diagnose()}
        send = mail.send
    todo = due(today)
    result = {"due": len(todo), "sent": [], "failed": [], "planned": []}
    for r in todo:
        it, kind = r["item"], r["kind"]
        label = f"{r['project'].get('acronym') or r['project']['name']} {it['ref']} → {', '.join(r['to'])}"
        if dry_run:
            result["planned"].append(label)
            continue
        if not db.claim_reminder(kind, it["id"], it["deadline"], ", ".join(r["to"])):
            continue                                  # another sender got there first
        subject, paras = compose(r, today)
        ok, errors = [], []
        for addr in r["to"]:
            try:
                send(addr, subject, paras, button=("Open the KPI Tracker", app_url()))
                ok.append(addr)
            except Exception as ex:  # noqa: BLE001 - report it
                errors.append(f"{addr}: {ex}")
        if ok:
            result["sent"].append(label + (f" (not sent to {'; '.join(errors)})" if errors else ""))
        else:                                         # nobody got it: try again on the next run
            db.release_reminder(kind, it["id"], it["deadline"])
            result["failed"].append(f"{label}: {'; '.join(errors)}")
    return result
