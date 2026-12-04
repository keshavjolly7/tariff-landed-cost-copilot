"""Local visual theme for the Streamlit app. No classification logic."""
from __future__ import annotations

import base64
import html
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"
CSS_PATH = ASSETS / "app.css"
HERO_JPG = ASSETS / "hero-port.jpg"
LANE_SVG = ASSETS / "shipping-lanes.svg"

FLAGS = {"CN": "🇨🇳", "MX": "🇲🇽", "CA": "🇨🇦", "IN": "🇮🇳", "VN": "🇻🇳"}

# Extra-duty rows on the duty sheet, in display order: (row label, rule_id prefixes).
EXTRA_GROUPS = [
    ("Section 232 metals", ("S232_METAL",)),
    ("Section 301 China lists", ("CN301_L", "CN301R_")),
    ("Section 301 forced labor", ("FL301_",)),
    ("Section 338 (Canada)", ("CA338",)),
    ("Other Section 232 (review)", ("S232_AUTOS", "S232_WOOD", "S232_TRUCKS", "S232_SEMI", "S232_PHARMA", "S232_DRONE")),
]

PHOTO_CREDIT_SHORT = (
    "Banner photograph: Port of Long Beach / Los Angeles, Charles Csavossy, "
    "U.S. Customs and Border Protection, 2 November 2006. U.S. government work, "
    "public domain (17 U.S.C. § 105)."
)
PHOTO_COMMONS_URL = "https://commons.wikimedia.org/wiki/File:Port_of_Long_Beach,_California_-4.jpg"


def _data_uri(path: Path, mime: str) -> str:
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def stylesheet() -> str:
    css = CSS_PATH.read_text(encoding="utf-8")
    if HERO_JPG.exists():
        uri = _data_uri(HERO_JPG, "image/jpeg")
        css = css.replace("var(--hero-bg)", f'url("{uri}")')
    return css


def hero_html() -> str:
    return """
<div class="hero">
  <div class="hero-row">
    <h1>Tariff &amp; Landed-Cost Copilot</h1>
    <p class="sub">Find the tariff code. Compare the landed cost by country.</p>
    <p class="fine">Official USITC rates and real CBP CROSS rulings. Decision support, not customs or legal advice.</p>
    <p class="fine">Unofficial tool, styled like a customs entry summary. Not a CBP or U.S. government product.</p>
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


def form_header_html() -> str:
    return """
<div class="entry-head">
  <div class="entry-head-top">
    <div>
      <div class="entry-kicker">Unofficial entry worksheet</div>
      <div class="entry-title">Classification and landed-cost comparison</div>
    </div>
    <div class="entry-stamp">Unofficial<br>Not a CBP form</div>
  </div>
  <p class="entry-disclaimer">Styled like a customs entry summary (CBP Form 7501). This is not a CBP form and not an official U.S. government product. Compares China, Mexico, Canada, India and Vietnam from official base rates plus the extra duties in the dated table.</p>
</div>
"""


def field_label(num: str, title: str) -> str:
    return (
        f'<div class="fbox-h"><span class="fnum">{html.escape(num)}</span>'
        f'<span class="flab">{html.escape(title)}</span></div>'
    )


def display_fields_html(hts: str | None) -> str:
    if hts:
        hts_html = f'<div class="dbox-v hts">{html.escape(hts)}</div>'
    else:
        hts_html = '<div class="dbox-v blank">Run the worksheet to fill this field.</div>'
    return f"""
<div class="display-grid">
  <div class="dbox">
    <div class="fbox-h"><span class="fnum">7</span><span class="flab">HTS no. (suggested)</span></div>
    {hts_html}
  </div>
  <div class="dbox">
    <div class="fbox-h"><span class="fnum">8</span><span class="flab">Countries of origin compared</span></div>
    <div class="dbox-v">China · Mexico · Canada · India · Vietnam</div>
  </div>
</div>
"""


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
        share = s.get("ruling_share")
        same_scale = share is not None and abs(float(share) - conf) < 0.00051
        meter_lab = "share of similar rulings" if same_scale else "score"
        width = max(0, min(100, conf * 100))
        cites = ", ".join(html.escape(r["ruling_number"]) for r in (s.get("rulings") or [])[:3]) or "—"
        cards.append(
            f"""
