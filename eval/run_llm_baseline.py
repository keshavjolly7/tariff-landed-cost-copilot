#!/usr/bin/env python3
"""Plain-LLM baseline: can a general AI model pick HTS codes without the app's rulings?

Asks one LLM (no retrieval, no CBP rulings, no HTS schedule text) for its top-3 8-digit HTS codes
for the SAME 494 held-out ruling descriptions the copilot is scored on (train < 2026-07-01, test
single-code letters dated 2026-07-01..2026-10-09, codes/headings/chapters/ruling numbers removed).
The model sees exactly the same text the copilot sees (first 2,000 characters of the letter).

Scoring is the repo's own: an 8-digit hit means hts8(truth) is among the first 1 (top-1) or
first 3 (top-3) suggested codes. 6-digit and 4-digit hits truncate both sides the same way.

    export COPILOT_API_KEY=...          # never written to any file
    python eval/run_llm_baseline.py --model gemini-3.5-flash-lite
    python eval/run_llm_baseline.py --model gemini-3.5-flash --subset 100 --seed 42
    python eval/run_llm_baseline.py --model gemini-3.5-flash-lite --score-only

Responses are cached in eval/cache/<model>.jsonl (one line per letter), so reruns and resumes
after a quota stop cost no requests. The key is read from the environment only.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.classify.evaluate import CUTOFF, FINAL_CONFIG, usable, wilson  # noqa: E402
from src.classify.hybrid import HybridClassifier  # noqa: E402
from src.classify.retrieve import HtsBookBaseline  # noqa: E402
from src.data.load_pairs import load_pairs  # noqa: E402
from src.tariff.schedule import TariffSchedule  # noqa: E402

BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
CACHE_DIR = ROOT / "eval" / "cache"
OUT_DIR = ROOT / "outputs"
MAX_CHARS = 2000  # same truncation the copilot applies (HybridConfig.max_chars)
PROMPT_VERSION = "v1"
_VALID8: set[str] = set()   # filled in main() from the official HTS schedule

PROMPT = (
    "You are a customs classification assistant. Below is the text of a product description "
    "from a US customs ruling request. Give your three best guesses for the US Harmonized "
    "Tariff Schedule (HTSUS) 8-digit code, best guess first, written as XXXX.XX.XX. Then give "
    "your confidence, from 0 to 1, that your FIRST code is exactly right at the 8-digit level.\n"
    'Reply with JSON only, in this form: {"codes": ["XXXX.XX.XX", "XXXX.XX.XX", "XXXX.XX.XX"], '
    '"confidence": 0.0}\n\n'
    "Product description:\n"
)


# ----------------------------------------------------------------------------- data
def digits(code: str) -> str:
    return re.sub(r"\D", "", str(code or ""))


def test_set_and_train() -> tuple[list[dict], list[dict]]:
    """Exactly the repo's split (src/classify/evaluate.py::run_all)."""
    ok = usable(load_pairs())
    strict = [r for r in ok if r["status"] == "clean_single"]
    train_all = [r for r in ok if r["ruling_date"] < CUTOFF]
    test = [r for r in strict if r["ruling_date"] >= CUTOFF]
    return train_all, test


def pick_subset(test: list[dict], n: int, seed: int) -> list[dict]:
    ids = sorted(r["ruling_number"] for r in test)
    chosen = set(random.Random(seed).sample(ids, n))
    return [r for r in test if r["ruling_number"] in chosen]


# ----------------------------------------------------------------------------- LLM
def load_cache(path: Path) -> dict[str, dict]:
    cache: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("prompt_version") == PROMPT_VERSION:
                    cache[rec["ruling_number"]] = rec
    return cache


