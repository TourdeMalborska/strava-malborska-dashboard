"""
Polar (Polar Flow) provider via the AccessLink API v3.

Docs: https://www.polar.com/accesslink-api/

How it differs from the other providers
  * OAuth2 authorization-code flow, confidential client. The token endpoint wants
    HTTP Basic auth (client id : secret). The access token does NOT expire unless
    revoked and there is NO refresh token, so athlete_providers.refresh_token stays
    NULL and "refreshing" just returns the stored token.
  * After authorization the user must be REGISTERED (POST /v3/users) before any data
    is available. The registration response (and GET /v3/users/{id}) also carries
    first name, last name and gender, so Polar needs no "enter your details" step.
    Only name and sex are used; birthdate, weight and height are never stored.
  * Exercises come from the non-transactional GET /v3/exercises, which only lists
    exercises uploaded to Flow in the LAST 30 DAYS and only those uploaded AFTER the
    user was registered. So the first sync after connecting finds nothing older.
  * An exercise has a hashed string id ("2AC312F"). activities.activity_id is BIGINT,
    so it is mapped to a stable 63-bit integer (like Hammerhead); the original id is
    kept in raw["polar_id"].
  * There is no "manual entry" flag, so activities.manual is NULL (unknown).

UNVERIFIED (written from the documentation; check against a real account):
  * POST /v3/users with a JSON body {"member-id": ...} (the docs show both XML and JSON).
  * Exact spelling of fields in the non-transactional exercise JSON (snake_case per
    the docs: start_time, start_time_utc_offset, duration, distance, sport,
    detailed_sport_info).

Secrets (Infisical prod/app): POLAR_CLIENT_ID, POLAR_CLIENT_SECRET.
The redirect URI must be registered for the client at https://admin.polaraccesslink.com
"""

import hashlib
import os
import re
import urllib.parse
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

import requests

import providers

POLAR_AUTHORIZE_ENDPOINT = "https://flow.polar.com/oauth2/authorization"
POLAR_TOKEN_ENDPOINT = "https://polarremote.com/v2/oauth2/token"
POLAR_API = os.getenv("POLAR_API_HOST", "https://www.polaraccesslink.com")
POLAR_SCOPES = "accesslink.read_all"

POLAR_CLIENT_ID = os.getenv("POLAR_CLIENT_ID")
POLAR_CLIENT_SECRET = os.getenv("POLAR_CLIENT_SECRET")
POLAR_REDIRECT_URI = os.getenv(
    "POLAR_REDIRECT_URI",
    "https://tourdemalborska.vercel.app/auth/polar/callback",
)


class PolarConsentError(RuntimeError):
    """The user has not accepted all mandatory Polar consents (HTTP 403)."""


class PolarAuthError(RuntimeError):
    """Polar rejected the stored token (revoked, or the user left the service)."""


# -------------------------
# Sport mapping
# -------------------------
# Polar detailed_sport_info -> canonical sport_type (Strava's names), so that
# public.is_outdoor_cycling() counts Polar rides like any other provider.
# COUNTED: Ride, GravelRide, MountainBikeRide. Indoor rides are VirtualRide and
# e-bikes / handcycling get their own names: NOT counted (same decision as
# Strava, Hammerhead and Wahoo). Anything unlisted keeps its raw Polar name and
# is not counted. Names from the "detailed-sport-info values" appendix.
POLAR_SPORT_TYPE_MAP = {
    "CYCLING": "Ride",
    "ROAD_BIKING": "Ride",
    "TRIATHLON_CYCLING": "Ride",
    "DUATHLON_CYCLING": "Ride",
    "GRAVEL": "GravelRide",
    "MOUNTAIN_BIKING": "MountainBikeRide",
    "OFFROADDUATHLON_CYCLING": "MountainBikeRide",
    "OFFROADTRIATHLON_CYCLING": "MountainBikeRide",
    "E_BIKE": "EBikeRide",
    "INDOOR_CYCLING": "VirtualRide",
    "PARASPORTS_HAND_CYCLING": "Handcycle",
}