<div class="code-card{featured}">
  <div class="rank">{html.escape(rank)}</div>
  <div class="hts">{html.escape(s.get("hts") or "")}</div>
  <div class="duty-line">Duty line (8-digit): {html.escape(s.get("hts8") or "")}</div>
  <div class="meter" aria-hidden="true"><span style="width:{width:.1f}%"></span></div>
  <div class="meter-lab">{html.escape(pct(conf))} {meter_lab}</div>
  <div class="support">{int(s.get("support") or 0)} supporting ruling(s). {cites}</div>
</div>"""
        )
    return '<div class="code-grid">' + "".join(cards) + "</div>"


def _rate_label(country: dict) -> str:
    rate = country.get("rate_raw") or ""
    if len(rate) > 28 and rate.lower().startswith("free"):
        return "Free"
    return rate


def has_pending_extra(countries: list[dict]) -> bool:
    """True if any country has an extra-duty line marked needs_review that is not in its total."""
    for c in countries or []:
        for ln in c.get("extra_lines") or []:
            if ln.get("status") == "needs_review":
                return True
    return False


def lowest_label(countries: list[dict]) -> str:
    return "Lowest of the duties added" if has_pending_extra(countries) else "Lowest landed cost"


def duty_sheet_html(costs: dict, money, description: str = "") -> str:
    countries = list(costs.get("countries") or [])
    computable = [c for c in countries if c.get("computable") and c.get("landed_cost") is not None]
    cheapest = min((c["landed_cost"] for c in computable), default=None)
    ev = costs.get("entered_value")
    freight = costs.get("freight")
    insurance = costs.get("insurance")
    fees = costs.get("other_fees")

    def cell(text: str, best: bool = False, extra: str = "") -> str:
        cls = "best" if best else ""
        return f'<td class="{cls}">{html.escape(text)}{extra}</td>'

    heads = ['<th>Line</th>']
    for c in countries:
        is_best = cheapest is not None and c.get("computable") and c.get("landed_cost") == cheapest
        flag = FLAGS.get(c.get("origin") or "", "")
        name = html.escape(c.get("origin_name") or c.get("origin") or "")
        cls = "best" if is_best else ""
        ribbon = f' <span class="ribbon">{lowest_label(countries)}</span>' if is_best else ""
        heads.append(
            f'<th class="{cls}"><span class="flag">{flag}</span>{name}{ribbon}</th>'
        )

    def line(label: str, values: list[str], total: bool = False) -> str:
        cls = ' class="line-total"' if total else ""
        cells = []
        for c, val in zip(countries, values):
            is_best = cheapest is not None and c.get("computable") and c.get("landed_cost") == cheapest
            cells.append(cell(val, best=is_best and total))
        return f"<tr{cls}><td>{html.escape(label)}</td>{''.join(cells)}</tr>"

    def values_for(getter) -> list[str]:
        out = []
        for c in countries:
            if not c.get("computable"):
                out.append("—")
            else:
                out.append(getter(c))
        return out

    with_extra = "rates_as_of" in costs
    if with_extra:
        rows = [
            line("Customs value", values_for(lambda c: money(c.get("entered_value", ev)))),
            line("Base duty rate", values_for(_rate_label)),
            line("Base duty", values_for(lambda c: money(c.get("base_duty")))),
        ]
        for label, prefixes in EXTRA_GROUPS:
            if not any(_group_lines(c, prefixes) for c in countries):
                continue
            rows.append(_extra_row(label, prefixes, countries, cheapest, money))
        rows.append(line("Total duty", values_for(lambda c: money(c.get("duty")))))
    else:
        rows = [
            line("Customs value", values_for(lambda c: money(c.get("entered_value", ev)))),
            line("Duty rate", values_for(_rate_label)),
            line("Duty", values_for(lambda c: money(c.get("duty")))),
        ]
    rows += [
        line("Freight", values_for(lambda c: money(c.get("freight", freight)))),
        line("Insurance", values_for(lambda c: money(c.get("insurance", insurance)))),
        line("Other fees", values_for(lambda c: money(c.get("other_fees", fees)))),
        line("Landed cost", values_for(lambda c: money(c.get("landed_cost"))), total=True),
    ]
    note_bits = []
    for c in countries:
        name = c.get("origin_name") or c.get("origin") or ""
        if not c.get("computable") and c.get("reason"):
            note_bits.append(f"{name}: {c.get('reason')}")
        elif c.get("treatment_note"):
            note_bits.append(f"{name}: {c.get('treatment_note')}")
    note = f'<div class="sheet-note">{"<br>".join(html.escape(b) for b in note_bits)}</div>' if note_bits else ""

    hts = html.escape(costs.get("hts") or "")
    desc = html.escape(description or "")
    asof = ""
    if with_extra:
        review = costs.get("coverage") == "needs_review"
        flag = (' <span class="asof-review">Some extra duties need review: see the flagged lines below.</span>'
                if review else ' <span class="asof-ok">Every extra-duty rule in the table was checked for this code.</span>')
        asof = (f'<div class="sheet-asof"><b>Rates as of {html.escape(_pretty(costs["rates_as_of"]))}.</b> '
                f'Base rates: {html.escape(costs["schedule"].get("release_title", ""))}. '
                f'Extra duties: included from the extra-duties table.{flag}</div>')
    return f"""