def parse_answer(content: str) -> dict | None:
    t = (content or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        obj = json.loads(t)
        codes = [str(c) for c in obj.get("codes", [])][:3]
        conf = obj.get("confidence")
        conf = float(conf) if conf is not None else None
        if conf is not None and conf > 1:
            conf = conf / 100.0
        return {"codes": codes, "confidence": conf}
    except Exception:
        return None


class QuotaStop(Exception):
    pass


_RATE_LOCK = None
_NEXT_OK = [0.0]
MIN_INTERVAL = [4.2]   # free tier allows 15 requests/minute; every HTTP call (retries too) goes through this


def _throttle() -> None:
    import threading
    global _RATE_LOCK
    if _RATE_LOCK is None:
        _RATE_LOCK = threading.Lock()
    with _RATE_LOCK:
        wait = _NEXT_OK[0] - time.time()
        _NEXT_OK[0] = max(time.time(), _NEXT_OK[0]) + MIN_INTERVAL[0]
    if wait > 0:
        time.sleep(wait)


def call_llm(model: str, text: str, key: str, max_retries: int = 40) -> dict:
    body = json.dumps({
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": PROMPT + text}],
    }).encode()
    delay = 4.0
    last = ""
    for attempt in range(1, max_retries + 1):
        _throttle()
        req = urllib.request.Request(
            f"{BASE_URL}/chat/completions", data=body, method="POST",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.load(resp)
            ch = data["choices"][0]
            return {"content": ch["message"].get("content") or "", "finish_reason": ch.get("finish_reason"),
                    "usage": data.get("usage"), "attempts": attempt}
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")[:2000].replace(key, "[KEY]")
            last = f"HTTP {e.code}: {msg}"
            if e.code == 429 or e.code >= 500:
                print(f"  retry {attempt}: {last[:160]}", flush=True)
                if e.code == 429 and re.search(r"per ?day|daily|PerDay", msg, re.I):
                    raise QuotaStop(last)
                wait = delay
                ra = e.headers.get("Retry-After")
                m = re.search(r"retry in ([\d.]+)s", msg, re.I)
                if ra and ra.replace(".", "").isdigit():
                    wait = max(wait, float(ra))
                elif m:
                    wait = max(wait, float(m.group(1)) + 1)
                time.sleep(min(wait, 60))
                delay = min(delay * 2, 60)
                continue
            raise RuntimeError(last)  # 4xx other than 429: do not retry
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = f"network: {type(e).__name__}"
            print(f"  retry {attempt}: {last}", flush=True)
            time.sleep(delay)
            delay = min(delay * 2, 120)
    raise QuotaStop(f"gave up after {max_retries} attempts; last: {last}")


def collect(model: str, rows: list[dict], pace: float, max_requests: int | None, workers: int = 1) -> dict:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"{model}.jsonl"
    cache = load_cache(path)
    todo = [r for r in rows if r["ruling_number"] not in cache]
    print(f"{model}: {len(rows) - len(todo)} cached, {len(todo)} to request", flush=True)
    if todo:
        key = os.environ.get("COPILOT_API_KEY", "")
        if not key:
            print("COPILOT_API_KEY is not set; scoring cached answers only.")
            return cache
        import threading
        from concurrent.futures import ThreadPoolExecutor
        lock = threading.Lock()
        state = {"sent": 0, "stop": False}
        todo = todo[:max_requests] if max_requests is not None else todo

        def work(r: dict, f) -> None:
            if state["stop"]:
                return
            t0 = time.time()
            try:
                out = call_llm(model, r["query"][:MAX_CHARS], key)
            except (QuotaStop, RuntimeError) as e:
                state["stop"] = True
                print(f"STOP: {e}", flush=True)
                return
            rec = {"ruling_number": r["ruling_number"], "model": model, "prompt_version": PROMPT_VERSION,
                   "requested_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                   "raw": out["content"], "parsed": parse_answer(out["content"]),
                   "finish_reason": out["finish_reason"], "usage": out["usage"], "attempts": out["attempts"]}
            with lock:
                f.write(json.dumps(rec) + "\n")
                f.flush()
                cache[r["ruling_number"]] = rec
                state["sent"] += 1
                if state["sent"] % 10 == 0:
                    print(f"  {state['sent']}/{len(todo)} requested", flush=True)
            time.sleep(max(0.0, pace - (time.time() - t0)))

        with path.open("a", encoding="utf-8") as f, ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(lambda r: work(r, f), todo))
    return cache


# ----------------------------------------------------------------------------- scoring
def valid_code_sets(schedule: TariffSchedule) -> dict[int, set[str]]:
    sets = {8: set(), 6: set(), 4: set()}
    for line in schedule.rows:
        d = line.hts_digits
        if len(d) >= 8:
            sets[8].add(d[:8])
        if len(d) >= 6:
            sets[6].add(d[:6])
        if len(d) >= 4:
            sets[4].add(d[:4])
    return sets


def hit(truth: str, codes: list[str], n: int, k: int) -> bool:
    t = digits(truth)[:n]
    return bool(t) and any(len(digits(c)) >= n and digits(c)[:n] == t for c in codes[:k])


def tally(cases: list[dict], key: str) -> dict:
    out = {"n": len(cases)}
    for n in (8, 6, 4):
        for k in (1, 3):
            c = sum(hit(x["truth"], x[key]["codes"], n, k) for x in cases)
            lo, hi = wilson(c, len(cases))
            out[f"top{k}_{n}"] = round(c / len(cases), 4) if cases else None
            out[f"top{k}_{n}_correct"] = c
            out[f"top{k}_{n}_ci95"] = [round(lo, 4), round(hi, 4)]
    return out


def validity(cases: list[dict], key: str, valid: dict[int, set[str]], truth_valid: float | None = None) -> dict:
    tot = inv8 = inv6 = inv4 = top1 = top1_inv = 0
    wrong_format = 0
    for x in cases:
        for i, c in enumerate(x[key]["codes"][:3]):
            d = digits(c)
            if len(d) < 8:
                wrong_format += 1
                inv8 += 1
                inv6 += len(d) < 6 or d[:6] not in valid[6]
                inv4 += len(d) < 4 or d[:4] not in valid[4]
                tot += 1
                top1 += i == 0
                top1_inv += i == 0
                continue
            tot += 1
            bad = d[:8] not in valid[8]
            inv8 += bad
            inv6 += d[:6] not in valid[6]
            inv4 += d[:4] not in valid[4]
            if i == 0:
                top1 += 1
                top1_inv += bad
    return {"codes_returned": tot, "invalid_8digit": inv8, "invalid_8digit_rate": round(inv8 / tot, 4) if tot else None,
            "invalid_6digit_prefix": inv6, "invalid_4digit_prefix": inv4, "not_8_digits_long": wrong_format,
            "top1_codes": top1, "top1_invalid_8digit": top1_inv,
            "top1_invalid_8digit_rate": round(top1_inv / top1, 4) if top1 else None}


BANDS = [(0.0, 0.3), (0.3, 0.5), (0.5, 0.7), (0.7, 1.0001)]


def calibration(pairs: list[tuple[float, bool]]) -> dict:
    """pairs = (stated confidence for top-1 8-digit code, top-1 correct)."""
    bands = []
    for lo, hi in BANDS:
        g = [ok for c, ok in pairs if lo <= c < hi]
        bands.append({"confidence_range": f"{lo:.0%} to {min(hi, 1.0):.0%}", "n": len(g), "correct": int(sum(g)),
                      "accuracy": round(sum(g) / len(g), 4) if g else None,
                      "mean_confidence": round(sum(c for c, ok in pairs if lo <= c < hi) / len(g), 4) if g else None})
    n = len(pairs)
    brier = sum((c - ok) ** 2 for c, ok in pairs) / n if n else None
    # AUROC: how often a correct case got a higher confidence than a wrong one (ties = 0.5)
    pos = [c for c, ok in pairs if ok]
    neg = [c for c, ok in pairs if not ok]
    auc = None
    if pos and neg:
        wins = sum((p > q) + 0.5 * (p == q) for p in pos for q in neg)
        auc = wins / (len(pos) * len(neg))
    # expected calibration error, 10 equal-width bins
    ece = 0.0
    for b in range(10):
        g = [(c, ok) for c, ok in pairs if min(int(c * 10), 9) == b]
        if g:
            ece += len(g) / n * abs(sum(c for c, _ in g) / len(g) - sum(ok for _, ok in g) / len(g))
    return {"bands": bands, "brier": round(brier, 4) if brier is not None else None,
            "auroc": round(auc, 4) if auc is not None else None, "ece_10bin": round(ece, 4) if n else None,
            "mean_confidence": round(sum(c for c, _ in pairs) / n, 4) if n else None,
            "top1_accuracy": round(sum(ok for _, ok in pairs) / n, 4) if n else None}


def copilot_and_baseline_predictions(train_all, test, schedule):
    catalog = schedule.article_catalog(8)
    model = HybridClassifier(FINAL_CONFIG, catalog).fit(train_all)
    book = HtsBookBaseline(catalog)
    preds = {}
    for r in test:
        p = model.suggest(r["query"], top_n=3, explain=False)
        s8 = p["suggestions_8digit"]
        b = book.suggest(r["query"], 3)["suggestions"]
        preds[r["ruling_number"]] = {
            "copilot": {"codes": [s["hts"] for s in s8], "confidence": s8[0]["confidence"] if s8 else 0.0},
            "text_baseline": {"codes": [s["hts8"] for s in b], "confidence": None},
        }
    return preds


def build_cases(test, preds, answers):
    cases = []
    for r in test:
        a = answers.get(r["ruling_number"])
        if a is None:
            continue
        parsed = a["parsed"] or {"codes": [], "confidence": None}
        cases.append({"ruling_number": r["ruling_number"], "truth": r["hts"], "truth8": r["hts8"] or r["hts"][:10],
                      "query": r["query"], "origin": r.get("origin"),
                      "copilot": preds[r["ruling_number"]]["copilot"],
                      "text_baseline": preds[r["ruling_number"]]["text_baseline"],
                      "llm": parsed, "llm_unparseable": a["parsed"] is None,
                      "llm_conf": parsed.get("confidence")})
    return cases


def score(model: str, cases: list[dict], valid: dict[int, set[str]], label: str, truth_in_schedule: float) -> dict:
    cal_pairs_llm = [(x["llm_conf"], hit(x["truth"], x["llm"]["codes"], 8, 1)) for x in cases if x["llm_conf"] is not None]
    cal_pairs_cop = [(x["copilot"]["confidence"], hit(x["truth"], x["copilot"]["codes"], 8, 1)) for x in cases]
    res = {
        "label": label, "model": model, "n_cases": len(cases),
        "llm_unparseable_or_empty": sum(1 for x in cases if x["llm_unparseable"] or not x["llm"]["codes"]),
        "llm_missing_confidence": sum(1 for x in cases if x["llm_conf"] is None),
        "llm": tally(cases, "llm"), "copilot": tally(cases, "copilot"), "text_baseline": tally(cases, "text_baseline"),
        "validity_llm": validity(cases, "llm", valid), "validity_copilot": validity(cases, "copilot", valid),
        "calibration_llm": calibration(cal_pairs_llm), "calibration_copilot": calibration(cal_pairs_cop),
    }
    # LLM accuracy on its own k most-confident answers, k = number the copilot rates above 50%
    hi_cop = [x for x in cases if x["copilot"]["confidence"] > 0.5]
    ranked = sorted((x for x in cases if x["llm_conf"] is not None), key=lambda x: -x["llm_conf"])[: len(hi_cop)]
    res["same_coverage_as_copilot_over_50pct"] = {
        "k": len(hi_cop),
        "copilot_correct": sum(hit(x["truth"], x["copilot"]["codes"], 8, 1) for x in hi_cop),
        "llm_most_confident_k_correct": sum(hit(x["truth"], x["llm"]["codes"], 8, 1) for x in ranked),
        "llm_n_over_50pct_confidence": sum(1 for x in cases if (x["llm_conf"] or 0) > 0.5),
        "llm_over_50pct_correct": sum(hit(x["truth"], x["llm"]["codes"], 8, 1) for x in cases if (x["llm_conf"] or 0) > 0.5),
    }
    both = [(hit(x["truth"], x["copilot"]["codes"], 8, 3), hit(x["truth"], x["llm"]["codes"], 8, 3)) for x in cases]
    res["top3_8_overlap"] = {"both": sum(a and b for a, b in both), "copilot_only": sum(a and not b for a, b in both),
                             "llm_only": sum(b and not a for a, b in both), "neither": sum(not a and not b for a, b in both)}
    t1 = [(hit(x["truth"], x["copilot"]["codes"], 8, 1), hit(x["truth"], x["llm"]["codes"], 8, 1)) for x in cases]
    res["top1_8_overlap"] = {"both": sum(a and b for a, b in t1), "copilot_only": sum(a and not b for a, b in t1),
                             "llm_only": sum(b and not a for a, b in t1), "neither": sum(not a and not b for a, b in t1)}
    res["paired_tests_copilot_vs_llm"] = paired_tests(cases)
    res["share_of_true_codes_in_current_schedule"] = truth_in_schedule
    return res


def mcnemar_exact(a_only: int, b_only: int) -> float:
    """Two-sided exact McNemar p-value from the discordant counts (binomial, p = 0.5)."""
    n = a_only + b_only
    if n == 0:
        return 1.0
    k = min(a_only, b_only)
    p = 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, p)


