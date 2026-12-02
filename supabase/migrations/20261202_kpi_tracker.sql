-- KPI Tracker (Octa Suite): tables in the Data_and_Future database.
-- Users and passwords stay in Octa_projects; here people are known by their Octa account email.
--
-- Access:
--   * Row level security is on and there are no policies: the publishable (anon) key cannot read or change
--     these tables. The Streamlit app uses the project's secret (service) key, kept in its Streamlit secrets,
--     and checks in Python who may see or change which project.
--   * Project websites (xxxxx.cloudearthi.com/KPI/) call public."KPI_public_dashboard"(slug) with the
--     publishable key. It answers only for projects whose public page is switched on, and never returns emails,
--     comments or reminder settings.

create table if not exists public."KPI_projects" (
    id               uuid primary key default gen_random_uuid(),
    name             text not null,
    acronym          text not null default '',
    status           text not null default 'proposal' check (status in ('proposal', 'project')),
    start_date       date,                       -- needed to turn "month 12" into a date
    duration_months  int check (duration_months between 1 and 120),
    coordinator_name  text not null default '',
    coordinator_email text not null default '',  -- gets a copy of every reminder
    public_slug      text unique check (public_slug ~ '^[a-z0-9][a-z0-9-]{1,40}$'),
    public_page      boolean not null default false,
    created_by       text not null default '',   -- Octa account email
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now(),
    became_project_at timestamptz
);
comment on table public."KPI_projects" is
    'KPI Tracker: one row per proposal or project. status proposal -> project when funded.';

create table if not exists public."KPI_members" (
    project_id uuid not null references public."KPI_projects"(id) on delete cascade,
    email      text not null check (email = lower(email) and email like '%@%'),
    role       text not null default 'editor' check (role in ('manager', 'editor', 'viewer')),
    added_by   text not null default '',
    added_at   timestamptz not null default now(),
    primary key (project_id, email)
);
comment on table public."KPI_members" is
    'KPI Tracker: who may open a project (Octa account email). manager = edit + people, editor = edit, viewer = dashboard only. Octa admins see every project.';
create index if not exists "KPI_members_email_idx" on public."KPI_members"(email);

-- KPIs, deliverables and milestones share one structure.
do $$
declare t text;
begin
  foreach t in array array['KPI_kpis', 'KPI_deliverables', 'KPI_milestones'] loop
    execute format($f$
      create table if not exists public.%1$I (
          id                 bigint generated always as identity primary key,
          project_id         uuid not null references public."KPI_projects"(id) on delete cascade,
          ref                text not null check (ref ~ '^@[A-Za-z0-9._-]{1,30}$'),  -- e.g. @KPI3, @D2.1, @MS4
          name               text not null,
          description        text not null default '',
          unit               text not null default '',
          target_value       numeric,              -- the value we promise
          achieved_value     numeric not null default 0,  -- achieved so far
          due_month          int check (due_month between 1 and 120),  -- project month (M12)
          due_date           date,                 -- optional exact date; wins over due_month
          responsible_partner text not null default '',
          responsible_email  text not null default '',
          reminder_weeks     int default 2 check (reminder_weeks between 0 and 26),  -- 0/empty = no reminder
          comment            text not null default '',
          sort_order         int not null default 0,
          created_at         timestamptz not null default now(),
          updated_at         timestamptz not null default now(),
          updated_by         text not null default '',
          unique (project_id, ref)
      )$f$, t);
    execute format('create index if not exists %I on public.%I(project_id)', t || '_project_idx', t);
    execute format('alter table public.%I enable row level security', t);
  end loop;
end $$;

comment on table public."KPI_kpis" is 'KPI Tracker: key performance indicators of a proposal or project.';
comment on table public."KPI_deliverables" is 'KPI Tracker: deliverables (same structure as KPI_kpis).';
comment on table public."KPI_milestones" is 'KPI Tracker: milestones (same structure as KPI_kpis).';

create table if not exists public."KPI_reminders" (
    id         bigint generated always as identity primary key,
    item_kind  text not null check (item_kind in ('kpi', 'deliverable', 'milestone')),
    item_id    bigint not null,
    deadline   date not null,
    sent_to    text not null default '',
    sent_at    timestamptz not null default now(),
    unique (item_kind, item_id, deadline)       -- one reminder per item and deadline
);
comment on table public."KPI_reminders" is
    'KPI Tracker: reminder emails already sent (a new reminder goes out if the deadline changes).';

alter table public."KPI_projects"  enable row level security;
alter table public."KPI_members"   enable row level security;
alter table public."KPI_reminders" enable row level security;