<div class="sheet-wrap">
  <div class="sheet-head">
    <div>
      <div class="sheet-kicker">Duty breakdown sheet</div>
      <div class="sheet-hts">{hts}</div>
    </div>
    <div class="sheet-desc">{desc}</div>
  </div>
  {asof}
  <table class="sheet-table">
    <thead><tr>{''.join(heads)}</tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
  {note}
</div>
"""


def _pretty(iso: str) -> str:
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    try:
        y, m, d = (int(x) for x in iso.split("-"))
        return f"{d} {months[m - 1]} {y}"
    except (ValueError, IndexError):
        return iso


def _group_lines(country: dict, prefixes: tuple[str, ...]) -> list[dict]:
    return [ln for ln in country.get("extra_lines") or [] if (ln.get("rule_id") or "").startswith(prefixes)]


def _short_heading(heading: str) -> str:
    return heading.split(" / ")[0] if heading else ""


def _extra_row(label: str, prefixes: tuple[str, ...], countries: list[dict], cheapest, money) -> str:
    cells = []
    for c in countries:
        lines = _group_lines(c, prefixes)
        if not lines:
            cells.append('<td class="x-none">—</td>')
            continue
        bits = []
        for ln in lines:
            rate = html.escape(ln.get("rate_text") or "")
            head = html.escape(_short_heading(ln.get("heading") or ""))
            if ln["status"] == "applies" and ln.get("amount") is not None:
                bits.append(f'{html.escape(money(ln["amount"]))}<span class="treat">{rate} · {head}</span>')
            elif ln["status"] == "not_charged":
                bits.append(f'<span class="x-nc">Not charged</span><span class="treat">{html.escape(_nc_reason(ln))}</span>')
            else:
                bits.append(f'<span class="x-review">Needs review</span><span class="treat">{rate} · {head} · not added</span>')
        cells.append(f"<td>{''.join(bits)}</td>")
    return f'<tr class="x-row"><td>{html.escape(label)}</td>{"".join(cells)}</tr>'


def _nc_reason(ln: dict) -> str:
    r = ln.get("reason") or ""
    if "USMCA" in r:
        return "USMCA goods"
    if "232" in r:
        return "Section 232 goods"
    if "52(b)" in r:
        return "exempt product"
    return "exempt"


def extra_details_html(costs: dict) -> str:
    """Sources and review flags for every extra-duty line shown on the sheet."""
    seen = {}
    for c in costs.get("countries") or []:
        for ln in c.get("extra_lines") or []:
            key = (ln["rule_id"], ln["status"], ln.get("reason"))
            seen.setdefault(key, {"ln": ln, "who": []})["who"].append(c.get("origin_name") or c.get("origin"))
    if not seen:
        return ""
    order = {"applies": 0, "needs_review": 1, "not_charged": 2}
    items = []
    for (_, status, _), v in sorted(seen.items(), key=lambda kv: (order.get(kv[0][1], 3), kv[1]["ln"]["label"])):
        ln = v["ln"]
        tag = {"applies": ("x-tag-ok", "Added"), "needs_review": ("x-tag-review", "Needs review, not added"),
               "not_charged": ("x-tag-nc", "Not charged")}.get(status, ("x-tag-nc", status))
        url = html.escape(ln.get("source_url") or "", quote=True)
        rate = f" {html.escape(ln['rate_text'])}" if ln.get("rate_text") else ""
        items.append(
            f'<li><span class="x-tag {tag[0]}">{tag[1]}</span> <b>{html.escape(ln["label"])}</b>{rate} '
            f'<span class="x-head">{html.escape(ln.get("heading") or "")}</span> '
            f'<span class="x-who">({html.escape(", ".join(v["who"]))})</span><br>'
            f'<span class="x-reason">{html.escape(ln.get("reason") or "")}</span> '
            f'<a href="{url}" target="_blank" rel="noopener">{html.escape(ln.get("source_name") or "Source")}</a></li>'
        )
    return '<ul class="x-list">' + "".join(items) + "</ul>"


def cost_cards_html(countries: list[dict], money) -> str:
    """Kept for compatibility; the classify tab now uses duty_sheet_html."""
    computable = [c for c in countries if c.get("computable") and c.get("landed_cost") is not None]
    cheapest = min((c["landed_cost"] for c in computable), default=None)
    cards = []
    for c in countries:
        origin = c.get("origin") or ""
        flag = FLAGS.get(origin, "")
        is_best = cheapest is not None and c.get("computable") and c.get("landed_cost") == cheapest
        cls = " cheapest" if is_best else ""
        ribbon = f'<span class="ribbon">{lowest_label(countries)}</span>' if is_best else ""
        landed = money(c.get("landed_cost")) or "—"
        duty = money(c.get("duty")) or "—"
        note = c.get("treatment_note") or c.get("reason") or ""
        rate = _rate_label(c)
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


def lane_map_html() -> str:
    if not LANE_SVG.exists():
        return ""
    svg = LANE_SVG.read_text(encoding="utf-8")
    # Streamlit markdown ends a raw HTML block at a blank line, which would split the SVG.
    svg = "".join(line for line in svg.splitlines() if line.strip() and not line.strip().startswith("<!--"))
    return f'<div class="lane-frame">{svg}</div>'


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


def footer_html() -> str:
    url = html.escape(PHOTO_COMMONS_URL, quote=True)
    return f"""
