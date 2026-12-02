"""Number-and-citation check for copilot text.

Every number, HTS code, dollar amount, percent, and ruling ID in a generated
explanation must appear in the tool output for that answer. Otherwise the
explanation is blocked and a fixed, number-free message is shown instead.

This is the same idea as Project 1's number guard (`grounding.py`): the model
may only talk about figures the tools already produced.
"""
from __future__ import annotations

import json
import re

HTS_RE = re.compile(r"\b\d{4}\.\d{2}(?:\.\d{2,4})?\b")
# NY N365078 / N365078 / HQ H300226 / H300226; older six-digit HQ numbers.
RULING_RE = re.compile(r"\b(?:(?:NY|HQ)\s+)?([NH]?\d{6,7})\b", re.I)
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
# Money, percents, plain numbers (including 5.3 and 1,234.50). HTS codes are
# removed first so 8481.90.3000 is not read as the numbers 8481, 90, 3000.
NUM_RE = re.compile(
    r"(?<![\w.])(?P<sign>[-−+])?(?P<cur>\$)?"
    r"(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?P<frac>\.\d+)?"
    r"(?P<suf>\s?(?:%|percent\b|pct\b))?"
)

BLOCKED_MESSAGE = (
    "Answer blocked by the number check. It contained a number, tariff code, "
    "or ruling ID that no tool returned, so the generated wording is not shown. "
    "The tool results are listed below."
)

# Method labels that contain digits but are not data claims.
LABELS = (
    "phase 1",
    "column 1",
    "column 2",
    "section 301",
    "section 232",
    "8-digit",
    "10-digit",
    "8 digit",
    "10 digit",
    "top-1",
    "top-3",
    "top 1",
    "top 3",
    "section 338",
    "section 122",
    "lists 1-4a",
    "list 4a",
    "list 1",
    "list 2",
    "list 3",
    "2024 review",
    "chapters 72-76",
    "1-gram",
    "2-gram",
    "tf-idf",
)


def _strip_labels(text: str) -> str:
    out = text
    for lab in LABELS:
        out = re.sub(re.escape(lab), " ", out, flags=re.IGNORECASE)
    return out


def extract_hts(text: str) -> list[str]:
    return HTS_RE.findall(text or "")


def extract_rulings(text: str) -> list[str]:
    out = []
    for m in RULING_RE.finditer(text or ""):
        tok = re.sub(r"\s+", "", m.group(0)).upper()
        if tok not in out:
            out.append(tok)
    return out


def extract_dates(text: str) -> list[str]:
    return DATE_RE.findall(text or "")


def extract_numbers(text: str) -> list[dict]:
    """Numeric claims after HTS codes and dates have been removed."""
    cleaned = HTS_RE.sub(" ", text or "")
    cleaned = DATE_RE.sub(" ", cleaned)
    cleaned = RULING_RE.sub(" ", cleaned)
    cleaned = _strip_labels(cleaned)
    found = []
    for m in NUM_RE.finditer(cleaned):
        frac = m.group("frac") or ""
        found.append(
            {
                "token": m.group(0).strip(),
                "value": float(m.group("int").replace(",", "") + frac),
                "decimals": len(frac) - 1 if frac else 0,
                "pct": bool(m.group("suf")),
                "currency": bool(m.group("cur")),
            }
        )
    return found


def _tool_blob(tool_output) -> str:
    if isinstance(tool_output, str):
        return tool_output
    return json.dumps(tool_output, default=str)


def _number_allowed(claim: dict, tool_nums: list[dict]) -> bool:
    for t in tool_nums:
        # Percents may be stored as 5.3 or 0.053 in tool output.
        if claim["pct"]:
            if t["pct"] and _close(claim["value"], t["value"], claim["decimals"]):
                return True
            if (not t["pct"]) and (
                _close(claim["value"], t["value"] * 100.0, claim["decimals"])
                or _close(claim["value"], t["value"], claim["decimals"])
            ):
                return True
            continue
        if _close(claim["value"], t["value"], claim["decimals"]):
            return True
    return False


def _close(shown: float, tool: float, decimals: int) -> bool:
    tol = 0.5 * (10 ** (-decimals)) if decimals > 0 else 0.0
    if decimals == 0:
        return abs(shown - tool) < 1e-9 or shown == int(round(tool))
    return abs(shown - tool) <= tol + 1e-9


def check(answer: str, tool_output) -> dict:
    """Return ok=False and a list of offenders when the answer goes beyond the tools."""
    blob = _tool_blob(tool_output)
    tool_hts = set(extract_hts(blob))
    tool_rulings = {r.upper() for r in extract_rulings(blob)}
    tool_dates = set(extract_dates(blob))
    tool_nums = extract_numbers(blob)

    bad = []
    for code in extract_hts(answer):
        if code not in tool_hts:
            bad.append({"type": "hts", "token": code})
    for rid in extract_rulings(answer):
        # Allow either N365078 or NYN365078 forms if the digits match a tool id.
        if rid.upper() not in tool_rulings and not _ruling_digits_match(rid, tool_rulings):
            bad.append({"type": "ruling", "token": rid})
    for date in extract_dates(answer):
        if date not in tool_dates:
            bad.append({"type": "date", "token": date})
    for num in extract_numbers(answer):
        if not _number_allowed(num, tool_nums):
            bad.append({"type": "number", "token": num["token"]})

    if bad:
        return {"ok": False, "blocked": True, "message": BLOCKED_MESSAGE, "offenders": bad}
    return {"ok": True, "blocked": False, "message": answer, "offenders": []}


def _ruling_digits_match(token: str, tool: set[str]) -> bool:
    digits = re.sub(r"\D", "", token)
    if not digits:
        return False
    for t in tool:
        if re.sub(r"\D", "", t) == digits:
            return True
    return False


def guarded(answer: str, tool_output) -> str:
    result = check(answer, tool_output)
    return result["message"]
