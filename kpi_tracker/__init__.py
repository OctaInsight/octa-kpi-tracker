"""KPI Tracker (Octa Suite): KPIs, deliverables and milestones of proposals and projects.

Standalone app: app.py. To use it inside another Octa app (e.g. the proposal writing app), copy this folder and
octa_auth/ into that app, add the [kpi_db] secrets, and call:

    from kpi_tracker import ui, db, refs
    projects = db.list_projects(user)                       # what this user may open
    ui.render_project(project_id, user, view="edit", key="kpi_embed")
    ui.new_project_form(user, key="kpi_embed")              # returns the new id once created
    refs.fill("We will train @KPI3.value teachers.", project_id, user)
"""
__version__ = "1.0.0"
