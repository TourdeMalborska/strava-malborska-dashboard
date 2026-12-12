"""
"Create a family" page, shown right after a provider authorization.

The parent enters a family name and 1..MAX_MEMBERS members (first name, last
name, class). Three buttons share one <form>: Create (default, first in DOM so
Enter submits it), Add member (re-renders with one more row, no JavaScript) and
Cancel (no family is created; the athlete stays individual).

Same look as the connect page. Polish (default) and English (?lang=en).
Everything echoed back into the HTML is escaped.
"""

from html import escape
from typing import Dict, List, Optional

import family as fam

TEXT = {
    "pl": {
        "html_lang": "pl",
        "title": "Tour de Malborska — Rodzina",
        "heading": "Utwórz rodzinę",
        "intro": ("Dodaj członków swojej rodziny, aby ich kilometry mogły liczyć się do wspólnych "
                  "statystyk rodzinnych. Możesz też pominąć ten krok i zostać w rankingu indywidualnym."),
        "error": ("Sprawdź formularz: podaj nazwę rodziny oraz imię, nazwisko i klasę każdej dodanej "
                  "osoby (klasa do 28 znaków)."),
        "save_error": "Nie udało się zapisać rodziny. Spróbuj ponownie za chwilę.",
        "family_name": "Nazwa rodziny",
        "family_name_ph": "np. Kowalscy",
        "member": "Członek rodziny",
        "first_name": "Imię",
        "last_name": "Nazwisko",
        "class_name": "Klasa",
        "class_ph": "np. 5K",
        "class_select": "Wybierz…",
        "add": "Dodaj kolejną osobę",
        "create": "Utwórz rodzinę",
        "cancel": "Anuluj, zostaję bez rodziny",
        "note": ("Te dane służą wyłącznie do statystyk rodzinnych w rankingu "
                 "i zostaną usunięte razem z Twoimi danymi."),
        "other_lang": ("English", "/family?lang=en"),
    },
    "en": {
        "html_lang": "en",
        "title": "Tour de Malborska — Family",
        "heading": "Create a family",
        "intro": ("Add your family members so their kilometres can count towards shared family "
                  "statistics. You can also skip this step and stay in the individual ranking."),
        "error": ("Please check the form: enter a family name and the first name, last name and class "
                  "of every person you add (class up to 28 characters)."),
        "save_error": "We could not save the family. Please try again in a moment.",
        "family_name": "Family name",
        "family_name_ph": "e.g. Smith",
        "member": "Family member",
        "first_name": "First name",
        "last_name": "Last name",
        "class_name": "Class",
        "class_ph": "e.g. 5K",
        "class_select": "Select…",
        "add": "Add another person",
        "create": "Create family",
        "cancel": "Cancel, stay without a family",
        "note": ("This data is used only for family statistics in the ranking "
                 "and is deleted together with your data."),
        "other_lang": ("Polski", "/family?lang=pl"),
    },
}


def _class_input(i: int, value: str, t: Dict[str, str]) -> str:
    required = " required" if i == 1 else ""
    options = fam.CLASS_OPTIONS
    if options:  # drop-down placeholder: active once CLASS_OPTIONS is set
        opts = [f'<option value="">{escape(t["class_select"])}</option>']
        for o in options:
            sel = " selected" if o == value else ""
            opts.append(f'<option value="{escape(o, quote=True)}"{sel}>{escape(o)}</option>')
        return f'<select id="class_name_{i}" name="class_name_{i}"{required}>{"".join(opts)}</select>'
    return (f'<input id="class_name_{i}" name="class_name_{i}" type="text" '
            f'maxlength="{fam.MAX_CLASS_LEN}" placeholder="{escape(t["class_ph"], quote=True)}" '
            f'value="{escape(value, quote=True)}"{required}>')


def _member_row(i: int, m: Dict[str, str], t: Dict[str, str]) -> str:
    required = " required" if i == 1 else ""
    return f"""
      <fieldset class="member">
        <legend>{escape(t["member"])} {i}</legend>
        <label for="first_name_{i}">{escape(t["first_name"])}</label>
        <input id="first_name_{i}" name="first_name_{i}" type="text" maxlength="{fam.MAX_NAME_LEN}"
               value="{escape(m.get("first_name", ""), quote=True)}"{required}>
        <label for="last_name_{i}">{escape(t["last_name"])}</label>
        <input id="last_name_{i}" name="last_name_{i}" type="text" maxlength="{fam.MAX_NAME_LEN}"
               value="{escape(m.get("last_name", ""), quote=True)}"{required}>
        <label for="class_name_{i}">{escape(t["class_name"])}</label>
        {_class_input(i, m.get("class_name", ""), t)}
      </fieldset>"""


