import os
import requests
import hmac

from fastapi import FastAPI
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.responses import Response, RedirectResponse
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from supabase import create_client
from dotenv import load_dotenv
from datetime import datetime, timezone
from sync import run_daily_sync, run_rolling_sync

app = FastAPI()

import providers
from strava import (
    refresh_link_token,
    get_activities,
    get_yesterday_activities,
    save_activities,
    normalize_activity,
)

from config import (
    STRAVA_CLIENT_ID,
    STRAVA_CLIENT_SECRET,
    STRAVA_VERIFY_TOKEN,
    STRAVA_REDIRECT_URI,
    supabase
)

class StatusResponse(BaseModel):

	status: str

@app.get("/", response_class=HTMLResponse)
def root(lang: str = "pl", error: str = None):
    # Front page: log in with a provider, or create an account (/signup).
    # Monitoring/health checks should target /health (JSON) or /status, not /.
    from login_page import render_login_page
    return HTMLResponse(render_login_page(lang=lang, error=error), headers={"Cache-Control": "no-store"})


@app.get("/signup", response_class=HTMLResponse)
def signup(lang: str = "pl", need_consent: str = None):
    # Create account: consent step + provider buttons (mobile-first).
    from connect_page import render_connect_page
    return render_connect_page(lang=lang, need_consent=bool(need_consent))


@app.get("/signup/{provider}", response_class=HTMLResponse)
def signup_details(provider: str, consent: str = None, lang: str = "pl", error: str = None):
    """
    Step between consent and OAuth for providers that expose no name or sex
    (Hammerhead; Garmin once it has an OAuth flow). The form POSTs to
    /auth/<provider>, which validates it and starts the OAuth round trip.
    """
    from profile_page import render_profile_page
    blocked = _consent_required(consent)
    if blocked:
        return blocked
    html = render_profile_page(provider.lower(), lang, error=bool(error))
    if html is None:
        return RedirectResponse(url="/signup", status_code=302)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.get("/support", response_class=HTMLResponse)
def support(lang: str = "pl"):
    # Support & privacy page (Strava API Policy 2.1/2.3). Contact address comes
    # from the SUPPORT_EMAIL env var; falls back to the school website if unset.
    from legal_pages import render_support_page
    return render_support_page(lang=lang, contact_email=os.getenv("SUPPORT_EMAIL"))


def _consent_required(consent):
    """
    The connect page sends consent=1 only when the user ticked the required
    consent checkbox. Auth routes refuse to start an OAuth flow without it, so
    no provider data is accessed before the user has seen and accepted the
    disclosures (Strava API Policy 2.1 / 7.2).
    """
    if consent != "1":
        return RedirectResponse(url="/signup?need_consent=1", status_code=302)
    return None


@app.get("/status", response_model=StatusResponse)
def status():
    # Preserves the previous `/` JSON contract for anything that needs it.
    return {
        "status": "running"
    }
@app.get("/favicon.ico", include_in_schema=False)
def favicon():
	return Response(status_code=204)

@app.get("/health")
def health():
    return {
        "status": "healthy"
    }
@app.get("/auth/strava")
def auth_strava(consent: str = None):
    blocked = _consent_required(consent)
    if blocked:
        return blocked

    url = (
        "https://www.strava.com/oauth/authorize"
        f"?client_id={STRAVA_CLIENT_ID}"
        "&response_type=code"
        f"&redirect_uri={STRAVA_REDIRECT_URI}"
        "&approval_prompt=force"
        "&scope=read,activity:read"
    )

    return RedirectResponse(url=url)


import coros as coros_provider


@app.get("/auth/coros")
def auth_coros(consent: str = None):
    """
    Start the COROS OAuth connect flow (model B: COROS is an independent
    provider). Generates PKCE + state, stores them in oauth_states, and
    redirects the user to COROS to authorize.
    """
    blocked = _consent_required(consent)
    if blocked:
        return blocked

    pkce = providers.generate_pkce()
    state = providers.save_oauth_state(
        provider="coros",
        code_verifier=pkce["code_verifier"],
    )
    url = coros_provider.build_authorize_url(
        state=state,
        code_challenge=pkce["code_challenge"],
    )
    return RedirectResponse(url=url)


