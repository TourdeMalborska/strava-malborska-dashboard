-- Migration 013: family setup (parent creates a family with 1..8 members)
--
-- Context
--   After a parent authorizes a provider, the app offers to create a family:
--   a family name plus 1..8 members (first name, last name, class such as 5K).
--   Cancelling leaves the athlete as an individual with no family.
--
--   public.families and athletes.family_id already exist (created by hand, not
--   in an earlier migration; 0 rows when this was written). This migration
--   builds on them.
--
-- What it does
--   1. families.created_by: bigint (legacy Strava id) -> uuid REFERENCES
--      athletes(athlete_id) ON DELETE CASCADE, one family per creator. Deleting
--      an athlete therefore deletes their family and members (data deletion).
--   2. athletes.family_id FK -> ON DELETE SET NULL, so a family can be removed
--      without being blocked by athletes that point at it.
--   3. family_members: the people in a family (names + class of children, so
--      service-role only and backed up like the other personal-data tables).
--   4. family_setup_tokens: short-lived one-time tokens carried in a cookie
--      between the OAuth callback and the family form (not backed up).
--   5. create_family(): atomic function (family + members + athletes.family_id
--      in one transaction), callable by the service role only.
--
-- Safety
--   - Step 1 ABORTS if families contains any rows (it drops a column).
--   - Run this BEFORE deploying the app change, and BEFORE the updated backup
--     script (scripts/backup_supabase.sh now expects family_members).
--
-- Run in the Supabase SQL editor. Idempotent where possible.

-- 1. families.created_by --------------------------------------------------------
do $$
begin
    if exists (select 1 from public.families) then
        raise exception 'families is not empty; refusing to change created_by';
    end if;

    if exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'families'
          and column_name = 'created_by' and data_type <> 'uuid'
    ) then
        alter table public.families drop column created_by;
        alter table public.families
            add column created_by uuid not null
                references public.athletes (athlete_id) on delete cascade;
    end if;

    if not exists (
        select 1 from pg_constraint
        where conrelid = 'public.families'::regclass
          and conname = 'families_created_by_key'
    ) then
        alter table public.families
            add constraint families_created_by_key unique (created_by);
    end if;

    if not exists (
        select 1 from pg_constraint
        where conrelid = 'public.families'::regclass
          and conname = 'families_family_name_len'
    ) then
        alter table public.families
            add constraint families_family_name_len
            check (char_length(family_name) between 1 and 50);
    end if;
end $$;

revoke all on public.families from anon, authenticated;

-- 2. athletes.family_id: ON DELETE SET NULL ------------------------------------
do $$
declare
    con record;
begin
    for con in
        select conname from pg_constraint
        where conrelid = 'public.athletes'::regclass
          and contype = 'f'
          and confrelid = 'public.families'::regclass
    loop
        execute format('alter table public.athletes drop constraint %I', con.conname);
    end loop;

    alter table public.athletes
        add constraint athletes_family_id_fkey
        foreign key (family_id) references public.families (id) on delete set null;
end $$;

-- 3. family_members ------------------------------------------------------------
create table if not exists public.family_members (
    id          uuid primary key default gen_random_uuid(),
    family_id   uuid not null references public.families (id) on delete cascade,
    first_name  text not null check (char_length(first_name) between 1 and 50),
    last_name   text not null check (char_length(last_name)  between 1 and 50),
    class_name  text not null check (char_length(class_name) between 1 and 28),
    position    smallint not null default 0,
    created_at  timestamptz not null default now()
);

create index if not exists family_members_family_id_idx
    on public.family_members (family_id);

alter table public.family_members enable row level security;
revoke all on public.family_members from anon, authenticated;

grant select on public.family_members to malborska_backup;
do $$
begin
    if not exists (
        select 1 from pg_policies
        where schemaname = 'public' and tablename = 'family_members'
          and policyname = 'malborska_backup_family_members_select'
    ) then
        create policy malborska_backup_family_members_select
            on public.family_members
            for select to malborska_backup using (true);
    end if;
end $$;

-- 4. family_setup_tokens (ephemeral, NOT backed up) ----------------------------
create table if not exists public.family_setup_tokens (
    token       text primary key,
    athlete_id  uuid not null references public.athletes (athlete_id) on delete cascade,
    provider    text not null,
    created_at  timestamptz not null default now(),
    expires_at  timestamptz not null default (now() + interval '30 minutes')
);

alter table public.family_setup_tokens enable row level security;
alter table public.family_setup_tokens force row level security;
revoke all on public.family_setup_tokens from anon, authenticated;

-- 5. create_family(): one transaction ------------------------------------------
create or replace function public.create_family(
    p_athlete_id  uuid,
    p_family_name text,
    p_family_code text,
    p_members     jsonb
) returns uuid
language plpgsql
as $$
declare
    v_family_id uuid;
    v_count     integer;
begin
    v_count := coalesce(jsonb_array_length(p_members), 0);
    if v_count < 1 or v_count > 8 then
        raise exception 'a family needs 1 to 8 members (got %)', v_count;
    end if;

    -- Lock the athlete row so two concurrent submits cannot both create a family.
    perform 1 from public.athletes
     where athlete_id = p_athlete_id and family_id is null
       for update;
    if not found then
        raise exception 'athlete not found or already has a family';
    end if;

    insert into public.families (family_name, family_code, created_by)
    values (p_family_name, p_family_code, p_athlete_id)
    returning id into v_family_id;

    insert into public.family_members (family_id, first_name, last_name, class_name, position)
    select v_family_id, m ->> 'first_name', m ->> 'last_name', m ->> 'class_name', (ord - 1)::smallint
    from jsonb_array_elements(p_members) with ordinality as t(m, ord);

    update public.athletes
       set family_id = v_family_id, updated_at = now()
     where athlete_id = p_athlete_id;

    return v_family_id;
end $$;

revoke all on function public.create_family(uuid, text, text, jsonb) from public, anon, authenticated;
grant execute on function public.create_family(uuid, text, text, jsonb) to service_role;

-- Verify (run after):
--   select table_name from information_schema.tables
--   where table_schema = 'public' and table_name in ('families','family_members','family_setup_tokens');   -- 3 rows
--   select data_type from information_schema.columns
--   where table_schema = 'public' and table_name = 'families' and column_name = 'created_by';               -- uuid