def render_family_page(
    lang: str = "pl",
    family_name: str = "",
    members: Optional[List[Dict[str, str]]] = None,
    error: Optional[str] = None,
) -> str:
    """error: None, "invalid" (validation) or "save" (database failure)."""
    lang = "en" if lang == "en" else "pl"
    t = TEXT[lang]
    members = list(members or [])[: fam.MAX_MEMBERS] or [{}]
    other_label, other_href = t["other_lang"]

    notice = ""
    if error:
        msg = t["save_error"] if error == "save" else t["error"]
        notice = f'<div class="notice" role="alert">{escape(msg)}</div>'

    rows = "".join(_member_row(i, m, t) for i, m in enumerate(members, start=1))
    add_button = ""
    if len(members) < fam.MAX_MEMBERS:
        add_button = (f'<button class="btn btn--ghost" type="submit" formaction="/family/add" '
                      f'formnovalidate>{escape(t["add"])}</button>')

    return f"""<!DOCTYPE html>
<html lang="{t["html_lang"]}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#f44336">
  <meta name="robots" content="noindex">
  <title>{escape(t["title"])}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@500;600;700;800&family=Roboto:wght@400;500;700&display=swap" rel="stylesheet">
  <style>
    :root {{ --brand-red: #f44336; --brand-gold: #ffd740; --page: #fafafa; --card: #fff;
            --text: #212121; --muted: #6b6b6b; --ring: #e6e6e6; }}
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; }}
    body {{ min-height: 100svh; font-family: 'Roboto', -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
           color: var(--text); background: var(--page); display: flex; flex-direction: column;
           align-items: center; padding: 0 20px max(28px, env(safe-area-inset-bottom)); }}
    .topbar {{ width: 100%; background: var(--brand-red); border-bottom: 4px solid var(--brand-gold);
              padding: max(16px, env(safe-area-inset-top)) 20px 16px; display: flex; justify-content: center; }}
    .topbar .org {{ max-width: 440px; width: 100%; color: #fff; text-align: center; font-family: 'Montserrat', sans-serif;
                   font-weight: 700; font-size: 0.82rem; letter-spacing: 0.02em; text-transform: uppercase; opacity: 0.95; }}
    .wrap {{ width: 100%; max-width: 440px; margin: 0 auto; }}
    h1 {{ font-family: 'Montserrat', sans-serif; font-size: 1.5rem; font-weight: 800; margin: 26px 0 8px; text-align: center; }}
    .intro {{ margin: 0 0 18px; color: var(--muted); font-size: 0.92rem; line-height: 1.5; text-align: center; }}
    .card {{ background: var(--card); border: 1px solid var(--ring); border-radius: 18px; padding: 18px; box-shadow: 0 6px 24px rgba(0,0,0,0.06); }}
    .notice {{ background: #fff3f2; border: 1px solid #f5c2be; color: #8a1f17; border-radius: 10px; padding: 10px 12px; font-size: 0.85rem; line-height: 1.4; margin-bottom: 14px; }}
    label {{ display: block; font-size: 0.82rem; font-weight: 500; margin: 10px 0 4px; }}
    input, select {{ width: 100%; padding: 11px 12px; font: inherit; font-size: 1rem; border: 1px solid var(--ring); border-radius: 10px; background: #fff; color: var(--text); }}
    fieldset.member {{ margin: 16px 0 0; padding: 4px 12px 14px; border: 1px solid var(--ring); border-radius: 12px; background: #fcfcfc; }}
    fieldset.member legend {{ font-family: 'Montserrat', sans-serif; font-size: 0.85rem; font-weight: 700; padding: 0 6px; }}
    .actions {{ display: flex; flex-direction: column; gap: 12px; margin-top: 18px; }}
    .btn {{ display: flex; align-items: center; justify-content: center; width: 100%; min-height: 54px; padding: 14px 18px;
           border-radius: 12px; border: none; background: var(--brand-red); color: #fff; cursor: pointer;
           font-family: 'Montserrat', sans-serif; font-size: 1rem; font-weight: 600; appearance: none; -webkit-appearance: none; }}
    .btn--ghost {{ background: #fff; color: var(--text); border: 1px solid var(--ring); }}
    .btn--link {{ background: none; border: none; color: var(--muted); min-height: 44px; font-weight: 500; text-decoration: underline; }}
    .note {{ margin: 14px 0 0; color: var(--muted); font-size: 0.8rem; line-height: 1.45; text-align: center; }}
    .footer {{ margin-top: 22px; text-align: center; font-size: 0.78rem; }}
    .footer a {{ color: var(--brand-red); text-decoration: none; }}
  </style>
</head>
<body>
  <header class="topbar"><div class="org">Szkoła przy Malborskiej</div></header>
  <main class="wrap">
    <h1>{escape(t["heading"])}</h1>
    <p class="intro">{escape(t["intro"])}</p>
    {notice}
    <form class="card" method="post" action="/family">
      <label for="family_name">{escape(t["family_name"])}</label>
      <input id="family_name" name="family_name" type="text" maxlength="{fam.MAX_FAMILY_NAME_LEN}"
             placeholder="{escape(t["family_name_ph"], quote=True)}" value="{escape(family_name, quote=True)}" required>
      {rows}
      <input type="hidden" name="lang" value="{t["html_lang"]}">
      <input type="hidden" name="rows" value="{len(members)}">
      <div class="actions">
        <button class="btn" type="submit">{escape(t["create"])}</button>
        {add_button}
        <button class="btn btn--link" type="submit" formaction="/family/cancel" formnovalidate>{escape(t["cancel"])}</button>
      </div>
      <p class="note">{escape(t["note"])}</p>
    </form>
    <div class="footer"><a href="{escape(other_href, quote=True)}">{escape(other_label)}</a></div>
  </main>
</body>
</html>"""