def paired_tests(cases: list[dict]) -> dict:
    """Copilot vs plain LLM on the same letters: discordant counts, exact McNemar p, bootstrap 95% CI of the gap."""
    out = {}
    rng = random.Random(20261208)
    for n in (8, 6, 4):
        for k in (1, 3):
            cop = [hit(x["truth"], x["copilot"]["codes"], n, k) for x in cases]
            llm = [hit(x["truth"], x["llm"]["codes"], n, k) for x in cases]
            c_only = sum(a and not b for a, b in zip(cop, llm))
            l_only = sum(b and not a for a, b in zip(cop, llm))
            diffs = [int(a) - int(b) for a, b in zip(cop, llm)]
            boots = sorted(sum(diffs[rng.randrange(len(diffs))] for _ in diffs) / len(diffs) for _ in range(2000))
            out[f"top{k}_{n}"] = {
                "n": len(cases), "copilot_correct": sum(cop), "llm_correct": sum(llm),
                "copilot_only_correct": c_only, "llm_only_correct": l_only,
                "gap_copilot_minus_llm_points": round(100 * (sum(cop) - sum(llm)) / len(cases), 2),
                "gap_bootstrap_95ci_points": [round(100 * boots[49], 2), round(100 * boots[1949], 2)],
                "mcnemar_exact_p": round(mcnemar_exact(c_only, l_only), 6)}
    return out


