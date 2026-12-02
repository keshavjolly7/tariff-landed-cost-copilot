"""Parse NY CBP classification rulings into description -> HTS pairs.

The label is the code in the letter's "TARIFF NO.:" header, checked against
the "applicable subheading will be" holding when that sentence is present.

The model input is the subject line plus the merchandise discussion, with
every HTS-like token, the tariff-number header, and the holding/duty sentences
removed so an accuracy test cannot read the answer off the page.
"""
from __future__ import annotations

import re
from pathlib import Path

HTS_RE = re.compile(r"\b(\d{4}\.\d{2}(?:\.\d{2,4})?)\b")
TARIFF_NO_RE = re.compile(r"TARIFF NO\.:\s*", re.I)
APPLICABLE_RE = re.compile(
    r"(?:the )?applicable subheading(?:s)?(?:\s+for\s+.+?)?\s+will be\s+"
    r"([0-9]{4}\.[0-9]{2}(?:\.[0-9]{2,4})?(?:(?:\s*,\s*|\s+and\s+)[0-9]{4}\.[0-9]{2}(?:\.[0-9]{2,4})?)*)",
    re.I,
)
SUBJECT_RE = re.compile(
    r"RE:\s*(The tariff classification of .+?)(?:\s+Dear |\s+In your letter|\s+In your email|\s+In your request|$)",
    re.I,
)
REQUEST_RE = re.compile(
    r"you requested a tariff classification ruling[^.]*\.\s*",
    re.I,
)
HEADING_REF_RE = re.compile(
    r"\b(?:sub)?headings?\s+\d{4}(?:\s*(?:,|and|or|through|to)\s*(?:and\s+)?\d{4})*\b", re.I
)
CHAPTER_REF_RE = re.compile(r"\bchapters?\s+\d{1,2}\b", re.I)
RULING_REF_RE = re.compile(r"\b(?:(?:NY|HQ)\s+)?[NHKLJ]\d{5,6}\b|\b(?:NY|HQ)\s+\d{6}\b")
ORIGIN_RE = re.compile(r"\bfrom\s+([A-Z][A-Za-z .'-]+?)\s*\.?\s*$")


def normalize_hts(code: str) -> str:
    """Keep dotted HTS as written, minus trailing punctuation."""
    return (code or "").strip().rstrip(".,;")


def hts8(code: str) -> str:
    digits = re.sub(r"\D", "", code or "")
    if len(digits) < 8:
        return ""
    return f"{digits[:4]}.{digits[4:6]}.{digits[6:8]}"


def extract_header_codes(text: str) -> list[str]:
    m = TARIFF_NO_RE.search(text)
    if not m:
        return []
    # Header codes sit between "TARIFF NO.:" and the addressee / RE: line.
    tail = text[m.end() : m.end() + 200]
    end = re.search(r"\s(?:RE:|CATEGORY:|[A-Z][a-z]+ [A-Z][a-z]+,|[A-Z][a-z]+ [A-Z]\. )", tail)
    span = tail[: end.start()] if end else tail.split("RE:")[0]
    codes: list[str] = []
    for c in HTS_RE.findall(span):
        c = normalize_hts(c)
        if c not in codes:
            codes.append(c)
    return codes


def extract_holding_codes(text: str) -> list[str]:
    codes: list[str] = []
    for m in APPLICABLE_RE.finditer(text):
        for c in HTS_RE.findall(m.group(1)):
            c = normalize_hts(c)
            if c not in codes:
                codes.append(c)
    return codes


def extract_subject(text: str) -> str:
    m = SUBJECT_RE.search(text)
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip().rstrip(".")
    # Some letters omit "RE:" and start the subject after the header.
    m2 = re.search(r"(The tariff classification of [^\n]{10,200}?from [A-Za-z .'-]+)", text, re.I)
    if m2:
        return re.sub(r"\s+", " ", m2.group(1)).strip().rstrip(".")
    return ""


def extract_origin(subject: str) -> str:
    m = ORIGIN_RE.search(subject.strip())
    return m.group(1).strip().rstrip(".") if m else ""


def extract_merchandise(text: str) -> str:
    """Body discussion of the goods, cut off before the holding."""
    lower = text.lower()
    start = 0
    req = REQUEST_RE.search(text)
    if req:
        start = req.end()
    else:
        subj = SUBJECT_RE.search(text)
        if subj:
            start = subj.end()
    end = lower.find("the applicable subheading", start)
    if end == -1:
        end = lower.find("applicable subheading", start)
    chunk = text[start:end] if end != -1 else text[start:]
    # Drop importer-proposed classifications (they often name a different code).
    chunk = re.split(r"\b(?:In your (?:submission|letter|request), you (?:suggest|proposed|propose)\b)", chunk, maxsplit=1)[0]
    return redact_answer(chunk)