@app.get("/auth/coros/callback")
def coros_callback(request: Request, code: str = None, state: str = None, error: str = None):
    """
    COROS OAuth callback. Validates state, exchanges the code (PKCE), resolves
    the COROS account identity, and stores an athlete_providers link for a new
    canonical athlete (or reuses the existing one on reconnect).
    """
    if error or not code or not state:
        return RedirectResponse(url="/auth-cancelled?provider=coros", status_code=302)

    state_row = providers.consume_oauth_state(state, provider="coros")
    if not state_row:
        # Invalid/expired/replayed state.
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    token_data = coros_provider.exchange_code(
        code=code,
        code_verifier=state_row["code_verifier"],
    )

    # Resolve the COROS account identity for the provider link key.
    coros_user_id = coros_provider.resolve_user_id(token_data)

    expires_at_iso = None
    if token_data.get("expires_in"):
        from datetime import timedelta
        expires_at_iso = (
            datetime.now(timezone.utc) + timedelta(seconds=int(token_data["expires_in"]))
        ).isoformat()

    if state_row.get("redirect_after") == "login":
        return _complete_login(request, state, "coros", coros_user_id, token_data.get("access_token"),
                               token_data.get("refresh_token"), expires_at_iso)

    existing = providers.find_provider_link("coros", coros_user_id)
    if existing:
        athlete_id = existing["athlete_id"]
    else:
        # Model B: a COROS authorization creates its own canonical athlete.
        profile = coros_provider.fetch_profile(token_data.get("access_token"))
        athlete_id = providers.create_athlete(profile, source="coros")

    providers.record_consent(athlete_id)
    providers.link_provider(
        athlete_id=athlete_id,
        provider="coros",
        provider_user_id=coros_user_id,
        access_token=token_data.get("access_token"),
        refresh_token=token_data.get("refresh_token"),
        expires_at_iso=expires_at_iso,
        scope=token_data.get("scope", coros_provider.COROS_SCOPES),
    )

    return _after_authorization(athlete_id, "coros")


import wahoo as wahoo_provider


@app.get("/auth/wahoo")
def auth_wahoo(consent: str = None):
    """Start the Wahoo OAuth connect flow (confidential client, no PKCE)."""
    blocked = _consent_required(consent)
    if blocked:
        return blocked

    state = providers.save_oauth_state(provider="wahoo", code_verifier=None)
    return RedirectResponse(url=wahoo_provider.build_authorize_url(state=state))


@app.get("/auth/wahoo/callback")
def wahoo_callback(request: Request, code: str = None, state: str = None, error: str = None):
    """
    Wahoo OAuth callback. Validates state, exchanges the code, resolves the
    Wahoo account identity, and links it to a canonical athlete (model B).
    """
    if error or not code or not state:
        return RedirectResponse(url="/auth-cancelled?provider=wahoo", status_code=302)

    state_row = providers.consume_oauth_state(state, provider="wahoo")
    if not state_row:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    token_data = wahoo_provider.exchange_code(code=code)
    access_token = token_data.get("access_token")
    wahoo_user_id = wahoo_provider.resolve_user_id(access_token)

    expires_at_iso = None
    if token_data.get("expires_in"):
        from datetime import timedelta
        expires_at_iso = (
            datetime.now(timezone.utc) + timedelta(seconds=int(token_data["expires_in"]))
        ).isoformat()

    if state_row.get("redirect_after") == "login":
        return _complete_login(request, state, "wahoo", wahoo_user_id, access_token,
                               token_data.get("refresh_token"), expires_at_iso)

    existing = providers.find_provider_link("wahoo", wahoo_user_id)
    if existing:
        athlete_id = existing["athlete_id"]
    else:
        profile = wahoo_provider.fetch_profile(access_token)
        athlete_id = providers.create_athlete(profile, source="wahoo")

    providers.record_consent(athlete_id)
    providers.link_provider(
        athlete_id=athlete_id,
        provider="wahoo",
        provider_user_id=wahoo_user_id,
        access_token=access_token,
        refresh_token=token_data.get("refresh_token"),
        expires_at_iso=expires_at_iso,
        scope=token_data.get("scope", wahoo_provider.WAHOO_SCOPES),
    )

    return _after_authorization(athlete_id, "wahoo")


import hammerhead as hammerhead_provider


@app.get("/auth/hammerhead")
def auth_hammerhead_get():
    """
    The connect page now POSTs here (name/sex must not travel in the URL).
    A plain GET (stale page, bookmark) is sent back to the connect page.
    """
    return RedirectResponse(url="/signup", status_code=302)


@app.post("/auth/hammerhead")
async def auth_hammerhead(request: Request):
    """
    Start the Hammerhead (Karoo) OAuth connect flow (confidential client).
    Hammerhead exposes no name or sex, so the athlete enters them on the
    connect page; they are validated here and carried through the OAuth
    round trip on the oauth_states row.
    """
    form = await request.form()
    lang = "en" if form.get("lang") == "en" else "pl"

    blocked = _consent_required(form.get("consent"))
    if blocked:
        return blocked

    profile = providers.clean_profile_input(
        form.get("first_name"), form.get("last_name"), form.get("sex")
    )
    if profile is None:
        return RedirectResponse(url=f"/signup/hammerhead?consent=1&error=1&lang={lang}", status_code=303)

    state = providers.save_oauth_state(
        provider="hammerhead", code_verifier=None, profile=profile
    )
    return RedirectResponse(
        url=hammerhead_provider.build_authorize_url(state=state), status_code=303
    )


