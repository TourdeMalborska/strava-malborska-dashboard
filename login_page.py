"""
Front page (/): sign in with the provider you already created an account with, or
create an account.

Sign-in buttons are plain links (GET /login/<provider>) with text-only labels, all
the same width. The official "Connect with Strava" artwork is only used on the
create-account page, where the user really is connecting Strava; here the label
is plain text ("Log in with Strava"), which Strava's brand guidelines allow.

Unknown accounts are NOT created here: they are sent to /signup (with its consent
step) instead.
"""

from html import escape
from typing import Optional

from site_style import BASE_CSS, FONTS_LINK

# (label, slug, brand colour). Only providers with a working OAuth flow can sign in.
LOGIN_PROVIDERS = [
    ("Strava", "strava", "#FC4C02"),
    ("COROS", "coros", "#000000"),
    ("Wahoo", "wahoo", "#1E73BE"),
    ("Polar", "polar", "#E4002B"),
    ("Hammerhead Karoo", "hammerhead", "#111827"),
]

TEXT = {
    "pl": {
        "html_lang": "pl",
        "title": "Tour de Malborska — Logowanie",
        "tagline": "Klubowy ranking kilometrów.",
        "heading": "Zaloguj się",
        "lead": "Zaloguj się kontem, z którym utworzyłeś(-aś) konto w Tour de Malborska.",
        "login": "Zaloguj przez",
        "or": "lub",
        "no_account": "Nie masz jeszcze konta?",
        "create": "Utwórz konto",
        "errors": {
            "not_registered": ("Nie znaleźliśmy konta Tour de Malborska powiązanego z tym logowaniem. "
                               "Najpierw utwórz konto."),
            "cancelled": "Logowanie zostało anulowane.",
            "failed": "Logowanie się nie powiodło. Spróbuj ponownie.",
        },
        "other_lang": ("English", "/?lang=en"),
    },
    "en": {
        "html_lang": "en",
        "title": "Tour de Malborska — Log in",
        "tagline": "The club's kilometre ranking.",
        "heading": "Log in",
        "lead": "Log in with the account you used to create your Tour de Malborska account.",
        "login": "Log in with",
        "or": "or",
        "no_account": "Don't have an account yet?",
        "create": "Create account",
        "errors": {
            "not_registered": ("We could not find a Tour de Malborska account for this login. "
                               "Please create an account first."),
            "cancelled": "Log-in was cancelled.",
            "failed": "Log-in failed. Please try again.",
        },
        "other_lang": ("Polski", "/?lang=pl"),
    },
}

_CSS = """
    .brand { text-align: center; margin: 28px 0 20px; }
    .brand h1 { font-family: 'Montserrat', sans-serif; font-size: 1.6rem; font-weight: 800; letter-spacing: -0.01em; margin: 0 0 6px; }
    .brand h1 .accent { color: var(--brand-red); }
    .brand p { margin: 0; color: var(--muted); font-size: 0.95rem; }
    .sep { display: flex; align-items: center; gap: 12px; margin: 18px 0; color: var(--muted); font-size: 0.8rem; text-transform: uppercase; }
    .sep::before, .sep::after { content: ""; flex: 1; height: 1px; background: var(--ring); }
    .create { text-align: center; }
    .create p { margin: 0 0 10px; color: var(--muted); font-size: 0.9rem; }
    .btn-outline { display: flex; align-items: center; justify-content: center; width: 100%; min-height: 56px; padding: 14px 18px;
                   border-radius: 12px; border: 2px solid var(--brand-red); background: #fff; color: var(--brand-red);
                   text-decoration: none; font-family: 'Montserrat', sans-serif; font-size: 1.02rem; font-weight: 700; }
    .btn-outline:hover { background: #fff5f4; }
"""


def render_login_page(lang: str = "pl", error: Optional[str] = None) -> str:
    lang = "en" if lang == "en" else "pl"
    t = TEXT[lang]
    other_label, other_href = t["other_lang"]
    qs = "?lang=en" if lang == "en" else ""

    notice = ""
    if error in t["errors"]:
        notice = f'<div class="notice" role="alert">{escape(t["errors"][error])}</div>'

    buttons = "\n        ".join(
        f'<a class="btn" href="/login/{slug}" style="--brand:{color}">'
        f'<span class="btn-label">{escape(t["login"])} {escape(label)}</span>'
        f'<span class="btn-arrow" aria-hidden="true">&rarr;</span></a>'
        for (label, slug, color) in LOGIN_PROVIDERS
    )

    return f"""<!DOCTYPE html>
<html lang="{t["html_lang"]}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#f44336">
  <meta name="robots" content="noindex">
  <title>{escape(t["title"])}</title>
  {FONTS_LINK}
  <style>{BASE_CSS}{_CSS}</style>
</head>
<body>
  <header class="topbar"><div class="org">Szkoła przy Malborskiej</div></header>
  <main class="wrap">
    <div class="brand">
      <h1>Tour de <span class="accent">Malborska</span></h1>
      <p>{escape(t["tagline"])}</p>
    </div>
    {notice}
    <section class="card" aria-labelledby="login-h">
      <h2 id="login-h">{escape(t["heading"])}</h2>
      <p class="lead">{escape(t["lead"])}</p>
      <div class="list">
        {buttons}
      </div>
    </section>
    <div class="sep">{escape(t["or"])}</div>
    <section class="create">
      <p>{escape(t["no_account"])}</p>
      <a class="btn-outline" href="/signup{qs}">{escape(t["create"])}</a>
    </section>
    <div class="footer">
      <a href="/support{qs}">{"Support &amp; privacy" if lang == "en" else "Wsparcie i prywatność"}</a> &middot;
      <a href="{escape(other_href, quote=True)}">{escape(other_label)}</a>
    </div>
  </main>
</body>
</html>"""