def pick_examples(cases: list[dict], k: int = 3) -> dict:
    """First k by ruling number (no cherry-picking) in each direction."""
    cases = sorted(cases, key=lambda x: x["ruling_number"])
    cop = [x for x in cases if hit(x["truth"], x["copilot"]["codes"], 8, 1) and not hit(x["truth"], x["llm"]["codes"], 8, 3)]
    llm = [x for x in cases if hit(x["truth"], x["llm"]["codes"], 8, 1) and not hit(x["truth"], x["copilot"]["codes"], 8, 3)]
    if len(llm) < k:  # relax: LLM top-1 right, copilot top-1 wrong
        extra = [x for x in cases if hit(x["truth"], x["llm"]["codes"], 8, 1) and not hit(x["truth"], x["copilot"]["codes"], 8, 1) and x not in llm]
        llm = llm + extra
    def pack(x):
        return {"ruling_number": x["ruling_number"], "description_first_600_chars": x["query"][:600], "true_code": x["truth"],
                "copilot": x["copilot"], "llm": x["llm"]}
    def conf(x):
        return x["llm_conf"] if x["llm_conf"] is not None else 0.0
    invalid_ex = [x for x in cases if x["llm"]["codes"] and digits(x["llm"]["codes"][0])[:8] not in _VALID8
                  and not hit(x["truth"], x["llm"]["codes"], 8, 1)]
    conf_wrong = sorted([x for x in cases if conf(x) >= 0.9 and not hit(x["truth"], x["llm"]["codes"], 8, 3)
                         and hit(x["truth"], x["copilot"]["codes"], 8, 1)], key=lambda x: (-conf(x), x["ruling_number"]))
    return {"llm_invented_top1_code": [pack(x) for x in invalid_ex[:3]], "n_llm_invented_top1_code": len(invalid_ex),
            "llm_confident_wrong_copilot_right": [pack(x) for x in conf_wrong[:3]], "n_llm_confident_wrong_copilot_right": len(conf_wrong),
            "confident_wrong_definition": "LLM stated confidence >= 0.9, none of its 3 codes match at 8 digits, copilot top-1 right; 3 highest-confidence, ties by ruling number",
            "copilot_wins_definition": "copilot top-1 right, LLM top-3 misses (first 3 by ruling number)",
            "llm_wins_definition": "LLM top-1 right and copilot top-3 misses; if fewer than 3 exist, LLM top-1 right and copilot top-1 wrong (first 3 by ruling number)",
            "n_copilot_wins": len(cop), "n_llm_wins_strict": len([x for x in cases if hit(x["truth"], x["llm"]["codes"], 8, 1) and not hit(x["truth"], x["copilot"]["codes"], 8, 3)]),
            "copilot_wins": [pack(x) for x in cop[:k]], "llm_wins": [pack(x) for x in llm[:k]]}


