"""
Signed-in athlete page (/me): two tabs.

  Individual  this month's totals + the athlete's latest rides
  Family      shown only when the athlete belongs to a family

Tabs are plain links (?tab=...), so no JavaScript is needed. Everything that comes
from a provider or from the user (activity names, sport types, family and member
names) is untrusted and escaped before it reaches the HTML.
"""

from html import escape
from typing import Any, Dict, List, Optional

from site_style import BASE_CSS, FONTS_LINK

PROVIDER_LABELS = {
    "strava": "Strava", "coros": "COROS", "wahoo": "Wahoo",
    "hammerhead": "Hammerhead", "garmin": "Garmin", "polar": "Polar",
}

TEXT = {
    "pl": {
        "html_lang": "pl",
        "title": "Tour de Malborska — Moje przejazdy",
        "hello": "Cześć",
        "logout": "Wyloguj",
        "tab_individual": "Indywidualnie",
        "tab_family": "Rodzina",
        "month": "Ten miesiąc",
        "km": "km rowerem",
        "hours": "godzin rowerem",
        "count": "aktywności",
        "rides": "Ostatnie aktywności",
        "no_rides": "Nie mamy jeszcze żadnych Twoich aktywności.",
        "counts": "Liczy się do rankingu",
        "not_counts": "Nie liczy się do rankingu",
        "manual": "ręcznie",
        "note": ("Dla Stravy widzimy szczegóły aktywności tylko z ostatnich 7 dni; starsze są "
                 "uwzględnione w sumach miesięcznych. Do rankingu liczą się tylko jazdy rowerem "
                 "na zewnątrz (bez trenażera i jazd wirtualnych)."),
        "family_members": "Członkowie rodziny",
        "class": "klasa",
        "family_stats": "Statystyki rodzinne",
        "family_stats_empty": "Statystyki rodzinne pojawią się tutaj, gdy zaznaczysz aktywności jako rodzinne.",
        "load_error": "Nie udało się wczytać wszystkich danych. Odśwież stronę za chwilę.",
        "other_lang": "English",
    },
    "en": {
        "html_lang": "en",
        "title": "Tour de Malborska — My rides",
        "hello": "Hi",
        "logout": "Sign out",
        "tab_individual": "Individual",
        "tab_family": "Family",
        "month": "This month",
        "km": "km cycled",
        "hours": "hours cycled",
        "count": "activities",
        "rides": "Latest activities",
        "no_rides": "We do not have any of your activities yet.",
        "counts": "Counts toward the ranking",
        "not_counts": "Does not count toward the ranking",
        "manual": "manual",
        "note": ("For Strava we only see activity details from the last 7 days; older ones are "
                 "included in the monthly totals. Only outdoor cycling counts toward the ranking "
                 "(no trainer or virtual rides)."),
        "family_members": "Family members",
        "class": "class",
        "family_stats": "Family statistics",
        "family_stats_empty": "Family statistics will appear here once you mark activities as family.",
        "load_error": "We could not load all your data. Please refresh in a moment.",
        "other_lang": "Polski",
    },
}

_PAGE_CSS = """
    .head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 22px 0 4px; }
    .head h1 { margin: 0; font-size: 1.3rem; }
    .tabs { display: flex; gap: 6px; margin: 14px 0; border-bottom: 2px solid var(--ring); }
    .tab { padding: 11px 16px; text-decoration: none; color: var(--muted); font-family: 'Montserrat', sans-serif;
           font-weight: 600; font-size: 0.92rem; border-bottom: 3px solid transparent; margin-bottom: -2px; }
    .tab.active { color: var(--text); border-bottom-color: var(--brand-red); }
    .stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; text-align: center; }
    .stat b { display: block; font-family: 'Montserrat', sans-serif; font-size: 1.5rem; font-weight: 800; }
    .stat span { color: var(--muted); font-size: 0.75rem; }
    .ride { padding: 12px 0; border-top: 1px solid var(--ring); }
    .ride:first-child { border-top: 0; padding-top: 0; }
    .ride .top { display: flex; justify-content: space-between; gap: 10px; font-weight: 500; }
    .ride .name { overflow-wrap: anywhere; }
    .ride .num { white-space: nowrap; font-variant-numeric: tabular-nums; }
    .ride .meta { margin-top: 4px; display: flex; flex-wrap: wrap; gap: 6px; align-items: center;
                  color: var(--muted); font-size: 0.78rem; }
    .chip { border-radius: 999px; padding: 2px 9px; font-size: 0.72rem; font-weight: 700; border: 1px solid var(--ring); }
    .chip.yes { color: var(--ok); border-color: #b7dcb9; background: #f3faf3; }
    .chip.no { color: var(--muted); background: #fafafa; }
    .members { list-style: none; margin: 0; padding: 0; }
    .members li { padding: 9px 0; border-top: 1px solid var(--ring); overflow-wrap: anywhere; }
    .members li:first-child { border-top: 0; }
    form.inline { margin: 0; }
"""


def _fmt_km(distance_m: Any) -> str:
    try:
        return f"{float(distance_m) / 1000.0:.1f} km"
    except (TypeError, ValueError):
        return "–"


