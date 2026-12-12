-- Migration 012: drop the stale athletes.last_sync column
--
-- Why
--   Migration 002 moved sync state to athlete_providers.last_sync (one row per
--   athlete x provider) and copied the old athletes.last_sync values over. The
--   old column was never dropped. Nothing writes it any more, so it holds only
--   frozen pre-migration values for early athletes and NULL for everyone who
--   joined later (Garmin, Hammerhead, Wahoo), which is misleading.
--   The real value is athlete_providers.last_sync, updated on every sync.
--
-- Safety
--   - No application code reads or writes athletes.last_sync (checked: sync.py
--     and providers.py only touch athlete_providers.last_sync).
--   - No CASCADE on purpose: if any view still depends on the column, Postgres
--     refuses the DROP and nothing changes. The dashboard views (005, 009) do
--     not reference it.
--   - Anything outside the repo that selects athletes.last_sync directly (a
--     Looker field, a saved query) will break; point it at
--     athlete_providers.last_sync instead.
--   - The column is recoverable from the nightly backups if ever needed.
--
-- Run in the Supabase SQL editor. Idempotent.

alter table public.athletes drop column if exists last_sync;

-- Verify (expected: 0 rows):
--   select column_name from information_schema.columns
--   where table_schema = 'public' and table_name = 'athletes' and column_name = 'last_sync';