<div class="app-footer">
  {html.escape(PHOTO_CREDIT_SHORT)}<br>
  Source: <a href="{url}" target="_blank" rel="noopener">Wikimedia Commons</a>.
  The photograph is stored locally.
  This tool is unofficial and is not a CBP, USITC, or U.S. government product.
</div>
"""


def about_html(schedule_title: str, effective: str, n: int, first: str, last: str, extra_as_of: str = "") -> str:
    url = html.escape(PHOTO_COMMONS_URL, quote=True)
    return f"""
<div class="about-grid">
  <div class="about-card">
    <h3>Tariff rates</h3>
    <p>U.S. International Trade Commission Harmonized Tariff Schedule ({html.escape(schedule_title)}, effective {html.escape(effective)}). U.S. government work; cite USITC.</p>
  </div>
  <div class="about-card">
    <h3>Extra duties (as of {html.escape(extra_as_of)})</h3>
    <p>Section 301 (China lists 1-4A, the 2024 review increases and the forced-labor action on all five origins), Section 232 metals and the Section 338 duty on listed Canadian goods are added as separate lines. Rates and product lists come from the HTS Chapter 99 U.S. notes and CBP CSMS messages, kept in one versioned table with a source link per rule. IEEPA tariffs are shown as not collected since 24 Feb 2026, after the Supreme Court ruling. Anything that depends on facts the app cannot see (metal weight, end use, a product exclusion, other Section 232 programs) is flagged for review and not added.</p>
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
    <p>This is an unofficial tool. It is not a CBP form and not a CBP, USITC, or U.S. government product. A CBP ruling is binding only for the requestor and the merchandise described in that letter. Always confirm the current HTS and any extra duties with a licensed broker or CBP. AD/CVD duties are not included.</p>
  </div>
  <div class="about-card span2">
    <h3>Banner photograph</h3>
    <p>{html.escape(PHOTO_CREDIT_SHORT)} Source: <a href="{url}" target="_blank" rel="noopener">Wikimedia Commons</a>. Cropped and compressed for this app; the image is bundled locally.</p>
  </div>
</div>
"""
