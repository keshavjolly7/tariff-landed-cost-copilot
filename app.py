"""Streamlit app: Tariff & Landed-Cost Copilot. Runs fully with no API key.

Optional: a Gemini key (Streamlit secret or env var COPILOT_API_KEY) turns on a side panel that asks a plain
AI model the same question for comparison. Daily, per-session and cooldown limits apply (src/demo_guard.py).
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from src.classify.evaluate import FINAL_CONFIG, usable
from src.classify.hybrid import HybridClassifier
from src import demo_guard
from src.copilot import plain_ai
from src.copilot.explain import LOW_CONFIDENCE, explain
from src.data.load_pairs import load_pairs
from src.tariff.landed_cost import ALL_ORIGINS, compare_countries, extra_table
from src.tariff.schedule import TariffSchedule
from src.ui import theme

ROOT = Path(__file__).resolve().parent
ACCURACY = ROOT / "outputs" / "accuracy.json"

EXAMPLES = {
    "(type your own)": "",
    "Valve part": "Iron valve stem used as a manual actuator in a natural gas bypass valve, imported unassembled.",
    "Cotton sweater": "Men's knit pullover of 100% cotton, with ribbed collar, cuffs and hem.",
    "Plastic item": "Plastic storage bin with a hinged lid, injection molded polypropylene, for household use.",
    "Electronics": "Lithium-ion battery pack, 12 volt, rechargeable, for a cordless power tool.",
    "Steel fasteners": "Hex head bolts of carbon steel, threaded, imported with their nuts, zinc plated, for structural construction.",
}

st.set_page_config(
    page_title="Tariff & Landed-Cost Copilot",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.markdown(
    "<style>[data-testid='stAppDeployButton'],.stDeployButton,#MainMenu{display:none!important}</style>",
    unsafe_allow_html=True,
)
st.markdown(f"<style>{theme.stylesheet()}</style>", unsafe_allow_html=True)


@st.cache_resource(show_spinner="Loading tariff schedule…")
def load_schedule() -> TariffSchedule:
    return TariffSchedule()


@st.cache_resource(show_spinner="Building the ruling index (about 15 seconds, once)…")
def load_model():
    schedule = load_schedule()
    rows = usable(load_pairs(clean_only=False))
    model = HybridClassifier(FINAL_CONFIG, schedule.article_catalog()).fit(rows)
    dates = sorted(r["ruling_date"] for r in rows)
    by_year = Counter(d[:4] for d in dates)
    return model, {"n": len(rows), "first": dates[0], "last": dates[-1], "by_year": dict(sorted(by_year.items()))}


@st.cache_data(show_spinner=False)
def load_accuracy() -> dict | None:
    if not ACCURACY.exists():
        return None
    return json.loads(ACCURACY.read_text(encoding="utf-8"))


def pct(x, digits: int = 1) -> str:
    return f"{float(x) * 100:.{digits}f}%"


def money(x) -> str:
    return "" if x is None else f"${x:,.2f}"


def short_desc(text: str, n: int = 140) -> str:
    t = " ".join((text or "").split())
    t = re.sub(r"(?:\bOther:?\s*)+", "", t)
    t = re.sub(r"[\s:]+$", "", t)
    if len(t) <= n:
        return t
    return t[:n].rsplit(" ", 1)[0] + "…"


def pretty_date(iso: str) -> str:
    parts = (iso or "").split("-")
    if len(parts) != 3:
        return iso or ""
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    try:
        y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
        return f"{d} {months[m - 1]} {y}"
    except (ValueError, IndexError):
        return iso


def acc_row(name: str, level: str, m: dict) -> dict:
    k = "8" if level == "8-digit" else "10"
    lo, hi = m[f"top1_{k}_ci95"]
    return {
        "Method": name,
        "Level": level,
        "Top-1": pct(m[f"top1_{k}"]),
        "Top-3": pct(m[f"top3_{k}"]),
        "Top-1 95% range": f"{pct(lo)} to {pct(hi)}",
        "Letters tested": m["n"],
    }


def landed_chart(countries: list[dict]):
    rows = []
    computable = [c for c in countries if c.get("computable") and c.get("landed_cost") is not None]
    cheapest = min((c["landed_cost"] for c in computable), default=None)
    best_label = theme.lowest_label(countries)
    for c in computable:
        rows.append(
            {
                "Country": c["origin_name"],
                "Landed cost": c["landed_cost"],
                "Highlight": best_label if c["landed_cost"] == cheapest else "Other countries",
            }
        )
    if not rows:
        return None
    return (
        alt.Chart(pd.DataFrame(rows))
        .mark_bar(size=28, cornerRadiusEnd=4)
        .encode(
            x=alt.X("Landed cost:Q", axis=alt.Axis(format="$,.0f", title="Landed cost (USD)")),
            y=alt.Y("Country:N", sort="-x", title=None),
            color=alt.Color(
                "Highlight:N",
                scale=alt.Scale(
                    domain=[best_label, "Other countries"],
                    range=["#E24A0F", "#2F5F7A"],
                ),
                legend=alt.Legend(
                    title=None,
                    orient="bottom",
                    direction="horizontal",
                    labelFontSize=13,
                    symbolSize=160,
                ),
            ),
            tooltip=["Country", alt.Tooltip("Landed cost:Q", format="$,.2f")],
        )
        .properties(height=60 + 34 * len(rows))
        .configure_view(strokeWidth=0)
        .configure_axis(labelColor="#1A2832", titleColor="#5C6B75", gridColor="#E3E7EB", domainColor="#C5CDD3")
    )


def year_chart(by_year: dict):
    df = pd.DataFrame({"Year": list(by_year.keys()), "Rulings": list(by_year.values())})
    return (
        alt.Chart(df)
        .mark_bar(size=22, cornerRadiusEnd=3, color="#2F5F7A")
        .encode(
            x=alt.X("Year:N", title=None, sort=None),
            y=alt.Y("Rulings:Q", title="Rulings in the live index"),
            tooltip=["Year", "Rulings"],
        )
        .properties(height=220)
        .configure_view(strokeWidth=0)
        .configure_axis(labelColor="#1A2832", titleColor="#5C6B75", gridColor="#E3E7EB", domainColor="#C5CDD3")
    )


@st.cache_resource(show_spinner=False)
def valid_8digit() -> set:
    return plain_ai.valid_8digit_codes(load_schedule())


def plain_ai_panel(desc: str, pred: dict) -> None:
    """Optional comparison with a plain AI model. Without a key it only explains that the demo runs without it."""
    key = demo_guard.get_api_key()
    guard = demo_guard.shared_guard()
    with st.container(border=True):
        st.markdown("**Optional: ask a plain AI model the same question**")
        if not key:
            st.info(
                demo_guard.NO_KEY_NOTE + " The side-by-side with a plain AI model is switched off here; "
                "its measured result is in the README section 'Compared with a plain AI model (measured)'."
            )
            return
        st.caption(
            "This sends your description to Google's Gemini model (" + plain_ai.MODEL + ") with no rulings and no HTS text, "
            "the same setup as the README's measured comparison. " + demo_guard.FREE_TIER_NOTE
        )
        left = guard.session_left(st.session_state)
        if st.button(f"Ask the plain AI model ({left} left this visit)", key="plain_ai_btn", disabled=left == 0):
            ok, msg = guard.check_question(st.session_state)
            if not ok:
                st.session_state["plain_ai"] = {"desc": desc, "msg": msg}
                st.rerun()
            else:
                guard.begin_question(st.session_state)
                with st.spinner("Asking the model (the free tier can take up to 30 seconds)..."):
                    try:
                        res = plain_ai.ask(desc, valid_8digit(), guard, key)
                        st.session_state["plain_ai"] = {"desc": desc, "res": res}
                    except plain_ai.PlainAIError as e:
                        st.session_state["plain_ai"] = {"desc": desc, "msg": str(e)}
                st.rerun()   # refresh the "left this visit" count
        state = st.session_state.get("plain_ai")
        if not state or state.get("desc") != desc:
            return
        if state.get("msg"):
            st.warning(state["msg"] + " The copilot's own answer above is unaffected.")
            return
        res = state["res"]
        c1, c2 = st.columns(2)
        sugg8 = pred.get("suggestions_8digit") or []
        mine = [x["hts"] for x in sugg8[:3]] or [s["hts8"] for s in pred["suggestions"][:3] if s.get("hts8")]
        with c1:
            st.markdown("**This copilot** (from cited CBP rulings)")
            for i, code in enumerate(mine, 1):
                st.write(f"{i}. {code}")
        with c2:
            st.markdown(f"**Plain AI model** ({res['model']}, no rulings)")
            for i, c in enumerate(res["codes"], 1):
                st.write(f"{i}. {c['code']} " + ("(real code in the current schedule)" if c["valid"] else "**(not a real 8-digit code in the current schedule)**"))
            if res["confidence"] is not None:
                st.caption(f"Confidence the model claims for its first code: {pct(res['confidence'], 0)}. This is the model's own claim, not a measured accuracy.")
        first = plain_ai.digits(res["codes"][0]["code"])[:8] if res["codes"] else ""
        same = bool(mine) and first == plain_ai.digits(mine[0])[:8]
        st.markdown(
            ("Both give the same first 8-digit code." if same else "The first 8-digit codes differ.")
            + " A plain model has no rulings to cite, so a broker could not trace its answer; this copilot cites the rulings behind its vote. "
            "How often each is right, measured on 494 held-out rulings, is in the README."
        )


schedule = load_schedule()
model, index = load_model()
acc = load_accuracy()
top3_kpi = pct(acc["methods"]["hybrid_all_years_train"]["top3_8"]) if acc else None

st.markdown(theme.hero_html(), unsafe_allow_html=True)
st.markdown(theme.kpi_html(index["n"], index["first"], index["last"], top3_kpi, pretty_date(schedule.effective_date)), unsafe_allow_html=True)

tab_class, tab_proof, tab_about = st.tabs(["Classify & cost", "Accuracy test", "About the data"])

with tab_class:
    prior = st.session_state.get("run") or {}
    suggested_hts = None
    if prior.get("ok"):
        suggested_hts = ((prior.get("pred") or {}).get("suggestions") or [{}])[0].get("hts")

    with st.container(border=True):
        st.markdown(theme.form_header_html(), unsafe_allow_html=True)
        b2, b3, b4, b5, b6 = st.columns(5)
        with b2:
            with st.container(border=True):
                st.markdown(theme.field_label("2", "Value (USD)"), unsafe_allow_html=True)
                entered = st.number_input("Entered value (USD)", min_value=0.0, value=1000.0, step=50.0, label_visibility="collapsed")
        with b3:
            with st.container(border=True):
                st.markdown(theme.field_label("3", "Quantity"), unsafe_allow_html=True)
                qty = st.number_input("Quantity (only for per-unit rates)", min_value=0.0, value=0.0, step=1.0, label_visibility="collapsed")
        with b4:
            with st.container(border=True):
                st.markdown(theme.field_label("4", "Freight"), unsafe_allow_html=True)
                freight = st.number_input("Freight (USD)", min_value=0.0, value=0.0, step=10.0, label_visibility="collapsed")
        with b5:
            with st.container(border=True):
                st.markdown(theme.field_label("5", "Insurance"), unsafe_allow_html=True)
                insurance = st.number_input("Insurance (USD)", min_value=0.0, value=0.0, step=10.0, label_visibility="collapsed")
        with b6:
            with st.container(border=True):
                st.markdown(theme.field_label("6", "Other fees"), unsafe_allow_html=True)
                fees = st.number_input("Other fees (USD)", min_value=0.0, value=0.0, step=5.0, label_visibility="collapsed")
        st.caption("Quantity is only needed for per-unit rates. Freight, insurance and fees are never invented; leave them at 0 to compare duty only.")
        with st.container(border=True):
            st.markdown(theme.field_label("1", "Description of merchandise"), unsafe_allow_html=True)
            choice = st.selectbox("Start from an example", list(EXAMPLES), index=0)
            if st.session_state.get("_example") != choice:
                st.session_state["_example"] = choice
                if EXAMPLES[choice]:
                    st.session_state["desc"] = EXAMPLES[choice]
            st.text_area(
                "What it is, what it is made of, and what it does.",
                key="desc",
                height=120,
            )
        st.markdown(theme.display_fields_html(suggested_hts), unsafe_allow_html=True)

    clicked = st.button("Suggest codes and compare landed cost", type="primary", width="stretch")
    if clicked:
        desc = (st.session_state.get("desc") or "").strip()
        if not desc:
            st.session_state.pop("run", None)
            st.warning("Enter a part description first.")
        else:
            pred = model.suggest(desc, top_n=3)
            if not pred.get("suggestions"):
                st.session_state["run"] = {"ok": False, "reason": pred.get("reason") or "No suggestion."}
            else:
                top = pred["suggestions"][0]
                costs = compare_countries(
                    schedule,
                    top["hts"],
                    entered_value=entered,
                    quantity=qty if qty > 0 else None,
                    freight=freight,
                    insurance=insurance,
                    other_fees=fees,
                    origins=ALL_ORIGINS,
                    include_extra_duties=True,
                )
                st.session_state["run"] = {"ok": True, "desc": desc, "pred": pred, "costs": costs, "ex": explain(pred, costs)}
            st.rerun()

    run = st.session_state.get("run")
    if not run:
        st.markdown('<p class="empty-hint">Enter a part, or pick an example, then compare landed cost from China, Mexico, Canada, India and Vietnam, including the extra duties in force today.</p>', unsafe_allow_html=True)
    elif not run.get("ok"):
        st.error(run.get("reason") or "No suggestion.")
    else:
        pred, costs, ex = run["pred"], run["costs"], run["ex"]
        top = pred["suggestions"][0]
        conf8 = pred["suggestions_8digit"][0]["confidence"] if pred.get("suggestions_8digit") else top["score"]

        if conf8 < LOW_CONFIDENCE:
            code8 = pred["suggestions_8digit"][0]["hts"] if pred.get("suggestions_8digit") else top["hts8"]
            st.markdown(theme.badge(
                    "review",
                    "Needs human review.",
                    f"The duty-line score for {code8} is {pct(conf8)}, under the {LOW_CONFIDENCE:.0%} line on the Accuracy tab. "
                    "Treat these codes as a shortlist and have a broker confirm.",
                ), unsafe_allow_html=True)
        checks_ok = ex["guard"]["ok"] and ex.get("sheet_guard", {"ok": True})["ok"] and ex.get("arithmetic_ok", True)
        if checks_ok:
            st.markdown(theme.badge(
                    "ok",
                    "Number check passed.",
                    "Every number, tariff code, date and ruling ID in the summary and on the duty sheet was returned by the tools, "
                    "and each country's lines add up to its total.",
                ), unsafe_allow_html=True)
        else:
            st.markdown(theme.badge(
                    "bad",
                    "Number check failed.",
                    "The generated wording was blocked. Tool results are shown below.",
                ), unsafe_allow_html=True)

        st.markdown(theme.section_label("Suggested tariff codes", "Top 3 from similar CBP CROSS rulings, with each code's share of the similar-ruling vote."), unsafe_allow_html=True)
        st.markdown(theme.code_cards_html(pred["suggestions"], pct), unsafe_allow_html=True)
        plain_ai_panel(run.get("desc") or "", pred)

        st.markdown(theme.duty_sheet_html(costs, money, short_desc(costs.get("description") or "", 220)), unsafe_allow_html=True)
        details = theme.extra_details_html(costs)
        if details:
            st.markdown(theme.section_label(
                "Extra duties: sources and review flags",
                "Each line links to the official notice it comes from. Lines marked 'needs review' are not in the totals.",
            ), unsafe_allow_html=True)
            st.markdown(details, unsafe_allow_html=True)
        chart = landed_chart(costs["countries"])
        if chart is not None:
            st.altair_chart(chart, width="stretch", theme=None)
            st.caption("Ordered from the highest landed cost at the top to the lowest at the bottom.")
        st.markdown(theme.lane_map_html(), unsafe_allow_html=True)
        st.caption(
            f"Tariff rates on the duty sheet: {costs['schedule']['source']}, {costs['schedule']['release_title']}, "
            f"effective {costs['schedule']['effective_date']}."
        )

        cited = {r["ruling_number"]: r for s in pred["suggestions"] for r in s.get("rulings", [])}
        if cited:
            st.markdown(theme.section_label(
                "Cited rulings (CBP CROSS)",
                "These are past CBP rulings on similar products, used only to suggest the tariff code. "
                "A country in a ruling title is the country in that ruling, not an extra origin in the landed-cost comparison.",
            ), unsafe_allow_html=True)
            st.markdown(theme.rulings_html(list(cited.values())[:8]), unsafe_allow_html=True)

        with st.expander("Plain-language summary"):
            st.markdown(ex["text"])
        with st.expander("Tariffs checked but not charged today"):
            seen_info = {}
            for c in costs["countries"]:
                for item in c.get("extra_info") or []:
                    seen_info.setdefault(item.get("label"), (item, []))[1].append(c["origin_name"])
            for label, (item, who) in seen_info.items():
                src = f" [{item['source_name']}]({item['source_url']})" if item.get("source_url") else ""
                already_named = all(name and name in (label or "") for name in who)
                who_bit = "" if already_named else f" ({', '.join(who)})"
                st.markdown(f"- **{label}**{who_bit}: {item.get('reason', '')}{src}")
        with st.expander("What is not included"):
            for line in costs["exclusions"]:
                st.write(f"- {line}")
        with st.expander("Nearest rulings used in the vote"):
            nb = pd.DataFrame(pred.get("neighbors") or [])
            if not nb.empty:
                nb["similarity"] = nb["similarity"].map(pct)
                nb = nb.rename(
                    columns={
                        "ruling_number": "Ruling",
                        "ruling_date": "Date",
                        "hts": "HTS",
                        "subject": "Subject",
                        "similarity": "Similarity",
                    }
                )
                st.dataframe(nb[["Ruling", "Date", "HTS", "Similarity", "Subject"]], hide_index=True, width="stretch")

with tab_proof:
    st.markdown(theme.section_label("Held-out accuracy on real CBP rulings"), unsafe_allow_html=True)
    if not acc:
        st.warning("Run `python scripts/run_accuracy.py` to generate the measured scores.")
    else:
        M = acc["methods"]
        h = M["hybrid_all_years_train"]
        st.write(
            f"The model was built only from rulings issued {acc['train_date_range'][0]} to {acc['train_date_range'][1]} "
            f"({acc['n_train_all_years']:,} letters). It was then tested once on {acc['n_test']} later letters "
            f"issued {acc['test_date_range'][0]} to {acc['test_date_range'][1]}. Every tariff code, heading, chapter "
            "and ruling number was removed from the test text, so the answer is never in the question."
        )
        a, b, c, d = st.columns(4)
        a.metric("Top-1, 8-digit duty line", pct(h["top1_8"]))
        b.metric("Top-3, 8-digit duty line", pct(h["top3_8"]))
        c.metric("Top-1, full 10-digit", pct(h["top1_10"]))
        d.metric("Top-3, full 10-digit", pct(h["top3_10"]))
        st.caption("Top-3 means the correct code is one of the three suggestions shown.")

        names = {
            "hybrid_all_years_train": "This app: rulings 2017+ and HTS article text",
            "phase1_method_all_years_train": "Ruling lookup only, same 2017+ data",
            "hybrid_2026_train": "This app's method, 2026 rulings only",
            "phase1_method_2026_train": "First version (2026 rulings only)",
            "baseline_hts_article_text": "Baseline: HTS article text only",
            "baseline_most_common_code": "Baseline: always the most common code",
        }
        rows = []
        for key, label in names.items():
            rows.append(acc_row(label, "8-digit", M[key]))
        for key in ("hybrid_all_years_train", "phase1_method_2026_train"):
            rows.append(acc_row(names[key], "10-digit", M[key]))
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(
            "Results within about 2 points of each other are noise at this sample size. "
            "Most of the gain over the first version comes from using many more rulings."
        )

        st.markdown(theme.section_label("Does a higher confidence mean a better answer?"), unsafe_allow_html=True)
        cal = pd.DataFrame(acc["calibration_8digit_top1"])
        cal["Top-1 correct"] = cal["top1"].map(pct)
        cal = cal.rename(columns={"confidence_range": "Confidence", "n": "Letters", "top1_correct": "Correct"})
        st.dataframe(cal[["Confidence", "Letters", "Correct", "Top-1 correct"]], hide_index=True, width="stretch")
        s25c = (acc.get("split_train_before_2025_test_2025") or {}).get("calibration_8digit_top1")
        extra = ""
        if s25c:
            extra = " On the separate 2025 split the same bands were right " + ", ".join(
                pct(x["top1"], 0) for x in s25c
            ) + " of the time."
        st.caption(
            "Yes, broadly: low-confidence answers are right far less often than high-confidence ones, "
            "which is why low confidence is flagged for review." + extra
        )

        s25 = acc.get("split_train_before_2025_test_2025")
        if s25:
            st.markdown(theme.section_label("A second split, not used for tuning"), unsafe_allow_html=True)
            st.write(
                f"Built on {s25['n_train']:,} rulings from before 2025 and tested on {s25['n_test']:,} letters from 2025: "
                f"top-1 / top-3 at the 8-digit level {pct(s25['hybrid']['top1_8'])} / {pct(s25['hybrid']['top3_8'])}."
            )

    st.markdown(theme.section_label("Rulings per year in the live index"), unsafe_allow_html=True)
    st.altair_chart(year_chart(index["by_year"]), width="stretch", theme=None)
    st.caption(
        "The live app indexes every usable ruling through the latest date, including the letters used for testing. "
        "The accuracy numbers above exclude them."
    )

with tab_about:
    st.markdown(theme.about_html(
            schedule.release_title,
            pretty_date(schedule.effective_date),
            index["n"],
            index["first"],
            index["last"],
            pretty_date(extra_table().as_of),
        ), unsafe_allow_html=True)

st.markdown(theme.footer_html(), unsafe_allow_html=True)