-- ------------------------------------------------------------------------------------------ status rules
-- The same rules live in kpi_tracker/status.py (app) — keep them in step.
create or replace function public."KPI_deadline"(p_start date, p_month int, p_date date)
returns date language sql immutable set search_path = '' as $$
  select coalesce(p_date,
                  case when p_start is not null and p_month is not null
                       then (p_start + make_interval(months => p_month) - interval '1 day')::date end)
$$;

create or replace function public."KPI_status"(p_project_status text, p_target numeric, p_achieved numeric,
                                               p_deadline date, p_weeks int, p_today date)
returns text language sql immutable set search_path = '' as $$
  select case
    when p_target is not null and p_target > 0 and coalesce(p_achieved, 0) >= p_target then 'achieved'
    when p_project_status <> 'project' or p_deadline is null then 'planned'
    when p_today > p_deadline then 'overdue'
    when p_today >= p_deadline - 7 * coalesce(nullif(p_weeks, 0), 2) then 'due_soon'
    else 'on_track'
  end
$$;

-- ------------------------------------------------------------------------------------------ public page
create or replace function public."KPI_public_dashboard"(p_slug text)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare p public."KPI_projects";
        today date := (now() at time zone 'Europe/Oslo')::date;
        out jsonb;
begin
  select * into p from public."KPI_projects" where public_slug = lower(trim(p_slug)) and public_page;
  if p.id is null then
    return jsonb_build_object('ok', false, 'error', 'No public KPI page for this project.');
  end if;
  out := jsonb_build_object('ok', true, 'today', today,
    'project', jsonb_build_object('name', p.name, 'acronym', p.acronym, 'status', p.status,
                                  'start_date', p.start_date, 'duration_months', p.duration_months,
                                  'coordinator', p.coordinator_name,
                                  'updated_at', greatest(p.updated_at,
                                     (select max(updated_at) from public."KPI_kpis" where project_id = p.id),
                                     (select max(updated_at) from public."KPI_deliverables" where project_id = p.id),
                                     (select max(updated_at) from public."KPI_milestones" where project_id = p.id))));
  out := out
    || jsonb_build_object('kpis', coalesce((select jsonb_agg(x order by x.sort_order, x.id) from (
         select i.id, i.sort_order, i.ref, i.name, i.description, i.unit, i.target_value, i.achieved_value,
                i.due_month, public."KPI_deadline"(p.start_date, i.due_month, i.due_date) as deadline,
                i.responsible_partner,
                public."KPI_status"(p.status, i.target_value, i.achieved_value,
                   public."KPI_deadline"(p.start_date, i.due_month, i.due_date), i.reminder_weeks, today) as status
         from public."KPI_kpis" i where i.project_id = p.id) x), '[]'::jsonb))
    || jsonb_build_object('deliverables', coalesce((select jsonb_agg(x order by x.sort_order, x.id) from (
         select i.id, i.sort_order, i.ref, i.name, i.description, i.unit, i.target_value, i.achieved_value,
                i.due_month, public."KPI_deadline"(p.start_date, i.due_month, i.due_date) as deadline,
                i.responsible_partner,
                public."KPI_status"(p.status, i.target_value, i.achieved_value,
                   public."KPI_deadline"(p.start_date, i.due_month, i.due_date), i.reminder_weeks, today) as status
         from public."KPI_deliverables" i where i.project_id = p.id) x), '[]'::jsonb))
    || jsonb_build_object('milestones', coalesce((select jsonb_agg(x order by x.sort_order, x.id) from (
         select i.id, i.sort_order, i.ref, i.name, i.description, i.unit, i.target_value, i.achieved_value,
                i.due_month, public."KPI_deadline"(p.start_date, i.due_month, i.due_date) as deadline,
                i.responsible_partner,
                public."KPI_status"(p.status, i.target_value, i.achieved_value,
                   public."KPI_deadline"(p.start_date, i.due_month, i.due_date), i.reminder_weeks, today) as status
         from public."KPI_milestones" i where i.project_id = p.id) x), '[]'::jsonb));
  return out;
end $$;

revoke all on function public."KPI_public_dashboard"(text) from public;
grant execute on function public."KPI_public_dashboard"(text) to anon, authenticated, service_role;
grant execute on function public."KPI_deadline"(date, int, date) to anon, authenticated, service_role;
grant execute on function public."KPI_status"(text, numeric, numeric, date, int, date) to anon, authenticated, service_role;

-- Only the app (secret key = service_role) touches the tables; the website roles do not even see them.
revoke all on table public."KPI_projects", public."KPI_members", public."KPI_kpis", public."KPI_deliverables",
  public."KPI_milestones", public."KPI_reminders" from anon, authenticated;
grant all on table public."KPI_projects", public."KPI_members", public."KPI_kpis", public."KPI_deliverables",
  public."KPI_milestones", public."KPI_reminders" to service_role;
