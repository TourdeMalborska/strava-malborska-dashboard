"""
"Your details" step of account creation, for providers that expose no name or sex.

Flow: /signup (consent + provider buttons) -> /signup/<provider> (this page) ->
POST /auth/<provider> (validates, saves the entry with the OAuth state) -> the
provider's OAuth screen -> callback -> family step.

Today only Hammerhead needs it. Garmin has no OAuth flow in the app yet; when it
does, add it to PROFILE_PROVIDERS and give it a POST /auth/garmin route.
"""

from html import escape
from typing import Optional

from site_style import BASE_CSS, FONTS_LINK

# provider slug -> (display name, POST target that starts its OAuth flow)
PROFILE_PROVIDERS = {
    "hammerhead": ("Hammerhead Karoo", "/auth/hammerhead"),
}

TEXT = {
    "pl": {
        "html_lang": "pl",
        "title": "Tour de Malborska — Twoje dane",
        "heading": "Twoje dane do rankingu",
        "lead": ("{name} nie udostępnia imienia ani płci. Podaj je poniżej, aby pojawić się w "
                 "rankingu. Za chwilę przejdziesz do {name}, aby zatwierdzić dostęp."),
        "error": "Podaj imię, nazwisko i płeć (lub wybierz „Wolę nie podawać”).",
        "first_name": "Imię",
        "last_name": "Nazwisko",
        "sex": "Płeć",
        "sex_options": [("", "Wybierz…"), ("F", "Kobieta"), ("M", "Mężczyzna"), ("N", "Wolę nie podawać")],
        "next": "Dalej do {name}",
        "back": "Wstecz",
    },
    "en": {
        "html_lang": "en",
        "title": "Tour de Malborska — Your details",
        "heading": "Your ranking details",
        "lead": ("{name} does not share your name or sex. Enter them below to appear in the "
                 "ranking. Next you will go to {name} to approve access."),
        "error": "Enter your first name, last name and sex (or choose “Prefer not to say”).",
        "first_name": "First name",
        "last_name": "Last name",
        "sex": "Sex",
        "sex_options": [("", "Select…"), ("F", "Female"), ("M", "Male"), ("N", "Prefer not to say")],
        "next": "Continue to {name}",
        "back": "Back",
    },
}

_CSS = """
    label { display: block; font-size: 0.82rem; font-weight: 500; margin: 12px 0 4px; }
    input, select { width: 100%; padding: 12px; font: inherit; font-size: 1rem; border: 1px solid var(--ring);
                    border-radius: 10px; background: #fff; color: var(--text); }
    .actions { display: flex; flex-direction: column; gap: 12px; margin-top: 18px; }
    .go { display: flex; align-items: center; justify-content: center; width: 100%; min-height: 54px; padding: 14px 18px;
          border-radius: 12px; border: none; background: var(--brand-red); color: #fff; cursor: pointer;
          font-family: 'Montserrat', sans-serif; font-size: 1rem; font-weight: 600; appearance: none; -webkit-appearance: none; }
    .back { text-align: center; color: var(--muted); font-size: 0.9rem; }
    .back a { color: var(--muted); }
"""


def render_profile_page(provider: str, lang: str = "pl", error: bool = False) -> Optional[str]:
    """HTML for /signup/<provider>, or None if the provider needs no extra details."""
    if provider not in PROFILE_PROVIDERS:
        return None
    name, post_to = PROFILE_PROVIDERS[provider]
    lang = "en" if lang == "en" else "pl"
    t = TEXT[lang]
    notice = f'<div class="notice" role="alert">{escape(t["error"])}</div>' if error else ""
    options = "".join(
        f'<option value="{escape(v, quote=True)}">{escape(label)}</option>' for (v, label) in t["sex_options"]
    )
    back_href = "/signup?lang=en" if lang == "en" else "/signup"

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
    <h1>{escape(t["heading"])}</h1>
    <p class="lead">{escape(t["lead"].format(name=name))}</p>
    {notice}
    <form class="card" method="post" action="{escape(post_to, quote=True)}">
      <label for="first_name">{escape(t["first_name"])}</label>
      <input id="first_name" name="first_name" type="text" maxlength="50" autocomplete="given-name" required>
      <label for="last_name">{escape(t["last_name"])}</label>
      <input id="last_name" name="last_name" type="text" maxlength="50" autocomplete="family-name" required>
      <label for="sex">{escape(t["sex"])}</label>
      <select id="sex" name="sex" required>{options}</select>
      <input type="hidden" name="consent" value="1">
      <input type="hidden" name="lang" value="{t["html_lang"]}">
      <div class="actions">
        <button class="go" type="submit">{escape(t["next"].format(name=name))}</button>
        <div class="back"><a href="{escape(back_href, quote=True)}">{escape(t["back"])}</a></div>
      </div>
    </form>
  </main>
</body>
</html>"""
