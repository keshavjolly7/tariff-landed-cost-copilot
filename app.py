"""Streamlit app: Tariff & Landed-Cost Copilot. Runs locally with no API key."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pandas as pd
import streamlit as st

from src.classify.evaluate import FINAL_CONFIG, usable
from src.classify.hybrid import HybridClassifier
from src.copilot.explain import LOW_CONFIDENCE, explain
from src.data.load_pairs import load_pairs
from src.tariff.landed_cost import compare_countries
from src.tariff.schedule import TariffSchedule

ROOT = Path(__file__).resolve().parent
ACCURACY = ROOT / "outputs" / "accuracy.json"
ACCURACY_PHASE1 = ROOT / "outputs" / "accuracy_phase1.json"

EXAMPLES = {
    "(type your own)": "",
    "Valve part": "Iron valve stem used as a manual actuator in a natural gas bypass valve, imported unassembled.",
    "Cotton clothing": "Men's knitted pullover hoodie, 100 percent cotton fleece, with a kangaroo pocket and drawstring hood.",
    "Plastic item": "Plastic storage bin with a hinged lid, injection molded polypropylene, for household use.",
    "Electronics": "Lithium-ion battery pack, 12 volt, rechargeable, for a cordless power tool.",
}

st.set_page_config(page_title="Tariff & Landed-Cost Copilot", layout="wide")
# Belt and braces on top of .streamlit/config.toml: no Deploy button, no dev menu.
st.markdown(
    "<style>[data-testid='stAppDeployButton'],.stDeployButton,#MainMenu{display:none!important}</style>",
    unsafe_allow_html=True,
)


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


def pct(x, digits: int = 1) -> str:
    return f"{float(x) * 100:.{digits}f}%"


def money(x) -> str:
    return "" if x is None else f"${x:,.2f}"


schedule = load_schedule()
model, index = load_model()

st.title("Tariff & Landed-Cost Copilot")
st.caption(
    "Official USITC tariff rates + real CBP CROSS rulings. Free to run, no API key. "
    "Decision support, not customs or legal advice."
)

with st.sidebar:
    st.markdown("### Tariff schedule")
    st.write(schedule.release_title)
    st.write(f"Effective {schedule.effective_date}")
    st.markdown("### Ruling index")
    st.write(f"{index['n']:,} CBP rulings, issued {index['first']} to {index['last']}")
    st.info(
        "Base Column 1 and USMCA special rates only. "
        "Section 301, 232, IEEPA and AD/CVD duties are not included yet."
    )

tab_class, tab_proof, tab_about = st.tabs(["Classify & cost", "Accuracy test", "About the data"])

with tab_class:
    st.subheader("Part description")
    choice = st.selectbox("Start from an example", list(EXAMPLES), index=0)
    if st.session_state.get("_example") != choice:
        st.session_state["_example"] = choice
        if EXAMPLES[choice]:
            st.session_state["desc"] = EXAMPLES[choice]
    desc = st.text_area(
        "Describe the part the way a buyer would: what it is, what it is made of, what it does.",
        key="desc",
        height=120,
    )
    c1, c2 = st.columns(2)
    entered = c1.number_input("Entered value (USD)", min_value=0.0, value=1000.0, step=50.0)
    qty = c2.number_input("Quantity (only needed for per-unit rates)", min_value=0.0, value=0.0, step=1.0)
    f1, f2, f3 = st.columns(3)
    freight = f1.number_input("Freight (USD, you enter)", min_value=0.0, value=0.0, step=10.0)
    insurance = f2.number_input("Insurance (USD, you enter)", min_value=0.0, value=0.0, step=10.0)
    fees = f3.number_input("Other fees (USD, you enter)", min_value=0.0, value=0.0, step=5.0)
    st.caption("Freight, insurance and fees are never invented. Leave them at 0 to compare duty only.")

    if st.button("Suggest codes and compare landed cost", type="primary"):
        if not desc.strip():
            st.warning("Enter a part description first.")
        else:
            pred = model.suggest(desc.strip(), top_n=3)
            if not pred.get("suggestions"):
                st.error(pred.get("reason") or "No suggestion.")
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
                )
                ex = explain(pred, costs)

                st.markdown("#### Result")
                conf8 = pred["suggestions_8digit"][0]["confidence"] if pred.get("suggestions_8digit") else top["score"]
                m1, m2, m3 = st.columns(3)
                m1.metric("Suggested code", top["hts"])
                m2.metric("Confidence (8-digit duty line)", pct(conf8))
                m3.metric("Supporting rulings", top["support"])
                if conf8 < LOW_CONFIDENCE:
                    st.warning("Low confidence: the closest rulings disagree. Treat these codes as a shortlist and have a broker confirm.")
                st.markdown(ex["text"])
                if ex["guard"]["ok"]:
                    st.success("Number check passed: every number, tariff code, date and ruling ID in the text above was returned by the tools shown below.")
                else:
                    st.error("Number check failed: the generated wording was blocked. Tool results are shown below.")

                st.markdown("#### Top 3 tariff codes (10-digit) from similar CROSS rulings")
                rows = []
                for i, s in enumerate(pred["suggestions"], start=1):
                    rows.append(
                        {
                            "Rank": i,
                            "HTS (10-digit)": s["hts"],
                            "Duty line (8-digit)": s["hts8"],
                            "Confidence": pct(s["score"]),
                            "Supporting rulings": s["support"],
                            "Cited rulings": ", ".join(r["ruling_number"] for r in s.get("rulings", [])[:3]),
                        }
                    )
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
                cited = {r["ruling_number"]: r for s in pred["suggestions"] for r in s.get("rulings", [])}
                if cited:
                    st.markdown("**Cited rulings (CBP CROSS):**")
                    for num, r in list(cited.items())[:6]:
                        st.markdown(f"- [{num}]({r['source_url']}), {r['ruling_date']}: {r['subject'][:110]}")

                st.markdown(f"#### Landed cost for {costs['hts']}")
                if costs.get("description"):
                    st.caption(costs["description"][:400])
                cost_rows = [
                    {
                        "Country": c["origin_name"],
                        "Rate used": c.get("rate_raw") or "",
                        "Duty": money(c.get("duty")),
                        "Landed cost": money(c.get("landed_cost")),
                        "Note": c.get("treatment_note") or c.get("reason") or "",
                    }
                    for c in costs["countries"]
                ]
                st.dataframe(pd.DataFrame(cost_rows), hide_index=True, width="stretch")
                st.caption(
                    f"Source: {costs['schedule']['source']}, {costs['schedule']['release_title']}, "
                    f"effective {costs['schedule']['effective_date']}."
                )
                with st.expander("What is not included"):
                    for line in costs["exclusions"]:
                        st.write(f"- {line}")
                with st.expander("Nearest rulings used in the vote"):
                    nb = pd.DataFrame(pred.get("neighbors") or [])
                    if not nb.empty:
                        nb["similarity"] = nb["similarity"].map(pct)
                        nb = nb.rename(columns={"ruling_number": "Ruling", "ruling_date": "Date", "hts": "HTS", "subject": "Subject", "similarity": "Similarity"})
                        st.dataframe(nb[["Ruling", "Date", "HTS", "Similarity", "Subject"]], hide_index=True, width="stretch")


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


with tab_proof:
    st.subheader("Held-out accuracy on real CBP rulings")
    if not ACCURACY.exists():
        st.warning("Run `python scripts/run_accuracy.py` to generate the measured scores.")
    else:
        acc = json.loads(ACCURACY.read_text(encoding="utf-8"))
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

        st.markdown("#### Does a higher confidence mean a better answer?")
        cal = pd.DataFrame(acc["calibration_8digit_top1"])
        cal["Top-1 correct"] = cal["top1"].map(pct)
        cal = cal.rename(columns={"confidence_range": "Confidence", "n": "Letters", "top1_correct": "Correct"})
        st.dataframe(cal[["Confidence", "Letters", "Correct", "Top-1 correct"]], hide_index=True, width="stretch")
        s25c = (acc.get("split_train_before_2025_test_2025") or {}).get("calibration_8digit_top1")
        extra = ""
        if s25c:
            extra = " On the separate 2025 split the same bands were right " + ", ".join(pct(x["top1"], 0) for x in s25c) + " of the time."
        st.caption("Yes, broadly: low-confidence answers are right far less often than high-confidence ones, which is why low confidence is flagged for review." + extra)

        s25 = acc.get("split_train_before_2025_test_2025")
        if s25:
            st.markdown("#### A second split, not used for tuning")
            st.write(
                f"Built on {s25['n_train']:,} rulings from before 2025 and tested on {s25['n_test']:,} letters from 2025: "
                f"top-1 / top-3 at the 8-digit level {pct(s25['hybrid']['top1_8'])} / {pct(s25['hybrid']['top3_8'])}."
            )

    st.markdown("#### Rulings per year in the live index")
    st.bar_chart(pd.Series(index["by_year"], name="rulings"))
    st.caption("The live app indexes every usable ruling through the latest date, including the letters used for testing. The accuracy numbers above exclude them.")

with tab_about:
    st.markdown(
        f"""
**Tariff rates** come from the U.S. International Trade Commission Harmonized Tariff Schedule
({schedule.release_title}, effective {schedule.effective_date}). U.S. government work; cite USITC.

**Classification precedent** comes from {index['n']:,} CBP CROSS New York ruling letters issued
{index['first']} to {index['last']} that name one clear tariff code. U.S. government work; cite U.S. Customs and
Border Protection. The letters were collected through the public AMCROSS export and checked against the
official CBP ruling API on a sample.

**How a suggestion is made.** The app finds the most similar past rulings by word overlap, lets them vote for a
code, and adds a small bonus when the official HTS article text also matches. Every suggestion cites the rulings behind it.

**This is not legal or customs advice.** A CBP ruling is binding only for the requestor and the merchandise
described in that letter. Always confirm the current HTS and any extra duties with a licensed broker or CBP.
"""
    )
