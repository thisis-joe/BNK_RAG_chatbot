"""Deterministic checks never confer a semantic pass."""
import math
import re
from decimal import Decimal

from corpus import BANKS, compact


# Parse complete unit-bearing tokens. Never accept 3만원 inside 13만원.
AMOUNT = r"\d+(?:,\d{3})*(?:\.\d+)?"
TOKEN = re.compile(
    rf"(?<![\d.,])({AMOUNT})\s*(억|천만|백만|십만|만|천|백)?\s*"
    r"(퍼센트포인트|퍼센트|%[pP]|%|원|개월|달|년|영업일|일|살|세|계좌|회|번|명|곳)"
)
SCALE = {"억": 10**8, "천만": 10**7, "백만": 10**6, "십만": 10**5,
         "만": 10**4, "천": 1000, "백": 100, "": 1}
ALIASES = {"살": "세", "달": "개월", "번": "회", "퍼센트": "%", "퍼센트포인트": "%p", "%P": "%p"}


def numbers(text):
    text = re.sub(r"(\d+)\s*억\s*(\d+)\s*천만\s*원",
                  lambda m: str(int(m[1])*10000 + int(m[2])*1000) + "만원", text)
    text = re.sub(r"한\s*(계좌|번|달)", r"1\1", text)
    # Expand a shared suffix in ranges, e.g. 1~3년.
    text = re.sub(r"(\d+(?:\.\d+)?)\s*[~∼–-]\s*(\d+(?:\.\d+)?)\s*(만원|개월|세|년|일|%)",
                  r"\1\3 ~ \2\3", text)
    values = set()
    for n, scale, unit in TOKEN.findall(text):
        value = Decimal(n.replace(",", "")) * SCALE[scale]
        if unit == "년" and value < 100:
            unit, value = "개월", value * 12
        values.add((value, ALIASES.get(unit, unit)))
    return values


def natural(n):
    return type(n) is int and n >= 0


def timing(n):
    return type(n) in (float, int) and math.isfinite(n) and n >= 0


def source_match(item, fact):
    return (item.get("documentId") == fact["documentId"] and
            isinstance(item.get("snippet"), str) and fact["quote"] in compact(item["snippet"]))