@app.get("/auth/hammerhead/callback")
def hammerhead_callback(request: Request, code: str = None, state: str = None, error: str = None):
    """
    Hammerhead OAuth callback. Validates state, exchanges the code, takes the
    user id from the token response and links it to a canonical athlete.
    Hammerhead has no profile endpoint, so new athletes get a placeholder name.
    """
    if error or not code or not state:
        return RedirectResponse(url="/auth-cancelled?provider=hammerhead", status_code=302)

    state_row = providers.consume_oauth_state(state, provider="hammerhead")
    if not state_row:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    token_data = hammerhead_provider.exchange_code(code=code)
    hammerhead_user_id = hammerhead_provider.resolve_user_id(token_data)

    if state_row.get("redirect_after") == "login":
        return _complete_login(request, state, "hammerhead", hammerhead_user_id, token_data.get("access_token"),
                               token_data.get("refresh_token"),
                               hammerhead_provider.expires_at_from(token_data))

    # Name/sex typed by the athlete on the connect page (None only for an OAuth
    # round trip started before this change; then the placeholder is used).
    entered = state_row.get("profile")

    existing = providers.find_provider_link("hammerhead", hammerhead_user_id)
    if existing:
        athlete_id = existing["athlete_id"]
        if entered:
            # Reconnect: the athlete just told us who they are, so correct the row.
            providers.update_athlete_profile(athlete_id, entered)
    else:
        athlete_id = providers.create_athlete(
            entered or hammerhead_provider.placeholder_profile(), source="hammerhead"
        )

    providers.record_consent(athlete_id)

    providers.link_provider(
        athlete_id=athlete_id,
        provider="hammerhead",
        provider_user_id=hammerhead_user_id,
        access_token=token_data.get("access_token"),
        refresh_token=token_data.get("refresh_token"),
        expires_at_iso=hammerhead_provider.expires_at_from(token_data),
        scope=token_data.get("scope", hammerhead_provider.HAMMERHEAD_SCOPES),
    )

    return _after_authorization(athlete_id, "hammerhead")


import polar as polar_provider


@app.get("/auth/polar")
def auth_polar(consent: str = None):
    """Start the Polar (AccessLink) OAuth connect flow (confidential client, no PKCE)."""
    blocked = _consent_required(consent)
    if blocked:
        return blocked

    state = providers.save_oauth_state(provider="polar", code_verifier=None)
    return RedirectResponse(url=polar_provider.build_authorize_url(state=state))


@app.get("/auth/polar/callback")
def polar_callback(request: Request, code: str = None, state: str = None, error: str = None):
    """
    Polar OAuth callback. Validates state, exchanges the code (once only: a second
    use would make Polar delete the tokens), registers the user with this client
    (Polar requires it before any data is available), and links the account to a
    canonical athlete. Name and sex come from Polar's registration response.
    """
    if error or not code or not state:
        return RedirectResponse(url="/auth-cancelled?provider=polar", status_code=302)

    state_row = providers.consume_oauth_state(state, provider="polar")
    if not state_row:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    token_data = polar_provider.exchange_code(code=code)
    access_token = token_data.get("access_token")
    polar_user_id = polar_provider.resolve_user_id(token_data)
    expires_at_iso = polar_provider.expires_at_from(token_data)

    if state_row.get("redirect_after") == "login":
        # Polar issues no refresh token, so nothing is replaced on sign-in.
        return _complete_login(request, state, "polar", polar_user_id, access_token, None, expires_at_iso)

    try:
        registered = polar_provider.register_user(access_token, member_id=polar_user_id)
    except polar_provider.PolarConsentError:
        return RedirectResponse(url="/auth-failed?provider=polar&reason=consents", status_code=302)

    existing = providers.find_provider_link("polar", polar_user_id)
    if existing:
        athlete_id = existing["athlete_id"]
    else:
        profile = polar_provider.fetch_profile(access_token, polar_user_id, registered)
        athlete_id = providers.create_athlete(profile, source="polar")

    providers.record_consent(athlete_id)
    providers.link_provider(
        athlete_id=athlete_id,
        provider="polar",
        provider_user_id=polar_user_id,
        access_token=access_token,
        refresh_token=None,
        expires_at_iso=expires_at_iso,
        scope=polar_provider.POLAR_SCOPES,
    )

    return _after_authorization(athlete_id, "polar")


from datetime import datetime