def map_sport_type(detailed_sport_info: Optional[str], sport: Optional[str] = None) -> str:
    """detailed_sport_info (preferred) or sport -> canonical sport_type."""
    for value in (detailed_sport_info, sport):
        if value:
            return POLAR_SPORT_TYPE_MAP.get(str(value).upper(), str(value))
    return "unknown"


# -------------------------
# IDs, durations
# -------------------------
def to_activity_id(polar_id: Any) -> int:
    """Stable positive 63-bit integer for a Polar hashed exercise id."""
    digest = hashlib.sha256(f"polar:{polar_id}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") >> 1


_DURATION_RE = re.compile(
    r"^P(?:(?P<d>\d+(?:\.\d+)?)D)?(?:T(?:(?P<h>\d+(?:\.\d+)?)H)?(?:(?P<m>\d+(?:\.\d+)?)M)?(?:(?P<s>\d+(?:\.\d+)?)S)?)?$"
)


def parse_duration(value: Any) -> Optional[int]:
    """ISO 8601 duration ("PT2H44M45S", "PT45.5S") -> whole seconds, or None."""
    if not isinstance(value, str):
        return None
    m = _DURATION_RE.match(value.strip())
    if not m or not any(m.groupdict().values()):
        return None
    d, h, mi, s = (float(m.group(k) or 0) for k in ("d", "h", "m", "s"))
    return int(round(d * 86400 + h * 3600 + mi * 60 + s))


# -------------------------
# OAuth (confidential client, no refresh token)
# -------------------------
def build_authorize_url(state: str) -> str:
    params = {
        "response_type": "code",
        "client_id": POLAR_CLIENT_ID,
        "redirect_uri": POLAR_REDIRECT_URI,
        "scope": POLAR_SCOPES,
        "state": state,
    }
    return f"{POLAR_AUTHORIZE_ENDPOINT}?{urllib.parse.urlencode(params)}"


def exchange_code(code: str) -> Dict[str, Any]:
    """
    Authorization code -> {access_token, token_type, expires_in, x_user_id}.
    A code may be used ONCE; a second use makes Polar delete ALL tokens issued
    for it, so callers must consume the OAuth state first (they do).
    """
    resp = requests.post(
        POLAR_TOKEN_ENDPOINT,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": POLAR_REDIRECT_URI,
        },
        auth=(POLAR_CLIENT_ID or "", POLAR_CLIENT_SECRET or ""),
        headers={"Accept": "application/json"},
        timeout=30,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Polar token exchange failed: HTTP {resp.status_code} — {resp.text[:400]}")
    return resp.json()


def resolve_user_id(token_data: Dict[str, Any]) -> str:
    uid = token_data.get("x_user_id")
    if uid is None:
        raise RuntimeError("Polar token response has no x_user_id")
    return str(uid)


def expires_at_from(token_data: Dict[str, Any]) -> Optional[str]:
    """Informational only: Polar says the token lasts until revoked."""
    if not token_data.get("expires_in"):
        return None
    return (datetime.now(timezone.utc) + timedelta(seconds=int(token_data["expires_in"]))).isoformat()


def refresh_link_token(link: Dict[str, Any]) -> str:
    """No refresh in Polar: the stored token is used until Polar rejects it."""
    token = link.get("access_token")
    if not token:
        raise PolarAuthError("Polar link has no access token; the athlete must reconnect")
    return token


# -------------------------
# Users
# -------------------------
def _headers(access_token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}


def register_user(access_token: str, member_id: str) -> Optional[Dict[str, Any]]:
    """
    Register the user with this client (required before any data is available).
    Returns the user JSON on a new registration, or None if the user was already
    registered (HTTP 409). Raises PolarConsentError on 403.
    """
    resp = requests.post(
        f"{POLAR_API}/v3/users",
        json={"member-id": member_id},
        headers={**_headers(access_token), "Content-Type": "application/json"},
        timeout=30,
    )
    if resp.status_code == 200:
        return resp.json()
    if resp.status_code == 409:
        return None
    if resp.status_code == 403:
        raise PolarConsentError("Polar user has not accepted all mandatory consents")
    raise RuntimeError(f"Polar user registration failed: HTTP {resp.status_code} — {resp.text[:400]}")