# ----------------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    ap.add_argument("--subset", type=int, default=None, help="random subset of the 494 (use with --seed)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--pace", type=float, default=0.0, help="extra per-worker pause after each request")
    ap.add_argument("--min-interval", type=float, default=4.2, help="global seconds between HTTP calls (free tier: 15/min)")
    ap.add_argument("--workers", type=int, default=1, help="parallel requests (each worker honours --pace)")
    ap.add_argument("--max-requests", type=int, default=None)
    ap.add_argument("--score-only", action="store_true", help="never call the API; score what is cached")
    args = ap.parse_args()
    MIN_INTERVAL[0] = args.min_interval

    train_all, test = test_set_and_train()
    assert len(test) == 494, f"expected the repo's 494 held-out letters, got {len(test)}"
    rows = pick_subset(test, args.subset, args.seed) if args.subset else test
    label = f"random {args.subset} of 494 (seed {args.seed})" if args.subset else "all 494"

    if args.score_only:
        os.environ.pop("COPILOT_API_KEY", None)
    answers = collect(args.model, rows, args.pace, args.max_requests, args.workers)
    done_rows = [r for r in rows if r["ruling_number"] in answers]
    print(f"{len(done_rows)} of {len(rows)} letters have answers; scoring those only (no extrapolation).")
    if not done_rows:
        return

    schedule = TariffSchedule()
    valid = valid_code_sets(schedule)
    _VALID8.update(valid[8])
    preds = copilot_and_baseline_predictions(train_all, test, schedule)
    cases = build_cases(done_rows, preds, answers)
    truth_ok = round(sum(digits(x["truth"])[:8] in valid[8] for x in cases) / len(cases), 4)
    res = score(args.model, cases, valid, label, truth_ok)
    res["prompt_version"] = PROMPT_VERSION
    res["prompt"] = PROMPT + "<first 2,000 characters of the letter text>"
    res["n_requested_target"] = len(rows)
    res["scored_on"] = datetime.now().astimezone().isoformat(timespec="seconds")
    tag = args.model + (f"_subset{args.subset}_seed{args.seed}" if args.subset else "")
    res["examples"] = pick_examples(cases)
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / f"llm_baseline_{tag}.json").write_text(json.dumps(res, indent=2) + "\n")
    summ = {k: res[k] for k in ("label", "model", "n_cases", "llm_unparseable_or_empty", "llm", "copilot", "text_baseline")}
    for k in ("validity_llm", "validity_copilot", "calibration_llm", "calibration_copilot",
              "same_coverage_as_copilot_over_50pct", "top1_8_overlap", "top3_8_overlap"):
        summ[k] = res[k]
    print(json.dumps(summ, indent=1))
    print(f"\nWrote outputs/llm_baseline_{tag}.json")


if __name__ == "__main__":
    main()