@app.get("/auth/strava/callback")
def strava_callback(
    request: Request,
    code: str = None,
    error: str = None,
    state: str = None,
    scope: str = None,
):
    # The connect flow never sends a state; only the sign-in flow (/login/strava)
    # does, and it must match a stored one-time state marked for login.
    login_mode = False
    if state:
        row = providers.consume_oauth_state(state, provider="strava")
        if not row or row.get("redirect_after") != "login":
            return RedirectResponse(url="/?error=failed", status_code=302)
        login_mode = True

    if not code:
        if login_mode:
            return RedirectResponse(url="/?error=cancelled", status_code=302)
        return RedirectResponse(
           url="/auth-cancelled?provider=strava",
           status_code=302
        )

    response = requests.post(
        "https://www.strava.com/oauth/token",
        data={
            "client_id": os.getenv("STRAVA_CLIENT_ID"),
            "client_secret": os.getenv("STRAVA_CLIENT_SECRET"),
            "code": code,
            "grant_type": "authorization_code"
        }
    )

    token_data = response.json()

    if login_mode:
        if "athlete" not in token_data:
            return RedirectResponse(url="/?error=failed", status_code=302)
        expires_at = token_data.get("expires_at")
        return _complete_login(
            request, state, "strava", str(token_data["athlete"]["id"]),
            token_data.get("access_token"), token_data.get("refresh_token"),
            providers.epoch_to_iso(expires_at) if expires_at else None,
            # If the user unticked "view activities" on Strava's screen, keep the
            # stored (fully scoped) tokens instead of replacing them.
            save_tokens="activity:read" in (scope or ""),
        )

    athlete = token_data["athlete"]
    strava_user_id = str(athlete["id"])

    # Canonical model: an athlete_providers row links this Strava account to a
    # canonical athlete. Reconnect reuses the existing athlete; a first-time
    # connect creates a new canonical athlete (model B).
    existing = providers.find_provider_link("strava", strava_user_id)
    if existing:
        athlete_id = existing["athlete_id"]
    else:
        athlete_id = providers.create_athlete({
            "firstname": athlete.get("firstname"),
            "lastname": athlete.get("lastname"),
            # Only name + sex are kept from Strava (sex feeds the ranking
            # categories in the dashboard). No email/timezone/location/photo.
            "sex": athlete.get("sex"),
        }, source="strava")

    providers.record_consent(athlete_id)
    providers.link_provider(
        athlete_id=athlete_id,
        provider="strava",
        provider_user_id=strava_user_id,
        access_token=token_data["access_token"],
        refresh_token=token_data["refresh_token"],
        expires_at_iso=providers.epoch_to_iso(token_data["expires_at"]),
        scope="read,activity:read",
    )

    return _after_authorization(athlete_id, "strava")

@app.get("/athletes")
def get_athletes():
    # Select explicit profile columns only — never expose tokens (tokens now
    # live on athlete_providers, but stay explicit to avoid future leaks).
    result = (
        supabase
        .table("athletes")
        .select(
            "athlete_id,firstname,lastname,email,sex,"
            "timezone,active,status,created_at,updated_at"
        )
        .execute()
    )
    return result.data

@app.get("/activities")
def activities():

#Lokalne testowanie
    #access_token = "xxx"

    access_token = os.getenv("STRAVA_ACCESS_TOKEN")

    headers = {
        #"Authorization": f"Bearer xxx"
        "Authorization": f"Bearer {access_token}"
    }

    response = requests.get(
        "https://www.strava.com/api/v3/athlete/activities",
        headers=headers
    )

    return response.json()

#    return {
#        "status": "oauth_success",
#        "authorization_code": code
#    }
def _first_strava_link():
    """Helper for test endpoints: first active Strava provider link, or None."""
    links = providers.list_active_links(provider="strava")
    return links[0] if links else None


@app.get("/test-refresh")
def test_refresh():
    link = _first_strava_link()
    if not link:
        raise HTTPException(status_code=404, detail="No active Strava link")
    access_token = refresh_link_token(link)
    return {"status": "ok", "athlete_id": link["athlete_id"],
            "provider_user_id": link["provider_user_id"]}


@app.get("/test-activities")
def test_activities():
    link = _first_strava_link()
    if not link:
        raise HTTPException(status_code=404, detail="No active Strava link")
    access_token = refresh_link_token(link)
    activities = get_activities(access_token)
    return activities[0] if activities else {"count": 0}


@app.get("/test-save-activities")
def test_save_activities():
    link = _first_strava_link()
    if not link:
        raise HTTPException(status_code=404, detail="No active Strava link")
    access_token = refresh_link_token(link)
    activities = get_activities(access_token)
    result = save_activities(activities, athlete_id=link["athlete_id"])
    return {
        "status": "saved",
        "count": result.get("count", 0),
        "activity_id": activities[0]["id"] if activities else None,
    }


@app.get("/test-yesterday")
def test_yesterday():
    link = _first_strava_link()
    if not link:
        raise HTTPException(status_code=404, detail="No active Strava link")
    access_token = refresh_link_token(link)
    activities = get_yesterday_activities(access_token)
    return {"count": len(activities)}

@app.get("/test-athlete/{index}")
def test_athlete(index: int):
    athletes = (
        supabase
        .table("athletes")
        .select("athlete_id,firstname,lastname")
        .execute()
        .data
    )
    if index < 0 or index >= len(athletes):
        raise HTTPException(status_code=404, detail="Athlete index out of range")

    athlete = athletes[index]
    return {
        "index": index,
        "athlete_id": athlete["athlete_id"],
        "firstname": athlete["firstname"],
        "lastname": athlete["lastname"],
    }


