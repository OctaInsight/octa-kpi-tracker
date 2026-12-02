-- Run once in the Octa_projects database (done on 2 Dec 2026): the KPI Tracker in the Octa app catalogue,
-- and access for octainsight@gmail.com (an Octa admin). Update url and status when the app is deployed:
--   update "User_apps" set url = 'https://<address>/', status = 'live' where id = 'octa_kpi_tracker';
insert into "User_apps"(id, family, name, description, icon, url, status, access_mode, group_label, sort_order)
values ('octa_kpi_tracker', 'cloudearthi', 'KPI Tracker',
        'KPIs, deliverables and milestones of proposals and projects, with dashboards and deadline reminders',
        '🎯', '', 'construction', 'approval', 'Project Management', 85)
on conflict (id) do nothing;
insert into "User_app_access"(user_id, app_id, status)
select id, 'octa_kpi_tracker', 'granted' from "User_accounts" where lower(email) = 'octainsight@gmail.com'
on conflict (user_id, app_id) do update set status = 'granted', updated_at = now();