def get_user(access_token: str, user_id: str) -> Dict[str, Any]:
    resp = requests.get(f"{POLAR_API}/v3/users/{user_id}", headers=_headers(access_token), timeout=30)
    if resp.status_code == 403:
        raise PolarConsentError("Polar user has not accepted all mandatory consents")
    resp.raise_for_status()
    return resp.json()


def fetch_profile(access_token: str, user_id: str,
                  registered: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    firstname / lastname / sex for a new athlete. Uses the registration response
    when there is one, else GET /v3/users/{id}. NOTHING else is kept (no birthdate,
    weight, height or extra-info).
    """
    try:
        user = registered if registered is not None else get_user(access_token, user_id)
    except PolarConsentError:
        raise
    except Exception as e:
        print(f"[polar] profile fetch failed, minimal athlete: {e}")
        return {"firstname": None, "lastname": None, "sex": None}
    gender = str(user.get("gender") or "").upper()
    return {
        "firstname": user.get("first-name"),
        "lastname": user.get("last-name"),
        "sex": {"MALE": "M", "FEMALE": "F"}.get(gender),
    }


# -------------------------
# Exercises
# -------------------------
def get_exercises(access_token: str) -> List[Dict[str, Any]]:
    """Exercises uploaded to Flow in the last 30 days (after registration)."""
    resp = requests.get(f"{POLAR_API}/v3/exercises", headers=_headers(access_token), timeout=30)
    if resp.status_code == 204:
        return []
    if resp.status_code in (401, 403):
        raise PolarAuthError(f"Polar rejected the token (HTTP {resp.status_code}); the athlete must reconnect")
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else []


def normalize_activity(ex: Dict[str, Any]) -> Dict[str, Any]:
    """Map one Polar exercise into the canonical activities row."""
    start = str(ex.get("start_time") or "")           # local time, e.g. 2026-11-22T09:35:24
    detailed = ex.get("detailed_sport_info")
    sport = ex.get("sport")
    distance = ex.get("distance")
    label = str(detailed or sport or "").replace("_", " ").strip().capitalize() or None
    return {
        "activity_id": to_activity_id(ex["id"]),
        "activity_date": start[:10] or None,
        "distance": float(distance) if distance is not None else None,   # metres
        "moving_time": parse_duration(ex.get("duration")),               # seconds (total duration)
        "sport_type": map_sport_type(detailed, sport),
        "activity_name": label,
        "manual": None,                                                   # Polar exposes no flag
        "raw": {
            "provider": "polar",
            "polar_id": ex.get("id"),
            "sport": sport,
            "detailed_sport_info": detailed,
            "device": ex.get("device"),
            "start_time": ex.get("start_time"),
            "start_time_utc_offset": ex.get("start_time_utc_offset"),
            "duration": ex.get("duration"),
            "upload_time": ex.get("upload_time"),
        },
    }


def get_activities_range(access_token: str, start_dt: datetime, end_dt: datetime) -> List[Dict[str, Any]]:
    """
    All exercises Polar still offers (last 30 days), normalized. The sync window is
    deliberately NOT applied: Polar's list is short, saving is an idempotent upsert,
    and a ride uploaded late from the watch (after its start time) would otherwise
    fall between a daily and an hourly window and be missed.
    """
    records = []
    for ex in get_exercises(access_token):
        if ex.get("id"):
            records.append(normalize_activity(ex))
    return records


def save_activities(activities: List[Dict[str, Any]], athlete_id: str) -> Dict[str, Any]:
    return providers.save_activities(activities, source="polar", athlete_id=athlete_id)
