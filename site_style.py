"""Shared look for the signed-in pages (login, /me). Same branding as the connect page."""

FONTS_LINK = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@500;600;700;800'
    '&family=Roboto:wght@400;500;700&display=swap" rel="stylesheet">'
)

BASE_CSS = """
    :root { --brand-red: #f44336; --brand-gold: #ffd740; --page: #fafafa; --card: #fff;
            --text: #212121; --muted: #6b6b6b; --ring: #e6e6e6; --ok: #2e7d32; }
    * { box-sizing: border-box; }
    html, body { margin: 0; padding: 0; }
    body { min-height: 100svh; font-family: 'Roboto', -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
           color: var(--text); background: var(--page); display: flex; flex-direction: column;
           align-items: center; padding: 0 16px max(28px, env(safe-area-inset-bottom)); }
    .topbar { width: 100%; background: var(--brand-red); border-bottom: 4px solid var(--brand-gold);
              padding: max(16px, env(safe-area-inset-top)) 20px 16px; display: flex; justify-content: center; }
    .topbar .org { max-width: 520px; width: 100%; color: #fff; text-align: center; font-family: 'Montserrat', sans-serif;
                   font-weight: 700; font-size: 0.82rem; letter-spacing: 0.02em; text-transform: uppercase; opacity: 0.95; }
    .wrap { width: 100%; max-width: 520px; margin: 0 auto; }
    h1 { font-family: 'Montserrat', sans-serif; font-size: 1.5rem; font-weight: 800; margin: 24px 0 6px; }
    h2 { font-family: 'Montserrat', sans-serif; font-size: 1.05rem; font-weight: 700; margin: 0 0 8px; }
    .lead { margin: 0 0 16px; color: var(--muted); font-size: 0.92rem; line-height: 1.5; }
    .card { background: var(--card); border: 1px solid var(--ring); border-radius: 18px; padding: 16px;
            box-shadow: 0 6px 24px rgba(0,0,0,0.06); margin-bottom: 14px; }
    .notice { background: #fff3f2; border: 1px solid #f5c2be; color: #8a1f17; border-radius: 10px;
              padding: 10px 12px; font-size: 0.85rem; line-height: 1.4; margin: 0 0 14px; }
    .muted { color: var(--muted); font-size: 0.85rem; line-height: 1.5; }
    .list { display: flex; flex-direction: column; gap: 12px; }
    .btn { display: flex; align-items: center; justify-content: space-between; gap: 12px; width: 100%;
           padding: 16px 18px; border-radius: 12px; border: none; background: var(--brand); color: #fff;
           text-decoration: none; font-family: 'Montserrat', sans-serif; font-size: 1.02rem; font-weight: 600;
           line-height: 1; min-height: 56px; -webkit-tap-highlight-color: transparent; }
    button.btn { appearance: none; -webkit-appearance: none; cursor: pointer; text-align: left; }
    .btn:hover { filter: brightness(1.08); }
    .btn-arrow { font-size: 1.15rem; opacity: 0.9; }
    .btn-strava { appearance: none; -webkit-appearance: none; background: none; border: 0; padding: 0; margin: 0;
                  cursor: pointer; display: block; line-height: 0; width: fit-content; }
    .btn-strava img { display: block; height: 48px; width: auto; }
    .btn-plain { display: inline-flex; align-items: center; justify-content: center; min-height: 44px; padding: 10px 16px;
                 border-radius: 10px; border: 1px solid var(--ring); background: #fff; color: var(--text);
                 font-family: 'Montserrat', sans-serif; font-size: 0.9rem; font-weight: 600; cursor: pointer;
                 text-decoration: none; }
    .footer { margin-top: 18px; text-align: center; color: var(--muted); font-size: 0.78rem; line-height: 1.8; }
    .footer a { color: var(--brand-red); text-decoration: none; }
"""