def trigger_github_backup():
    token = os.getenv("GITHUB_BACKUP_TOKEN")

    if not token:
        raise RuntimeError("GITHUB_BACKUP_TOKEN is not configured")

    url = (
        "https://api.github.com/repos/"
        "TourdeMalborska/strava-malborska-dashboard/"
        "actions/workflows/backup-supabase.yml/dispatches"
    )

    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json={"ref": "main"},
        timeout=15,
    )

    if response.status_code != 204:
        raise RuntimeError(
            f"GitHub backup dispatch failed: HTTP {response.status_code}"
        )


@app.get("/sync/daily")
def sync_daily(request: Request):
    cron_secret = os.getenv("CRON_SECRET")

    if not cron_secret:
        raise HTTPException(
            status_code=503,
            detail="Cron authentication is not configured",
        )

    authorization = request.headers.get("authorization", "")
    expected = f"Bearer {cron_secret}"

    if not hmac.compare_digest(authorization, expected):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized",
        )

    results = run_daily_sync()

    if not results:
        raise HTTPException(
            status_code=503,
            detail="No active athletes to synchronize",
        )

    errors = [
        result for result in results
        if result.get("error") is not None
    ]

    if errors:
        print(
            f"[sync] Daily sync failed for {len(errors)} "
            f"of {len(results)} athletes"
        )
        raise HTTPException(
            status_code=503,
            detail={
                "status": "sync_failed",
                "athletes_total": len(results),
                "athletes_failed": len(errors),
            },
        )

    try:
        trigger_github_backup()
    except Exception as exc:
        print(f"[backup] Dispatch error: {type(exc).__name__}")
        raise HTTPException(
            status_code=502,
            detail="Synchronization succeeded, but backup dispatch failed",
        )

    return {
        "mode": "daily",
        "status": "sync_success",
        "athletes_synced": len(results),
        "backup": "requested",
        "results": results,
    }

@app.get("/sync/rolling")
def sync_rolling(request: Request):
    # Protected like /sync/daily: requires the CRON_SECRET bearer. The external
    # scheduler (cron-job.org) must send 'Authorization: Bearer <CRON_SECRET>'.
    cron_secret = os.getenv("CRON_SECRET")
    if not cron_secret:
        raise HTTPException(status_code=503, detail="Cron authentication is not configured")

    authorization = request.headers.get("authorization", "")
    expected = f"Bearer {cron_secret}"
    if not hmac.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")

    results = run_rolling_sync()
    return {"mode": "rolling", "results": results}

#--------------------------
#HTML Call for welcome page
#Redirect call to Strava service
#--------------------------

from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse

# GET — Strava challenge verification
@app.get("/api/strava/webhook")
async def strava_webhook_verify(request: Request):
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")

    if mode == "subscribe" and token == STRAVA_VERIFY_TOKEN:
        return JSONResponse(content={"hub.challenge": challenge}, status_code=200)

    return JSONResponse(content={"status": "ignored"}, status_code=200)

# POST — Strava events
@app.post("/api/strava/webhook")
async def strava_webhook_event(request: Request):
    try:
        payload = await request.json()
    except Exception as e:
        print("Invalid JSON in webhook POST:", e)
        raise HTTPException(status_code=400, detail="Invalid JSON")

    print("WEBHOOK EVENT RECEIVED:", payload)

    object_type = payload.get("object_type")
    aspect_type = payload.get("aspect_type")
    object_id = payload.get("object_id")
    owner_id = payload.get("owner_id")
    updates = payload.get("updates") or {}

    # Najpierw zapisujemy surowy event do audytu/debugowania
    try:
        supabase.table("webhook_events").insert({
            "payload": payload
        }).execute()
    except Exception as e:
        # Nie powodujemy retry webhooka tylko dlatego,
        # że zapis pomocniczego logu się nie udał
        print("WEBHOOK EVENT LOG ERROR:", e)

    # Strava revoke/deauthorization event:
    # object_type = athlete
    # aspect_type = update
    # updates.authorized = "false"
    is_revoke_event = (
        object_type == "athlete"
        and aspect_type == "update"
        and str(updates.get("authorized")).lower() == "false"
    )

    if is_revoke_event:
        athlete_id = object_id or owner_id

        try:
            # Strava API Policy 7.4: when a user revokes access we must delete
            # their Strava data (and derived personal data) - not just stop
            # syncing. Removes activities, monthly totals, the provider link and
            # tokens, stored webhook events, and the athlete row if nothing else
            # is linked to it.
            purged = providers.purge_provider_data("strava", athlete_id)

            print(
                f"ATHLETE REVOKED+PURGED: strava_user_id={athlete_id}, "
                f"activities={purged['activities']}, totals={purged['monthly_totals']}, "
                f"athlete_deleted={purged['athlete_deleted']}"
            )

        except Exception as e:
            print(
                f"REVOKE PROCESSING ERROR: "
                f"athlete_id={athlete_id}, error={e}"
            )

            # Na obecnym etapie MVP zwracamy 200,
            # aby Strava nie zapętlała ponowień.
            # Event pozostaje zapisany w webhook_events.
            return {
                "status": "accepted",
                "event": "athlete_revoke",
                "athlete_id": athlete_id,
                "processed": False
            }

        return {
            "status": "ok",
            "event": "athlete_revoke",
            "athlete_id": athlete_id,
            "processed": True
        }

    # Na razie pozostałe eventy tylko logujemy.
    # Nightly sync pozostaje głównym mechanizmem pobierania aktywności.
    return {
        "status": "ok",
        "event": f"{object_type}.{aspect_type}",
        "processed": False
    }