def redact_answer(text: str) -> str:
    """Remove HTS tokens and tariff-header / duty wording from text used as a query."""
    text = TARIFF_NO_RE.sub("TARIFF NO.: [redacted] ", text)
    text = re.sub(r"\bHTSUS\b", "the tariff schedule", text)
    text = re.sub(r"\bHTS\b", "the tariff schedule", text)
    text = HTS_RE.sub("[code]", text)
    # Bare heading / chapter / ruling-number references can also give the answer away
    # (e.g. "classified in heading 8703"), so they are removed whatever their value.
    text = HEADING_REF_RE.sub("the heading", text)
    text = CHAPTER_REF_RE.sub("the chapter", text)
    text = RULING_REF_RE.sub("a prior ruling", text)
    text = re.sub(
        r"the (?:column one, )?general rate of duty[^.]*\.",
        "",
        text,
        flags=re.I,
    )
    return re.sub(r"\s+", " ", text).strip()


def query_text(subject: str, merchandise: str) -> str:
    parts = []
    if subject:
        parts.append(redact_answer(subject))
    if merchandise:
        parts.append(merchandise)
    return " ".join(parts).strip()



def _codes_agree(header_code: str, holding_codes: list[str]) -> bool:
    """True if the holding names the same heading as the header, including 8 vs 10 digit."""
    if header_code in holding_codes:
        return True
    h8 = hts8(header_code)
    for c in holding_codes:
        if c == header_code or (h8 and hts8(c) == h8):
            return True
        if header_code.startswith(c) or c.startswith(header_code):
            return True
    return False


def parse_ruling_text(ruling_number: str, text: str, ruling_date: str = "", source_url: str = "") -> dict:
    header = extract_header_codes(text)
    holding = extract_holding_codes(text)
    subject = extract_subject(text)
    merchandise = extract_merchandise(text)
    query = query_text(subject, merchandise)
    # Chapter 98/99 lines are add-on programs (Section 301, duty relief), not the product's classification.
    core = [c for c in header if c[:2] not in ("98", "99")]
    status = "fail"
    label = ""
    if len(header) == 1:
        if not holding or _codes_agree(header[0], holding):
            status = "clean_single"
            label = header[0]
        else:
            status = "header_holding_mismatch"
    elif len(header) > 1 and len(core) == 1:
        core_holding = [c for c in holding if c[:2] not in ("98", "99")]
        if not core_holding or _codes_agree(core[0], core_holding):
            # One product code plus Chapter 98/99 add-on lines. Kept apart from
            # clean_single so the original held-out test set stays identical.
            status = "clean_primary"
            label = core[0]
        else:
            status = "header_holding_mismatch"
    elif len(header) > 1:
        status = "multi"
    elif len(holding) == 1:
        status = "holding_only"
    leaked = bool(HTS_RE.search(query))
    return {
        "ruling_number": ruling_number,
        "ruling_date": ruling_date,
        "source_url": source_url or f"https://rulings.cbp.gov/ruling/{ruling_number}",
        "status": status,
        "hts": label,
        "hts8": hts8(label) if label else "",
        "header_codes": header,
        "holding_codes": holding,
        "n_header": len(header),
        "n_holding": len(holding),
        "subject": subject,
        "origin": extract_origin(subject),
        "merchandise": merchandise,
        "query": query,
        "query_chars": len(query),
        "answer_leaked": leaked,
        "text_chars": len(text),
    }


def parse_corpus(text_dir: str | Path, metadata: list[dict] | None = None) -> list[dict]:
    text_dir = Path(text_dir)
    meta_by_id = {}
    if metadata:
        for row in metadata:
            num = row.get("rulingNumber") or row.get("ruling_number")
            if num:
                meta_by_id[num] = row
    rows = []
    for path in sorted(text_dir.glob("*.txt")):
        info = meta_by_id.get(path.stem, {})
        text = path.read_text(encoding="utf-8", errors="replace")
        rows.append(
            parse_ruling_text(
                path.stem,
                text,
                ruling_date=(info.get("rulingDate") or info.get("ruling_date") or ""),
                source_url=info.get("source_url") or info.get("url") or "",
            )
        )
    return rows
