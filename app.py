"""Streamlit app — Phase 1 Tariff & Landed-Cost Copilot. Runs with no API key."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import pandas as pd
import streamlit as st

from src.classify.evaluate import time_split
from src.classify.retrieve import RulingRetriever
from src.copilot.explain import explain
from src.data.load_pairs import load_pairs
from src.tariff.landed_cost import compare_countries
from src.tariff.schedule import TariffSchedule

ROOT = Path(__file__).resolve().parent
ACCURACY = ROOT / "outputs" / "accuracy.json"


@lru_cache(maxsize=1)
def load_schedule() -> TariffSchedule:
    return TariffSchedule()


@lru_cache(maxsize=1)
def load_retriever() -> tuple[RulingRetriever, list[dict], list[dict]]:
    pairs = load_pairs(clean_only=True)
    # Use the same time split as the published accuracy test so a demo
    # query is not answered from a ruling that was in the holdout set.
    train, test = time_split(pairs, cutoff="2026-07-01")
    return RulingRetriever(k_neighbors=15).fit(train), train, test


st.set_page_config(page_title="Tariff & Landed-Cost Copilot", layout="wide")
st.title("Tariff & Landed-Cost Copilot")
st.caption("Phase 1 — official USITC rates and real CBP CROSS rulings. Decision support, not customs advice.")

schedule = load_schedule()
retriever, train, test = load_retriever()

st.sidebar.markdown("### Schedule in use")
st.sidebar.write(schedule.release_title)
st.sidebar.write(f"Effective {schedule.effective_date}")
st.sidebar.write(f"Refreshed {schedule.refreshed_at}")
st.sidebar.info(
    "Base Column 1 / USMCA special rates only. "
    "Section 301, 232, IEEPA and AD/CVD are not included yet."
)

tab_class, tab_proof, tab_about = st.tabs(["Classify & cost", "Accuracy test", "About the data"])

with tab_class:
    st.subheader("Part description")
    desc = st.text_area(
        "Describe the part the way a buyer would (what it is, what it is made of, what it does).",
        height=140,
        placeholder="Example: iron valve stem used as a manual actuator in a natural gas bypass valve, imported unassembled.",
    )
    c1, c2, c3 = st.columns(3)
    entered = c1.number_input("Entered value (USD)", min_value=0.0, value=1000.0, step=50.0)
    qty = c2.number_input("Quantity (needed only for per-unit rates)", min_value=0.0, value=0.0, step=1.0)
    c3.write("")
    f1, f2, f3 = st.columns(3)
    freight = f1.number_input("Freight (USD, you enter)", min_value=0.0, value=0.0, step=10.0)
    insurance = f2.number_input("Insurance (USD, you enter)", min_value=0.0, value=0.0, step=10.0)
    fees = f3.number_input("Other fees (USD, you enter)", min_value=0.0, value=0.0, step=5.0)
    st.caption("Freight, insurance and fees are never invented. Leave them at 0 if you only want to compare duty.")

    if st.button("Suggest codes and compare landed cost", type="primary"):
        if not desc.strip():
            st.warning("Enter a part description first.")
        else:
            pred = retriever.suggest(desc.strip(), top_n=3)
            if not pred.get("suggestions"):
                st.error(pred.get("reason") or "No suggestion.")
            else:
                top_hts = pred["suggestions"][0]["hts"]
                qty_arg = qty if qty > 0 else None
                costs = compare_countries(
                    schedule,
                    top_hts,
                    entered_value=entered,
                    quantity=qty_arg,
                    freight=freight,
                    insurance=insurance,
                    other_fees=fees,
                )
                explanation = explain(pred, costs)
                st.markdown("#### Suggestion")
                st.write(explanation["text"])
                st.caption(f"Explanation source: {explanation['source']} (no new numbers added).")

                st.markdown("#### Top 3 tariff codes from similar CROSS rulings")
                rows = []
                for i, s in enumerate(pred["suggestions"], start=1):
                    cites = "; ".join(
                        f"{r['ruling_number']} ({r['ruling_date']}, sim {r['similarity']})"
                        for r in s.get("rulings", [])[:3]
                    )
                    rows.append(
                        {
                            "rank": i,
                            "HTS": s["hts"],
                            "HTS-8": s["hts8"],
                            "confidence": s["score"],
                            "supporting rulings": s["support"],
                            "cited rulings": cites,
                        }
                    )
                st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

                st.markdown(f"#### Landed cost on the first suggestion ({costs['hts']})")
                if costs.get("description"):
                    st.caption(costs["description"][:400])
                cost_rows = []
                for c in costs["countries"]:
                    cost_rows.append(
                        {
                            "Country": c["origin_name"],
                            "Rate used": c.get("rate_raw") or "",
                            "Duty (USD)": c.get("duty"),
                            "Landed cost (USD)": c.get("landed_cost"),
                            "Computable": c.get("computable"),
                            "Note": c.get("treatment_note") or c.get("reason") or "",
                        }
                    )
                st.dataframe(pd.DataFrame(cost_rows), hide_index=True, use_container_width=True)
                st.caption(
                    f"Source: {costs['schedule']['source']}, {costs['schedule']['release_title']}, "
                    f"effective {costs['schedule']['effective_date']}, refreshed {costs['schedule']['refreshed_at']}."
                )
                with st.expander("What is not included"):
                    for line in costs["exclusions"]:
                        st.write(f"- {line}")
                with st.expander("Nearest rulings used in the vote"):
                    st.dataframe(pd.DataFrame(pred.get("neighbors") or []), hide_index=True, use_container_width=True)

with tab_proof:
    st.subheader("Held-out accuracy on real CBP rulings")
    if ACCURACY.exists():
        acc = json.loads(ACCURACY.read_text())
        st.write(
            f"Training rulings issued {acc['train_date_min']} through the day before {acc['cutoff']} "
            f"({acc['n_train']} letters). Test rulings issued {acc['test_date_min']} to {acc['test_date_max']} "
            f"({acc['n_test']} letters). The test letters were not in the retrieval index."
        )
        m = acc["metrics"]
        table = pd.DataFrame(
            [
                {"Method": "Ruling retrieval (this app)", "Level": "10-digit", "Top-1": m["retriever_10"]["top1"], "Top-3": m["retriever_10"]["top3"], "N": m["retriever_10"]["n"]},
                {"Method": "Ruling retrieval (this app)", "Level": "8-digit", "Top-1": m["retriever_8"]["top1"], "Top-3": m["retriever_8"]["top3"], "N": m["retriever_8"]["n"]},
                {"Method": "HTS article-description baseline", "Level": "10-digit", "Top-1": m["book_10"]["top1"], "Top-3": m["book_10"]["top3"], "N": m["book_10"]["n"]},
                {"Method": "HTS article-description baseline", "Level": "8-digit", "Top-1": m["book_8"]["top1"], "Top-3": m["book_8"]["top3"], "N": m["book_8"]["n"]},
                {"Method": "Majority-class baseline", "Level": "10-digit", "Top-1": m["majority_10"]["top1"], "Top-3": m["majority_10"]["top3"], "N": m["majority_10"]["n"]},
                {"Method": "Majority-class baseline", "Level": "8-digit", "Top-1": m["majority_8"]["top1"], "Top-3": m["majority_8"]["top3"], "N": m["majority_8"]["n"]},
            ]
        )
        st.dataframe(table, hide_index=True, use_container_width=True)
        st.caption("These figures were produced by scripts/run_accuracy.py. They are not estimates.")
    else:
        st.warning("Run `python scripts/run_accuracy.py` to generate the measured scores.")
    st.write(f"The live index uses {len(train)} training letters (through 30 June 2026). {len(test)} later letters were held out.")

with tab_about:
    st.markdown(
        f"""
**Tariff rates** come from the U.S. International Trade Commission Harmonized Tariff Schedule
({schedule.release_title}, effective {schedule.effective_date}). U.S. government work; cite USITC.

**Classification precedent** comes from CBP CROSS ruling letters (New York classification rulings issued in 2026).
U.S. government work; cite U.S. Customs and Border Protection. Letters were collected via the public AMCROSS
export and checked against the official CBP ruling API on a sample.

**This is not legal or customs advice.** A CBP ruling is binding only for the requestor and the merchandise
described in that letter. Always confirm the current HTS and any extra duties with a licensed broker or CBP.
"""
    )