_PROVIDER_LABELS = {
    "strava": "Strava",
    "coros": "COROS",
    "wahoo": "Wahoo",
    "hammerhead": "Hammerhead Karoo",
    "garmin": "Garmin Connect",
    "polar": "Polar",
}


def _result_page(title: str, emoji: str, message: str) -> str:
    # Branded result page (matches the connect landing page). Returns the user
    # to the connect page (/) — never to a specific provider's site.
    return f"""<!DOCTYPE html>
<html lang="pl">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#f44336">
  <title>Tour de Malborska</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@600;700;800&family=Roboto:wght@400;500&display=swap" rel="stylesheet">
  <style>
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; }}
    body {{
      min-height: 100svh; background: #fafafa; color: #212121;
      font-family: 'Roboto', -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
      display: flex; flex-direction: column; align-items: center;
      padding: 0 20px max(28px, env(safe-area-inset-bottom));
    }}
    .topbar {{
      width: 100%; background: #f44336; border-bottom: 4px solid #ffd740;
      padding: max(16px, env(safe-area-inset-top)) 20px 16px; display: flex; justify-content: center;
    }}
    .topbar .org {{
      max-width: 440px; width: 100%; color: #fff; text-align: center;
      font-family: 'Montserrat', sans-serif; font-weight: 700; font-size: 0.82rem;
      letter-spacing: 0.02em; text-transform: uppercase; opacity: 0.95;
    }}
    .wrap {{ width: 100%; max-width: 440px; margin: auto; text-align: center; }}
    .emoji {{ font-size: 3rem; margin: 8px 0 4px; }}
    h1 {{ font-family: 'Montserrat', sans-serif; font-size: 1.5rem; font-weight: 800; margin: 8px 0; }}
    p {{ color: #6b6b6b; font-size: 1rem; line-height: 1.5; margin: 8px 0; }}
    .btn {{
      display: inline-flex; align-items: center; justify-content: center;
      margin-top: 22px; padding: 14px 24px; border-radius: 12px;
      background: #f44336; color: #fff; text-decoration: none;
      font-family: 'Montserrat', sans-serif; font-weight: 600; font-size: 1rem;
      min-height: 52px;
    }}
    .count {{ font-weight: 700; color: #212121; }}
  </style>
  <script>
    let n = 5;
    setInterval(() => {{
      n--;
      var el = document.getElementById('c');
      if (el) el.innerText = n;
      if (n <= 0) window.location.href = '/';
    }}, 1000);
  </script>
</head>
<body>
  <header class="topbar"><div class="org">Szkoła przy Malborskiej</div></header>
  <main class="wrap">
    <div class="emoji">{emoji}</div>
    <h1>{title}</h1>
    <p>{message}</p>
    <p>Za <span class="count" id="c">5</span> sek. wrócisz na stronę logowania.</p>
    <a class="btn" href="/">Przejdź do logowania</a>
  </main>
</body>
</html>"""


# -------------------------
# Family setup (after a provider authorization)
# -------------------------
FAMILY_COOKIE = "family_setup"


def _after_authorization(athlete_id: str, provider: str):
    """
    Where to send the browser after a successful provider authorization: the
    "create a family" page, unless the athlete already has a family. The family
    step is optional, so any problem here must never fail the authorization.
    """
    success = f"/auth-success?provider={provider}"
    try:
        if providers.get_athlete_family_id(athlete_id):
            return RedirectResponse(url=success, status_code=302)
        token = providers.create_family_setup_token(athlete_id, provider)
    except Exception as e:
        print(f"[family] setup skipped for athlete {athlete_id}: {e}")
        return RedirectResponse(url=success, status_code=302)

    resp = RedirectResponse(url="/family", status_code=302)
    resp.set_cookie(
        FAMILY_COOKIE, token, max_age=providers.FAMILY_SETUP_TTL_MINUTES * 60,
        httponly=True, secure=True, samesite="lax", path="/family",
    )
    return resp


def _family_done(provider: str):
    """Leave the family step: clear the cookie, show the usual success page."""
    from urllib.parse import quote
    resp = RedirectResponse(url=f"/auth-success?provider={quote(provider or '')}", status_code=303)
    resp.delete_cookie(FAMILY_COOKIE, path="/family")
    return resp


