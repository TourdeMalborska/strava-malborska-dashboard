"""
Sign-in page. Athletes sign in with the provider they already connected; the
provider's OAuth proves who they are. Unknown accounts are NOT created here:
they are sent to the connect page (with its consent step) instead.
"""

from html import escape
from typing import Optional

from connect_page import PROVIDERS, _button
from site_style import BASE_CSS, FONTS_LINK

TEXT = {
    "pl": {
        "html_lang": "pl",
        "title": "Tour de Malborska — Logowanie",
        "heading": "Zaloguj się",
        "lead": ("Zaloguj się kontem, które wcześniej połączyłeś(-aś) z Tour de Malborska, "
                 "aby zobaczyć swoje przejazdy."),
        "connect": "Zaloguj przez",
        "soon": "Wkrótce",
        "new": "Nie masz jeszcze połączonego konta?",
        "new_link": "Połącz konto",
        "errors": {
            "not_registered": ("Nie znaleźliśmy połączonego konta Tour de Malborska dla tego konta. "
                               "Najpierw połącz je na stronie głównej."),
            "cancelled": "Logowanie zostało anulowane.",
            "failed": "Logowanie się nie powiodło. Spróbuj ponownie.",
        },
        "other_lang": ("English", "/login?lang=en"),
    },
    "en": {
        "html_lang": "en",
        "title": "Tour de Malborska — Sign in",
        "heading": "Sign in",
        "lead": ("Sign in with the account you connected to Tour de Malborska "
                 "to see your rides."),
        "connect": "Sign in with",
        "soon": "Soon",
        "new": "No connected account yet?",
        "new_link": "Connect an account",
        "errors": {
            "not_registered": ("We could not find a connected Tour de Malborska account for this login. "
                               "Please connect it on the main page first."),
            "cancelled": "Sign-in was cancelled.",
            "failed": "Sign-in failed. Please try again.",
        },
        "other_lang": ("Polski", "/login?lang=pl"),
    },
}

# Only providers with a working OAuth flow can be used to sign in.
_LOGIN_PROVIDERS = {"strava", "coros", "wahoo", "hammerhead"}


def render_login_page(lang: str = "pl", error: Optional[str] = None) -> str:
    lang = "en" if lang == "en" else "pl"
    t = TEXT[lang]
    other_label, other_href = t["other_lang"]

    notice = ""
    if error in t["errors"]:
        notice = f'<div class="notice" role="alert">{escape(t["errors"][error])}</div>'

    buttons = "\n        ".join(
        _button(label, color, f"/login/{slug}", "live", t, slug)
        for (label, slug, _path, color, status) in PROVIDERS
        if slug in _LOGIN_PROVIDERS and status == "live"
    )
    new_href = "/?lang=en" if lang == "en" else "/"

    return f"""<!DOCTYPE html>
<html lang="{t["html_lang"]}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#f44336">
  <meta name="robots" content="noindex">
  <title>{escape(t["title"])}</title>
  {FONTS_LINK}
  <style>{BASE_CSS}</style>
</head>
<body>
  <header class="topbar"><div class="org">Szkoła przy Malborskiej</div></header>
  <main class="wrap">
    <h1>{escape(t["heading"])}</h1>
    <p class="lead">{escape(t["lead"])}</p>
    {notice}
    <form class="card" method="get" action="/login">
      <div class="list">
        {buttons}
      </div>
    </form>
    <p class="muted">{escape(t["new"])} <a href="{new_href}">{escape(t["new_link"])}</a></p>
    <div class="footer"><a href="{escape(other_href, quote=True)}">{escape(other_label)}</a></div>
  </main>
</body>
</html>"""
