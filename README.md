# 🎯 KPI Tracker (Octa Suite)

KPIs, deliverables and milestones of proposals and projects, with a coloured dashboard, a public KPI page for each
project website, and automatic deadline reminders.

## What it does

- **Log in** with the shared Octa account: the same login, registration and password reset as MOOC Studio and
  IgneoSuite (the `octa_auth` folder is copied unchanged from MOOC Studio). Users stay in **Octa_projects**.
- **Projects and proposals**: create a proposal or a project, and turn a proposal into a project when it is funded
  (everything is kept; month numbers become dates from the start date).
- **Three collapsible tables** per project: Deliverables, Milestones and KPIs. Edit them like a spreadsheet, add and
  remove rows, then Save. Every row has: @ code, name, description, target, achieved so far, month (or exact date),
  responsible partner and email, reminder (weeks before the deadline) and a comment. KPIs also have a unit.
- **Colours**: 🔴 overdue (deadline passed, target not reached) · 🟠 due soon (inside the reminder window) ·
  🔵 on the way · 🟢 achieved · ⚪ planned (proposals, or no deadline yet).
- **Dashboard** per project with the same colours, progress bars and a "needs attention" filter.
- **Access per project**: the creator is *manager*; managers add people by their Octa email as manager, editor or
  viewer (dashboard only). Octa admins (role `admin` in Octa_projects, e.g. octainsight@gmail.com) see every project.
- **Reminders**: every morning, each deliverable, milestone or KPI of a running project that enters its reminder
  window (2 weeks by default) and is not achieved gets one email, to the responsible email and to the coordinator.
- **Website page** `xxxxx.cloudearthi.com/KPI/`: mirrors the dashboard, live from the database, only for projects
  whose "Show on the website" switch is on; never shows emails or comments.

## Data (Supabase project Data_and_Future)

| Table | Contents |
|---|---|
| `KPI_projects` | name, acronym, status (`proposal`/`project`), start date, duration, coordinator name and email, website name and switch |
| `KPI_members` | who may open a project (email) and their role |
| `KPI_kpis`, `KPI_deliverables`, `KPI_milestones` | the rows (same structure) |
| `KPI_reminders` | reminders already sent (one per item and deadline) |

Row level security is on with no policies, so the publishable key cannot read these tables. The app uses the
database's secret key from its Streamlit secrets, and checks access per project in `kpi_tracker/db.py`. Websites call
the function `KPI_public_dashboard(slug)`. Schema: `supabase/migrations/20261202_kpi_tracker.sql`.

The app is registered in the Octa catalogue (Octa_projects, `User_apps`) as `octa_kpi_tracker`.

## Set up

1. **Streamlit Community Cloud** → New app → this repository, main file `app.py`.
2. **Secrets**: copy `.streamlit/secrets.example.toml`; take `[octa_users]` and `[email]` from MOOC Studio's
   secrets; `[kpi_db] service_key` is Data_and_Future → Project Settings → API Keys → secret key.
   Set `[kpi_app] url` to the app's address.
3. Tell Claude the address, so the catalogue entry gets the URL and status `live`.
4. **Reminders**: GitHub → this repository → Settings → Secrets and variables → Actions → New repository secret
   `STREAMLIT_SECRETS` = the whole secrets text from step 2. The job `.github/workflows/reminders.yml` runs every
   morning (and can be started by hand, also as a dry run). Admins can also send today's reminders from the app.
5. **Website page**: in the KPI Tracker, open the project → Project details → switch on "Show on the website" and
   give the website name (e.g. `watershield`). Then either upload `website/KPI/index.html` to the site as
   `/KPI/index.html`, or paste `website/kpi-embed.html` into a WordPress page (Divi Code module) to keep the site's
   menu and footer. Change the `--okpi-*` colours to the site's palette. After editing `kpi-embed.html`, run
   `python tools/build_website.py`.

## Use inside another Octa app (e.g. the proposal writing app)

Copy `kpi_tracker/` and `octa_auth/` into that app and add the `[kpi_db]` secrets.

```python
from kpi_tracker import db, ui, refs

projects = db.list_projects(user)                         # what this user may open
ui.render_project(project_id, user, view="edit", key="kpi_embed")
new_id = ui.new_project_form(user, key="kpi_embed")
refs.fill("We will train @KPI3.value @KPI3.unit by month @KPI3.month (see @D2.1).", project_id, user)
```

**@ codes**: each row has a code unique in its project (`@KPI3`, `@D2.1`, `@MS4`; filled in if left empty).
`@KPI3` gives a short summary; add `.name`, `.description`, `.value` (target), `.achieved`, `.unit`, `.month`,
`.deadline`, `.partner` or `.status` for one field. `refs.catalogue(project_id)` lists every code.

## Tests

```bash
pip install -r requirements.txt pytest
python -m pytest -q
```

The tests use an in-memory stand-in for the database (`tests/fake_db.py`) and click through the pages with
Streamlit's AppTest. The status rules are also in the database (`KPI_deadline`, `KPI_status`); keep both in step.

© 2026 Octa Insight · Produced by Octa Systems