def _family_html(content: str, status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(content, status_code=status_code, headers={"Cache-Control": "no-store"})


@app.get("/family", response_class=HTMLResponse)
def family_form(request: Request, lang: str = "pl"):
    if not providers.get_family_setup_token(request.cookies.get(FAMILY_COOKIE)):
        return RedirectResponse(url="/", status_code=302)
    from family_page import render_family_page
    return _family_html(render_family_page(lang=lang))


@app.post("/family")
async def family_create(request: Request):
    import family as fam
    from family_page import render_family_page

    token = request.cookies.get(FAMILY_COOKIE)
    row = providers.get_family_setup_token(token)
    if not row:
        return RedirectResponse(url="/", status_code=303)

    form = await request.form()
    lang = "en" if form.get("lang") == "en" else "pl"
    try:
        rows = int(form.get("rows") or 1)
    except ValueError:
        rows = 1
    family_name, members = fam.parse_family_form(form, rows)

    cleaned = fam.clean_family_input(family_name, members)
    if cleaned is None:
        return _family_html(render_family_page(lang, family_name, members, error="invalid"))

    try:
        providers.create_family(row["athlete_id"], cleaned)
    except Exception as e:
        print(f"[family] create failed for athlete {row['athlete_id']}: {e}")
        return _family_html(render_family_page(lang, family_name, members, error="save"))

    providers.delete_family_setup_token(token)
    return _family_done(row["provider"])


@app.post("/family/add")
async def family_add_member(request: Request):
    """Re-render the form with one more member row (no JavaScript needed)."""
    import family as fam
    from family_page import render_family_page

    if not providers.get_family_setup_token(request.cookies.get(FAMILY_COOKIE)):
        return RedirectResponse(url="/", status_code=303)

    form = await request.form()
    lang = "en" if form.get("lang") == "en" else "pl"
    try:
        rows = int(form.get("rows") or 1)
    except ValueError:
        rows = 1
    rows = min(max(rows, 1) + 1, fam.MAX_MEMBERS)
    family_name, members = fam.parse_family_form(form, rows)
    return _family_html(render_family_page(lang, family_name, members))


@app.post("/family/cancel")
async def family_cancel(request: Request):
    """Cancel: no family is created, the athlete stays individual."""
    token = request.cookies.get(FAMILY_COOKIE)
    row = providers.get_family_setup_token(token)
    if not row:
        return RedirectResponse(url="/", status_code=303)
    providers.delete_family_setup_token(token)
    return _family_done(row["provider"])


# -------------------------
# Athlete sign-in (through a provider the athlete already connected) + /me
# -------------------------
SESSION_COOKIE = "mal_session"
LOGIN_STATE_COOKIE = "login_state"


def _login_redirect(url: str):
    """Redirect and drop the one-time login-state cookie."""
    resp = RedirectResponse(url=url, status_code=302)
    resp.delete_cookie(LOGIN_STATE_COOKIE, path="/auth")
    return resp


def _complete_login(request: Request, state: str, provider: str, provider_user_id,
                    access_token, refresh_token, expires_at_iso, save_tokens: bool = True):
    """
    Finish a sign-in OAuth round trip. The provider has proven who the user is;
    we only accept accounts that are ALREADY connected (consent was given on the
    connect page). Nothing is created for an unknown account.

    The state must match the cookie set by /login/<provider>: it ties the round
    trip to the browser that started it, so a victim cannot be signed in as
    someone else by opening an attacker's callback link (login CSRF).

    For a known account the freshly issued tokens replace the stored ones (a new
    authorization can invalidate the old refresh token), unless the provider did
    not return a refresh token or the granted scope is too small.
    """
    cookie_state = request.cookies.get(LOGIN_STATE_COOKIE) or ""
    if not state or not hmac.compare_digest(cookie_state, state):
        return _login_redirect("/?error=failed")

    try:
        link = providers.find_provider_link(provider, str(provider_user_id))
        if not link or link.get("status") == "revoked":
            return _login_redirect("/?error=not_registered")
        if save_tokens and access_token and refresh_token:
            providers.update_provider_tokens(link["id"], access_token, refresh_token, expires_at_iso)
        session_token = providers.create_session(link["athlete_id"])
    except Exception as e:
        print(f"[login] {provider} sign-in failed: {e}")
        return _login_redirect("/?error=failed")

    resp = _login_redirect("/me")
    resp.set_cookie(
        SESSION_COOKIE, session_token, max_age=providers.SESSION_TTL_DAYS * 86400,
        httponly=True, secure=True, samesite="lax", path="/",
    )
    return resp


@app.get("/login")
def login_redirect(request: Request):
    """The login page is the front page now; keep /login working."""
    query = request.url.query
    return RedirectResponse(url="/" + (f"?{query}" if query else ""), status_code=302)


@app.get("/login/{provider}")
def login_start(provider: str):
    """
    Start a sign-in OAuth round trip. Same provider apps and redirect URIs as the
    connect flow; the stored state is marked redirect_after='login' so the
    callback knows to sign in instead of connecting.
    """
    provider = provider.lower()
    if provider == "strava":
        from urllib.parse import urlencode
        state = providers.save_oauth_state(provider="strava", code_verifier=None, redirect_after="login")
        url = "https://www.strava.com/oauth/authorize?" + urlencode({
            "client_id": STRAVA_CLIENT_ID,
            "response_type": "code",
            "redirect_uri": STRAVA_REDIRECT_URI,
            "approval_prompt": "auto",          # no re-prompt for an already authorized app
            "scope": "read,activity:read",      # same scope as connect, so tokens stay equivalent
            "state": state,
        })
    elif provider == "coros":
        pkce = providers.generate_pkce()
        state = providers.save_oauth_state(
            provider="coros", code_verifier=pkce["code_verifier"], redirect_after="login")
        url = coros_provider.build_authorize_url(state=state, code_challenge=pkce["code_challenge"])
    elif provider == "wahoo":
        state = providers.save_oauth_state(provider="wahoo", code_verifier=None, redirect_after="login")
        url = wahoo_provider.build_authorize_url(state=state)
    elif provider == "hammerhead":
        state = providers.save_oauth_state(provider="hammerhead", code_verifier=None, redirect_after="login")
        url = hammerhead_provider.build_authorize_url(state=state)
    elif provider == "polar":
        state = providers.save_oauth_state(provider="polar", code_verifier=None, redirect_after="login")
        url = polar_provider.build_authorize_url(state=state)
    else:
        return RedirectResponse(url="/?error=failed", status_code=302)

    resp = RedirectResponse(url=url, status_code=302)
    # Bind this round trip to this browser (checked in _complete_login).
    resp.set_cookie(LOGIN_STATE_COOKIE, state, max_age=900, httponly=True,
                    secure=True, samesite="lax", path="/auth")
    return resp


@app.get("/me", response_class=HTMLResponse)
def me_page(request: Request, tab: str = "individual", lang: str = "pl"):
    from me_page import render_me_page

    try:
        athlete_id = providers.get_session_athlete_id(request.cookies.get(SESSION_COOKIE))
        athlete = providers.get_athlete_profile(athlete_id) if athlete_id else None
    except Exception as e:
        print(f"[me] session lookup failed: {e}")
        athlete = None
    if not athlete:
        return RedirectResponse(url="/", status_code=302)

    stats, rides, family, load_error = {}, [], None, False
    try:
        stats = providers.get_month_stats(athlete_id)
        rides = providers.get_recent_activities(athlete_id)
    except Exception as e:
        print(f"[me] activity load failed for {athlete_id}: {e}")
        load_error = True
    if athlete.get("family_id"):
        try:
            family = providers.get_family(athlete["family_id"])
        except Exception as e:
            print(f"[me] family load failed for {athlete_id}: {e}")
            load_error = True

    html = render_me_page(lang, tab, athlete, stats, rides, family, load_error)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.post("/logout")
def logout(request: Request):
    """POST only; the SameSite=Lax cookie is not sent on cross-site POSTs."""
    try:
        providers.delete_session(request.cookies.get(SESSION_COOKIE))
    except Exception as e:
        print(f"[logout] could not delete session: {e}")
    resp = RedirectResponse(url="/", status_code=303)
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


@app.get("/auth-success", response_class=HTMLResponse)
def auth_success(provider: str = None):
    label = _PROVIDER_LABELS.get((provider or "").lower())
    if label:
        message = (
            f"Autoryzacja konta {label} zakończyła się sukcesem. "
            f"Twoje aktywności będą uwzględniane w rankingu."
        )
    else:
        message = "Autoryzacja zakończyła się sukcesem. Twoje aktywności będą uwzględniane w rankingu."
    return _result_page("Konto zostało połączone", "✅", message)


@app.get("/auth-failed", response_class=HTMLResponse)
def auth_failed(provider: str = None, reason: str = None):
    label = _PROVIDER_LABELS.get((provider or "").lower()) or "dostawcy"
    if reason == "consents":
        message = (f"Konto {label} nie ma zaakceptowanych wszystkich wymaganych zgód. "
                   f"Zaakceptuj je w ustawieniach konta {label} i spróbuj ponownie.")
    else:
        message = f"Nie udało się połączyć konta {label}. Spróbuj ponownie."
    return _result_page("Nie udało się połączyć konta", "⚠️", message)


@app.get("/auth-cancelled", response_class=HTMLResponse)
def auth_cancelled(provider: str = None):
    label = _PROVIDER_LABELS.get((provider or "").lower())
    target = f"konta {label}" if label else "konta"
    return _result_page(
        "Autoryzacja anulowana",
        "⚠️",
        f"Nie udzielono zgody na połączenie {target}. Możesz spróbować ponownie.",
    )

# COROS MCP PoC: protected, read-only connectivity test
from coros_mcp import check_coros_connection

@app.get("/test/coros/connection")
def test_coros_connection(request: Request):
    secret = os.getenv("COROS_TEST_SECRET")
    if not secret:
        raise HTTPException(status_code=503, detail="Test authentication not configured")
    provided = request.headers.get("X-Test-Secret", "")
    if not hmac.compare_digest(provided, secret):
        raise HTTPException(status_code=401, detail="Unauthorized")
    return check_coros_connection()
