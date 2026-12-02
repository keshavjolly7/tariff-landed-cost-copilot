"""Local visual theme for the Streamlit app. No classification logic."""
from __future__ import annotations

import base64
import html
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"
CSS_PATH = ASSETS / "app.css"
HERO_SVG = ASSETS / "hero-port.svg"
MARK_SVG = ASSETS / "mark-ship.svg"

FLAGS = {"CN": "🇨🇳", "MX": "🇲🇽", "CA": "🇨🇦"}


def _data_uri(path: Path, mime: str) -> str:
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def stylesheet() -> str:
    css = CSS_PATH.read_text(encoding="utf-8")
    if HERO_SVG.exists():
        uri = _data_uri(HERO_SVG, "image/svg+xml")
        css = css.replace("var(--hero-bg)", f'url("{uri}")')
    return css


def hero_html() -> str:
    mark = MARK_SVG.read_text(encoding="utf-8") if MARK_SVG.exists() else ""
    return f"""
<div class="hero">
  <div class="hero-row">
    <div class="hero-mark" aria-hidden="true">{mark}</div>
    <div>
      <h1>Tariff &amp; Landed-Cost Copilot</h1>
      <p class="sub">Find the tariff code. Compare the true cost by country.</p>
      <p class="fine">Official USITC rates and real CBP CROSS rulings. Decision support, not customs or legal advice.</p>
    </div>
  </div>
</div>
"""


def kpi_html(n_rulings: int, first: str, last: str, top3_8: str | None, effective: str) -> str:
    acc = html.escape(top3_8) if top3_8 else "—"
    acc_sub = "Held-out test, 8-digit duty line" if top3_8 else "Run the accuracy script to fill this"
    return f"""
<div class="kpi-row">
  <div class="kpi">
    <div class="kpi-label">CBP rulings indexed</div>
    <div class="kpi-value">{n_rulings:,}</div>
    <div class="kpi-sub">{html.escape(first)} to {html.escape(last)}</div>
  </div>
  <div class="kpi">
    <div class="kpi-label">Accuracy, top-3</div>
    <div class="kpi-value">{acc}</div>
    <div class="kpi-sub">{acc_sub}</div>
  </div>
  <div class="kpi">
    <div class="kpi-label">Tariff data effective</div>
    <div class="kpi-value">{html.escape(effective)}</div>
    <div class="kpi-sub">Official USITC Harmonized Tariff Schedule</div>
  </div>
</div>
"""


def step_heading(num: str, title: str) -> str:
    return f'<div class="step-h"><span class="step-num">STEP {html.escape(num)}</span><span class="step-title">{html.escape(title)}</span></div>'


def section_label(title: str, help_text: str = "") -> str:
    help_html = f'<p class="section-help">{html.escape(help_text)}</p>' if help_text else ""
    return f'<div class="section-label">{html.escape(title)}</div>{help_html}'


def badge(kind: str, title: str, body: str) -> str:
    cls = {"ok": "badge-ok", "bad": "badge-bad", "review": "badge-review"}[kind]
    return f'<div class="{cls}"><div><b>{html.escape(title)}</b> {html.escape(body)}</div></div>'


def code_cards_html(suggestions: list[dict], pct) -> str:
    cards = []
    for i, s in enumerate(suggestions[:3], start=1):
        featured = " featured" if i == 1 else ""
        rank = "Top suggestion" if i == 1 else f"Alternative {i}"
        conf = float(s.get("score") or 0)
        width = max(0, min(100, conf * 100))
        cites = ", ".join(html.escape(r["ruling_number"]) for r in (s.get("rulings") or [])[:3]) or "—"
        cards.append(
            f"""
<div class="code-card{featured}">
  <div class="rank">{html.escape(rank)}</div>
  <div class="hts">{html.escape(s.get("hts") or "")}</div>
  <div class="duty-line">Duty line (8-digit): {html.escape(s.get("hts8") or "")}</div>
  <div class="meter" aria-hidden="true"><span style="width:{width:.1f}%"></span></div>
  <div class="meter-lab">{html.escape(pct(conf))} confidence</div>
  <div class="support">{int(s.get("support") or 0)} supporting ruling(s). {cites}</div>
</div>"""
        )
    return '<div class="code-grid">' + "".join(cards) + "</div>"