def _fmt_time(seconds: Any) -> str:
    try:
        s = int(float(seconds))
    except (TypeError, ValueError):
        return "–"
    return f"{s // 3600}:{(s % 3600) // 60:02d}"


def _num(value: Any, default: str = "0") -> str:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    return str(int(f)) if f == int(f) else f"{f:.1f}"


def _ride(a: Dict[str, Any], t: Dict[str, str]) -> str:
    counted = bool(a.get("counted"))
    chip = (f'<span class="chip yes">{escape(t["counts"])}</span>' if counted
            else f'<span class="chip no">{escape(t["not_counts"])}</span>')
    manual = f'<span class="chip no">{escape(t["manual"])}</span>' if a.get("manual") is True else ""
    source = PROVIDER_LABELS.get(str(a.get("source") or "").lower(), str(a.get("source") or ""))
    name = a.get("activity_name") or a.get("sport_type") or "–"
    return f"""
      <div class="ride">
        <div class="top"><span class="name">{escape(str(name))}</span>
          <span class="num">{escape(_fmt_km(a.get("distance")))} · {escape(_fmt_time(a.get("moving_time")))}</span></div>
        <div class="meta"><span>{escape(str(a.get("activity_date") or ""))}</span>
          <span>{escape(source)}</span><span>{escape(str(a.get("sport_type") or ""))}</span>{chip}{manual}</div>
      </div>"""


def _individual(t: Dict[str, str], stats: Dict[str, Any], rides: List[Dict[str, Any]]) -> str:
    rows = "".join(_ride(a, t) for a in rides) or f'<p class="muted">{escape(t["no_rides"])}</p>'
    return f"""
    <div class="card">
      <h2>{escape(t["month"])}</h2>
      <div class="stats">
        <div class="stat"><b>{escape(_num(stats.get("cycling_km")))}</b><span>{escape(t["km"])}</span></div>
        <div class="stat"><b>{escape(_num(stats.get("cycling_hours")))}</b><span>{escape(t["hours"])}</span></div>
        <div class="stat"><b>{escape(_num(stats.get("activity_count")))}</b><span>{escape(t["count"])}</span></div>
      </div>
    </div>
    <div class="card">
      <h2>{escape(t["rides"])}</h2>
      {rows}
    </div>
    <p class="muted">{escape(t["note"])}</p>"""


def _family(t: Dict[str, str], family: Dict[str, Any]) -> str:
    items = "".join(
        f'<li>{escape(m.get("first_name", ""))} {escape(m.get("last_name", ""))}'
        f' <span class="muted">· {escape(t["class"])} {escape(m.get("class_name", ""))}</span></li>'
        for m in family.get("members", [])
    )
    return f"""
    <div class="card">
      <h2>{escape(family.get("family_name", ""))}</h2>
      <p class="muted" style="margin:0 0 6px">{escape(t["family_members"])}</p>
      <ul class="members">{items}</ul>
    </div>
    <div class="card">
      <h2>{escape(t["family_stats"])}</h2>
      <p class="muted" style="margin:0">{escape(t["family_stats_empty"])}</p>
    </div>"""


def render_me_page(
    lang: str,
    tab: str,
    athlete: Dict[str, Any],
    stats: Dict[str, Any],
    rides: List[Dict[str, Any]],
    family: Optional[Dict[str, Any]],
    load_error: bool = False,
) -> str:
    lang = "en" if lang == "en" else "pl"
    t = TEXT[lang]
    has_family = family is not None
    tab = "family" if (tab == "family" and has_family) else "individual"

    def href(which: str) -> str:
        return f"/me?tab={which}&amp;lang={lang}"

    tabs = f'<a class="tab{" active" if tab == "individual" else ""}" href="{href("individual")}">{escape(t["tab_individual"])}</a>'
    if has_family:
        tabs += f'<a class="tab{" active" if tab == "family" else ""}" href="{href("family")}">{escape(t["tab_family"])}</a>'

    other_lang = "pl" if lang == "en" else "en"
    notice = f'<div class="notice" role="alert">{escape(t["load_error"])}</div>' if load_error else ""
    body = _family(t, family) if tab == "family" else _individual(t, stats, rides)
    first = escape(str(athlete.get("firstname") or "").strip())

    return f"""<!DOCTYPE html>
<html lang="{t["html_lang"]}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#f44336">
  <meta name="robots" content="noindex">
  <title>{escape(t["title"])}</title>
  {FONTS_LINK}
  <style>{BASE_CSS}{_PAGE_CSS}</style>
</head>
<body>
  <header class="topbar"><div class="org">Szkoła przy Malborskiej</div></header>
  <main class="wrap">
    <div class="head">
      <h1>{escape(t["hello"])}{", " + first if first else ""}</h1>
      <form class="inline" method="post" action="/logout">
        <button class="btn-plain" type="submit">{escape(t["logout"])}</button>
      </form>
    </div>
    <nav class="tabs" aria-label="tabs">{tabs}</nav>
    {notice}
    {body}
    <div class="footer"><a href="/me?tab={tab}&amp;lang={other_lang}">{escape(t["other_lang"])}</a></div>
  </main>
</body>
</html>"""
