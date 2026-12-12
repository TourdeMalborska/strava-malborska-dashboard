-- Migration 014: athlete login (sessions) + read functions for the /me page
--
-- Context
--   Athletes sign in with the provider they already connected (Strava, COROS,
--   Wahoo, Hammerhead). The OAuth callback proves who they are; the app then
--   keeps a server-side session in an HttpOnly cookie. The /me page shows their
--   own rides (Individual tab) and, if they belong to a family, the Family tab.
--
-- What it does
--   1. athlete_sessions: one row per login. Only a SHA-256 hash of the cookie
--      token is stored, so a database leak does not leak usable sessions.
--      Deleted automatically with the athlete (data deletion).
--   2. athlete_month_stats(athlete): this month's activity count, cycling km
--      and hours for ONE athlete, using exactly the same rule as the
--      dashboard_athletes view (live activities + rolled-up monthly totals,
--      public.is_outdoor_cycling(), Europe/Warsaw month).
--   3. athlete_recent_activities(athlete, limit): the athlete's latest rides
--      with a `counted` flag (does it count toward the ranking).
--
-- Safety
--   Adds objects only; nothing existing is changed. The sessions table is
--   service-role only and NOT backed up (ephemeral). The functions are callable
--   by the service role only.
--
-- Run in the Supabase SQL editor. Idempotent.

-- 1. athlete_sessions ----------------------------------------------------------
create table if not exists public.athlete_sessions (
    token_hash  text primary key,
    athlete_id  uuid not null references public.athletes (athlete_id) on delete cascade,
    created_at  timestamptz not null default now(),
    expires_at  timestamptz not null default (now() + interval '14 days')
);

create index if not exists athlete_sessions_athlete_id_idx
    on public.athlete_sessions (athlete_id);

alter table public.athlete_sessions enable row level security;
alter table public.athlete_sessions force row level security;
revoke all on public.athlete_sessions from anon, authenticated;

-- 2. athlete_month_stats -------------------------------------------------------
create or replace function public.athlete_month_stats(p_athlete_id uuid)
returns jsonb
language sql
stable
as $$
    with bounds as (
        select (date_trunc('month', (now() at time zone 'Europe/Warsaw')))::date as m_start
    ),
    live as (
        select count(*)::numeric as n,
               coalesce(sum(case when public.is_outdoor_cycling(a.sport_type)
                                 then a.distance else 0 end), 0)::numeric as dist_m,
               coalesce(sum(case when public.is_outdoor_cycling(a.sport_type)
                                 then a.moving_time else 0 end), 0)::numeric as secs
        from public.activities a, bounds b
        where a.athlete_id = p_athlete_id
          and a.activity_date >= b.m_start
          and a.activity_date <  (b.m_start + interval '1 month')::date
    ),
    rolled as (
        select coalesce(sum(t.activity_count), 0)::numeric as n,
               coalesce(sum(t.cycling_distance_m), 0)::numeric as dist_m,
               coalesce(sum(t.cycling_moving_time_s), 0)::numeric as secs
        from public.athlete_monthly_totals t, bounds b
        where t.athlete_id = p_athlete_id
          and t.month = b.m_start
    )
    select jsonb_build_object(
        'activity_count', (live.n + rolled.n)::bigint,
        'cycling_km',     round((live.dist_m + rolled.dist_m) / 1000.0, 1),
        'cycling_hours',  round((live.secs + rolled.secs) / 3600.0, 1)
    )
    from live, rolled
$$;

-- 3. athlete_recent_activities -------------------------------------------------
create or replace function public.athlete_recent_activities(
    p_athlete_id uuid,
    p_limit integer default 60
) returns jsonb
language sql
stable
as $$
    select coalesce(jsonb_agg(to_jsonb(r) order by r.activity_date desc, r.activity_id desc), '[]'::jsonb)
    from (
        select a.activity_id,
               a.activity_date,
               a.source,
               a.sport_type,
               a.activity_name,
               a.distance,
               a.moving_time,
               a.manual,
               public.is_outdoor_cycling(a.sport_type) as counted
        from public.activities a
        where a.athlete_id = p_athlete_id
        order by a.activity_date desc, a.activity_id desc
        limit least(greatest(p_limit, 1), 200)
    ) r
$$;

revoke all on function public.athlete_month_stats(uuid) from public, anon, authenticated;
grant execute on function public.athlete_month_stats(uuid) to service_role;
revoke all on function public.athlete_recent_activities(uuid, integer) from public, anon, authenticated;
grant execute on function public.athlete_recent_activities(uuid, integer) to service_role;

-- Verify (run after; replace the uuid with a real athlete_id):
--   select table_name from information_schema.tables
--   where table_schema = 'public' and table_name = 'athlete_sessions';              -- 1 row
--   select public.athlete_month_stats('00000000-0000-0000-0000-000000000000');      -- {"activity_count": 0, ...}
--   select public.athlete_recent_activities('00000000-0000-0000-0000-000000000000'); -- []