def cost_cards_html(countries: list[dict], money) -> str:
    computable = [c for c in countries if c.get("computable") and c.get("landed_cost") is not None]
    cheapest = min((c["landed_cost"] for c in computable), default=None)
    cards = []
    for c in countries:
        origin = c.get("origin") or ""
        flag = FLAGS.get(origin, "")
        is_best = cheapest is not None and c.get("computable") and c.get("landed_cost") == cheapest
        cls = " cheapest" if is_best else ""
        ribbon = '<span class="ribbon">Lowest landed cost</span>' if is_best else ""
        landed = money(c.get("landed_cost")) or "—"
        duty = money(c.get("duty")) or "—"
        note = c.get("treatment_note") or c.get("reason") or ""
        rate = c.get("rate_raw") or ""
        if len(rate) > 28 and rate.lower().startswith("free"):
            rate = "Free"
        rate_bit = f"{html.escape(rate)}. " if rate else ""
        cards.append(
            f"""
<div class="cost-card{cls}">
  <div class="cost-top">
    <div class="cost-name"><span class="flag">{flag}</span>{html.escape(c.get("origin_name") or origin)}</div>
    {ribbon}
  </div>
  <div class="landed">{html.escape(landed)}</div>
  <div class="duty-amt">Duty {html.escape(duty)}</div>
  <div class="rate-note">{rate_bit}{html.escape(note)}</div>
</div>"""
        )
    return '<div class="cost-grid">' + "".join(cards) + "</div>"


def rulings_html(items: list[dict]) -> str:
    lis = []
    for r in items:
        num = html.escape(r.get("ruling_number") or "")
        url = html.escape(r.get("source_url") or f"https://rulings.cbp.gov/ruling/{r.get('ruling_number')}", quote=True)
        date = html.escape(r.get("ruling_date") or "")
        subj = html.escape((r.get("subject") or "")[:140])
        lis.append(
            f'<li><a href="{url}" target="_blank" rel="noopener">{num}</a> '
            f'<span class="ruling-date">{date}</span> — {subj}</li>'
        )
    return '<ul class="ruling-list">' + "".join(lis) + "</ul>"


def about_html(schedule_title: str, effective: str, n: int, first: str, last: str) -> str:
    return f"""
<div class="about-grid">
  <div class="about-card">
    <h3>Tariff rates</h3>
    <p>U.S. International Trade Commission Harmonized Tariff Schedule ({html.escape(schedule_title)}, effective {html.escape(effective)}). U.S. government work; cite USITC.</p>
  </div>
  <div class="about-card">
    <h3>Classification precedent</h3>
    <p>{n:,} CBP CROSS New York ruling letters issued {html.escape(first)} to {html.escape(last)} that name one clear tariff code. U.S. government work; cite U.S. Customs and Border Protection. Letters were collected through the public AMCROSS export and checked against the official CBP ruling API on a sample.</p>
  </div>
  <div class="about-card">
    <h3>How a suggestion is made</h3>
    <p>The app finds the most similar past rulings by word overlap, lets them vote for a code, and adds a small bonus when the official HTS article text also matches. Every suggestion cites the rulings behind it.</p>
  </div>
  <div class="about-card">
    <h3>This is not legal or customs advice</h3>
    <p>A CBP ruling is binding only for the requestor and the merchandise described in that letter. Always confirm the current HTS and any extra duties with a licensed broker or CBP. Base Column 1 and USMCA special rates only; Section 301 duties, Section 232 duties, IEEPA tariffs and AD/CVD duties are not included.</p>
  </div>
</div>
"""