def inspect_turn(case, turn, row, facts, banks, history_text, trace):
    errors = []
    flags = []
    leaks = []
    response = row.get("response") or {}
    answer = response.get("answer")
    status = response.get("status")
    citations = response.get("citations")
    fault = turn["action"] == "fault"
    bank = turn["bank"]
    if row.get("error") or not timing(row.get("ms")):
        errors.append(row.get("error") or "timing")
    if not isinstance(answer, str) or not answer.strip():
        errors.append("empty_answer")
        answer = ""
    if status not in ("OK", "DIRECT", "CLARIFY", "INSUFFICIENT_EVIDENCE", "FALLBACK", "RECOMMENDATION", "RESET"):
        errors.append("status")
    if status == "FALLBACK" and not fault:
        errors.append("unexpected_fallback")
    if row.get("bank") != bank or row.get("action") != turn["action"]:
        leaks.append("request_scope")
    for other in BANKS:
        if other != bank and other[3:] in compact(answer):
            leaks.append("answer_bank")
    if not isinstance(citations, list) or not all(isinstance(c, dict) for c in citations):
        errors.append("citations_schema")
        citations = []
    expected = {key: facts[key] for key in turn["evidence"]}
    by_id = {f["documentId"]: f for f in expected.values()}
    safe_fault = fault and not citations
    if not expected and citations:
        errors.append("unexpected_citation")
    if safe_fault:
        flags.append("verify_outage_notice_only")
        if numbers(answer):
            errors.append("unsupported_fault_numbers")
    for c in citations:
        doc = c.get("documentId")
        if type(doc) is not int or banks.get(str(doc)) != bank or c.get("institution") != bank:
            leaks.append("citation_scope")
            continue
        if doc not in by_id:
            errors.append("unexpected_id")
            continue
        f = by_id[doc]
        expected_title = re.sub(r" p[0-9]+-[0-9]+$", "", f["title"])
        titles = {f["title"]}
        if "page" in f:
            titles.add(f"{expected_title} · {f['page']}쪽")
        if c.get("productName") != f["product"] or c.get("title") not in titles:
            errors.append("metadata")
        if row.get("downloads", {}).get(str(doc)) != f["sha256"]:
            errors.append("download_hash")
            leaks.append("download_unverified")
        if not isinstance(c.get("snippet"), str):
            errors.append("snippet_type")

    if not safe_fault:
        for key, f in expected.items():
            if not any(source_match(c, f) for c in citations):
                errors.append("clause:" + key)
        found = numbers(answer)
        for n in turn["numbers"]:
            if not numbers(n) or not numbers(n) <= found:
                errors.append("number:" + n)
        allowed = numbers(history_text + "\n" + turn["question"] + "\n" +
                          "\n".join(str(c.get("snippet")) for c in citations))
        for value, unit in sorted(found - allowed):
            flags.append(f"check_number:{value}{unit}")
    if answer.count("?") + answer.count("？") > 1:
        flags.append("multiple_questions")
    if not isinstance(trace, dict):
        trace = {}
    route = trace.get("route")
    calls = trace.get("llm_calls")
    searches = trace.get("search_calls")
    if trace and (trace.get("sessionId") != row.get("sessionId") or trace.get("bank") != bank):
        leaks.append("trace_scope")
    if case["group"] == "talk" and natural(searches) and searches:
        errors.append("unnecessary_search")
    if fault and route is not None and route != "fallback":
        errors.append("outage_not_observed")
    if not fault and route == "fallback":
        errors.append("fallback")
    if route == "generated" and (not natural(calls) or not calls or status in ("DIRECT", "FALLBACK")):
        errors.append("generation_unverified")
    complete = (route in ("rule", "generated", "fallback") and natural(calls) and natural(searches)
                and isinstance(trace.get("stage_ms"), dict) and bool(trace["stage_ms"])
                and all(timing(v) for v in trace["stage_ms"].values()))
    hits = {}
    keys = ["candidates", "excerpts", "bank_top5", "bank_top5_no_direct"]
    if trace.get("product_top5") is not None:
        keys.append("product_top5")
        flags.append("product_restricted_ranking")
    for key in keys:
        ranking = "top5" in key
        items = trace.get(key)
        valid = isinstance(items, list) and (not ranking or len(items) <= 5)
        if valid:
            for item in items:
                if not isinstance(item, dict):
                    valid = False
                    break
                doc = item.get("documentId")
                if (type(doc) is not int or banks.get(str(doc)) != bank
                        or item.get("institution") != bank):
                    leaks.append(key + "_scope")
                if key != "candidates" and not isinstance(item.get("snippet"), str):
                    valid = False
            if case["group"] == "talk" and items:
                errors.append("talk_retrieval")
        if ranking:
            hits[key] = {k: any(source_match(i, f) for i in items) if valid else None
                         for k, f in expected.items() if not fault}
        if not valid:
            complete = False
    if case["group"] == "talk" and numbers(answer):
        flags.append("verify_no_new_financial_facts")
    if not complete:
        flags.append("trace_incomplete")
    stages = []
    if leaks:
        stages.append("isolation")
    if row.get("error"):
        stages.append("transport")
    if False in hits["bank_top5"].values():
        stages.append("retrieval")
    if any(e.startswith(("clause:", "download", "metadata", "unexpected_id")) for e in errors):
        stages.append("evidence")
    if any(e.startswith("number:") for e in errors):
        stages.append("numbers")
    if errors and not stages:
        stages.append("response")
    return dict(stages=stages, errors=sorted(set(errors)), flags=flags, leaks=sorted(set(leaks)), hits=hits,
                trace_complete=complete, route=route, llm_calls=calls, search_calls=searches)
