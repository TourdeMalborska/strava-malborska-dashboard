# sync.py
#
# Provider-neutral daily/rolling sync. Iterates active athlete_providers links
# (not the athletes.active flag) so each provider account is synced
# independently and stamped with the right source + canonical athlete_id.

import time
from datetime import datetime, timezone, timedelta

import providers
import strava
import coros
import garmin
import wahoo
import hammerhead
import polar

# Per-provider sync handlers. Each returns the number of activities saved.
def _sync_strava_link(link, start_ts, end_ts) -> int:
    access_token = strava.refresh_link_token(link)
    activities = strava.get_activities_range(access_token, start_ts, end_ts)
    strava.save_activities(activities, athlete_id=link["athlete_id"])
    return len(activities) if activities else 0


def _sync_coros_link(link, start_ts, end_ts) -> int:
    access_token = coros.refresh_link_token(link)
    # coros.get_activities_range already returns normalized activity records.
    records = coros.get_activities_range(access_token, start_ts, end_ts)
    providers.save_activities(records, source="coros", athlete_id=link["athlete_id"])
    return len(records) if records else 0


def _sync_garmin_link(link, start_ts, end_ts) -> int:
    # Personal API: the bearer token is derived on demand from the Infisical
    # API key, not stored per-athlete. No refresh of a persisted token.
    access_token = garmin.obtain_token()
    activities = garmin.get_activities_range(access_token, start_ts, end_ts)
    garmin.save_activities(activities, athlete_id=link["athlete_id"])
    return len(activities) if activities else 0


def _sync_wahoo_link(link, start_ts, end_ts) -> int:
    access_token = wahoo.refresh_link_token(link)
    # wahoo.get_activities_range returns normalized activity records.
    records = wahoo.get_activities_range(access_token, start_ts, end_ts)
    providers.save_activities(records, source="wahoo", athlete_id=link["athlete_id"])
    return len(records) if records else 0


def _sync_hammerhead_link(link, start_ts, end_ts) -> int:
    access_token = hammerhead.refresh_link_token(link)
    # hammerhead.get_activities_range returns normalized activity records.
    records = hammerhead.get_activities_range(access_token, start_ts, end_ts)
    hammerhead.save_activities(records, athlete_id=link["athlete_id"])
    return len(records) if records else 0


def _sync_polar_link(link, start_ts, end_ts) -> int:
    # Polar tokens do not expire and cannot be refreshed; the stored one is used
    # until Polar rejects it (then the link goes to 'error' and the athlete must
    # reconnect). polar.get_activities_range ignores the window on purpose.
    access_token = polar.refresh_link_token(link)
    records = polar.get_activities_range(access_token, start_ts, end_ts)
    polar.save_activities(records, athlete_id=link["athlete_id"])
    return len(records) if records else 0


# provider -> handler.
_PROVIDER_SYNC = {
    "strava": _sync_strava_link,
    "coros": _sync_coros_link,
    "garmin": _sync_garmin_link,
    "wahoo": _sync_wahoo_link,
    "hammerhead": _sync_hammerhead_link,
    "polar": _sync_polar_link,
}


def sync_link(link, start_ts, end_ts):
    """Sync one athlete_providers link over the given window."""
    provider = link.get("provider")
    link_id = link.get("id")
    athlete_id = link.get("athlete_id")

    handler = _PROVIDER_SYNC.get(provider)
    if handler is None:
        msg = f"no sync handler for provider '{provider}'"
        print(f"[sync] SKIP link={link_id}: {msg}")
        return {"link_id": link_id, "provider": provider, "athlete_id": athlete_id,
                "count": 0, "error": msg}

    try:
        count = handler(link, start_ts, end_ts)
        providers.update_provider_status(
            link_id, last_sync=providers._now_iso(),
            error_message=None, status="active",
        )
        print(f"[sync] link={link_id} provider={provider} synced {count} activities")
        return {"link_id": link_id, "provider": provider, "athlete_id": athlete_id,
                "count": count, "error": None}
    except Exception as e:
        err = str(e)
        print(f"[sync] ERROR link={link_id} provider={provider}: {err}")
        providers.update_provider_status(link_id, error_message=err, status="error")
        return {"link_id": link_id, "provider": provider, "athlete_id": athlete_id,
                "count": 0, "error": err}


# Strava API Policy 6.2: Strava data may be cached for at most 7 days. Older
# Strava activities are folded into monthly totals and deleted on every sync.
STRAVA_KEEP_DAYS = 7


def enforce_retention():
    """Roll up + delete Strava activities older than STRAVA_KEEP_DAYS.
    Never raises: a retention failure must not break syncing (it is retried on
    the next run and logged here)."""
    try:
        res = providers.rollup_old_activities("strava", STRAVA_KEEP_DAYS)
        print(f"[retention] strava rollup: {res}")
    except Exception as e:
        print(f"[retention] ERROR rollup failed: {e}")


def sync_all(start_ts, end_ts, provider=None):
    """Sync all active provider links (optionally filtered to one provider)."""
    links = providers.list_active_links(provider=provider)
    results = []
    for link in links:
        results.append(sync_link(link, start_ts, end_ts))
        time.sleep(0.2)  # gentle pacing between provider calls
    enforce_retention()
    return results


# -------------------------
# Convenience runners
# -------------------------
def run_daily_sync():
    today = datetime.now(timezone.utc).date()
    yesterday = today - timedelta(days=1)
    start_ts = datetime.combine(yesterday, datetime.min.time()).replace(tzinfo=timezone.utc)
    end_ts = datetime.combine(yesterday, datetime.max.time()).replace(tzinfo=timezone.utc)
    return sync_all(start_ts, end_ts)


def run_rolling_sync(hours: int = 4):
    end_ts = datetime.now(timezone.utc)
    start_ts = end_ts - timedelta(hours=hours)
    return sync_all(start_ts, end_ts)
