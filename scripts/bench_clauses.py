"""Read-only experiment D. Run from the repository with PYTHONPATH=rag-service."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from time import perf_counter

import fitz
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

import app
import clauses
from clause_index import index, key
import local_models
from sync_deposits import STORE, chunks


B, K = "BNK부산은행", "BNK경남은행"
# Independent gold. One product/page per question, all anchors required for a hit.
# Including qualifiers prevents a page hit from masquerading as a usable excerpt.
GOLD = {
    (B, "정기예금"): ("1068353db176212445659be7503c818ccea5c765649d6d4806233eb11f261d78", [
        (791, "가입대상 ▣제한없음"), (791, "가입금액 최소100원이상 제한없음"),
        (791, "계약기간 1개월이상~60개월이하 월단위"),
        (792, "기본이율 12개월이상 만기일시지급식 연2.25% 월이자지급식 연2.15% 3년초과기간"),
        (791, "이자지급시기 월이자지급식 만기일시지급식"),
        (792, "중도해지이율 최저이율은0.01% 6개월미만 40% 90% 세전이자금액을초과"),
        (793, "분할인출 나누어인출불가"), (793, "재예치 만기일에재예치가불가"),
        (793, "만기가휴일 직전영업일 일수로계산 계약기간1개월의경우 만기일전일까지해지할경우중도해지로적용"),
        (794, "예금자보호여부 원금과소정의이자 1억원까지 여타보호상품과합산")]),
    (B, "정기적금"): ("7ae3cd5e98c4a298c6b802e02e7d8d2680a3a177aac9ff8201347ddc0c5e6218", [
        (645, "가입대상 ▣제한없음"), (645, "가입금액 100원이상 제한없음"),
        (645, "계약기간 6개월~60개월 월단위"),
        (645, "기본이율 12개월이상24개월미만 연2.70% 실제일반정기적금은6개월이상부터가입가능함"),
        (645, "이자지급시기 만기일시지급식 중도해지요청시"),
        (646, "중도해지이율 최저이율은0.01% 6개월미만 40% 90% 세전이자금액을초과"),
        (647, "분할인출 분할인출은불가"), (647, "재예치 만기일에재예치가불가"),
        (647, "만기가휴일 직전영업일 일수로계산 계약기간6개월의경우 만기일전일까지해지할경우중도해지로적용"),
        (647, "예금자보호여부 원금과소정의이자 1억원까지 여타보호상품과합산")]),
    (K, "정기예금"): ("b1f64a5ba4cedbeb453f9482eb084610f2793e9a70b3b3be2e57865b146c70f8", [
        (1386, "가입대상 제한없음"), (1386, "가입금액 최소100원부터 1원단위 최고가입금액제한없음"),
        (1386, "가입기간 1개월이상5년이내 월단위또는일단위"),
        (1386, "기본이율 연%,세전 만기지급식 월이자지급식 1년이상2.552.45 신규일당시"),
        (1387, "이자지급방법 만기일시지급식 월이자지급식"),
        (1387, "중도해지이율 경과일수/계약일수 최저이율은0.01% 6개월미만50% 11개월이상90%"),
        (1387, "분할해지 만기일전일까지2회이내가능"), (1387, "자동재예치 만기일에자동재예치가불가"),
        (1387, "만기가휴일 전영업일에해지 만기해지로적용 일수로계산"),
        (1388, "예금자보호여부 원금과소정의이자 1억원까지 여타보호상품과합산")]),
    (K, "정기적금"): ("9a8de47d185ceff147aea73e0d7b94695360138d46dccdd95712c73b1879f6b9", [
        (1473, "가입대상 제한없음"), (1473, "가입금액 최소1천원이상 최고가입금액제한없음"),
        (1473, "가입기간 1개월이상,5년이내 월단위"),
        (1473, "기본이율 연%,세전 1년이상~2년미만 연이율 2.25% 신규일당시"),
        (1474, "이자지급방법 만기일시지급식"),
        (1474, "중도해지이율 경과일수/계약일수 최저이율은0.01% 6개월미만50% 11개월이상90%"),
        (1475, "분할해지 불가"), (1475, "자동재예치 만기일에자동재예치가불가"),
        (1475, "만기가휴일 전영업일에해지 만기해지로적용 일수로계산"),
        (1475, "예금자보호여부 원금과소정의이자 1억원까지 여타보호상품과합산")]),
}
QUESTIONS = [
    ("가입대상", "가입대상 제한이 있나요?", "누구나 들 수 있어요?"),
    ("가입금액", "최소 가입금액은?", "얼마부터 넣을 수 있어요?"),
    ("가입기간", "가입기간 범위는?", "얼마나 오래 묶어놔야 해요?"),
    ("기본금리", "12개월 기본금리는?", "딱 일 년 넣으면 기본으로 몇 퍼센트 줘요?"),
    ("이자지급", "이자지급 방법은?", "이자는 언제 받아요?"),
    ("중도해지", "중도해지 이율 산출근거는?", "끝나기 전에 깨면 이자가 어떻게 줄어요?"),
    ("일부 인출", "분할해지 가능한가요?", "중간에 조금만 꺼낼 수 있어요?"),
    ("재예치", "자동재예치 되나요?", "끝나면 알아서 다시 들어가요?"),
    ("휴일 만기", "만기일이 휴일인 경우는?", "끝나는 날 은행이 쉬면 전날 찾아도 돼요?"),
    ("예금자보호", "예금자보호 한도는?", "은행이 잘못되면 얼마까지 돌려받아요?"),
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def contains(text, anchors):
    flat = key(text)
    return all(word in flat for word in anchors.split())


def audit(docs, bank, product, directory):
    sha, locations = GOLD[bank, product]
    pdf = (directory / f"{sha}.pdf").read_bytes()
    if digest(pdf) != sha:
        raise ValueError("PDF version changed")
    parts = {(p, part): body for p, part, body in chunks(pdf)}
    with fitz.open(stream=pdf, filetype="pdf") as source:
        texts = [p.get_text() for p in source]
    for number, (doc, anchors) in enumerate(locations):
        row = docs.loc[docs.id == doc].iloc[0]
        if row.product_name != product or f"[SHA256] {sha}\n" not in row.content:
            raise ValueError(f"DB version changed for {doc}")
        page, part = map(int, re.search(r"p(\d+)-(\d+)$", row.title).groups())
        raw, chunk = texts[page - 1], parts[page, part]
        if not contains(raw, anchors):
            loss = "pdf_text"
        elif not contains(chunk, anchors):
            loss = "chunk"
        elif row.content.split("\n\n", 1)[1] != chunk:
            loss = "db"
        else:
            loss = None
        yield dict(bank=bank, product=product, topic=QUESTIONS[number][0], document=int(doc), anchors=anchors,
                   title=row.title, pdf=sha, page=page, part=part, raw=digest(raw.encode()),
                   chunk=digest(chunk.encode()), lost=loss)


def encode(model, texts, cache):
    name = digest(("\0".join(texts)).encode())
    path = cache / f"{name}.npy" if cache else None
    if path and path.exists():
        return np.load(path, allow_pickle=False)
    # Group short clauses by length so ONNX does not pad all inputs to 256.
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    vectors = np.vstack([model.encode([texts[i] for i in order[k:k + 32]], batch_size=16)
                         for k in range(0, len(texts), 32)])[np.argsort(order)]
    if path:
        np.save(path, vectors)
    return vectors


def ranks(scores, ids, good):
    top = np.argsort(scores)[::-1]
    return dict(rank=next((i for i, j in enumerate(top, 1) if good[j]), None),
                top5=[ids[j] for j in top[:5]])


def run_scope(docs, rows, cases, embeddings, clause_vectors, queries):
    row_texts = [r.search_text() for r in rows]
    pages = list(map(int, docs.id))
    unit_ids = [f"{r.spans[0].row.id}/{r.topic}" for r in rows]
    page_search, unit_search = [TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), max_features=7000)
                                for _ in range(2)]
    page_matrix = page_search.fit_transform(app.build_search_corpus(docs))
    unit_matrix = unit_search.fit_transform(row_texts)
    series = [row for _, row in docs.iterrows()]
    previous_boosts = {}
    for case in cases:
        question, doc, topic = case["question"], case["document"], case["topic"]
        start = perf_counter()
        focus = app.analyze_question(question, docs)
        lexical = (page_matrix @ page_search.transform([question]).T).toarray().flatten()
        dense = np.einsum("ij,j->i", embeddings, queries[question])
        unit_lex = (unit_matrix @ unit_search.transform([question]).T).toarray().flatten()
        unit_dense = np.einsum("ij,j->i", clause_vectors, queries[question])
        if not (np.isfinite(dense).all() and np.isfinite(unit_dense).all()):
            raise ValueError("non-finite embedding scores")
        matches = np.array([p == doc for p in pages])
        units = np.array([r.topic == topic and any(s.row.id == doc for s in r.spans)
                          and contains("".join(s.text for s in r.spans), case["anchors"]) for r in rows])
        explicit = app.condition_terms(question)
        named = focus["products"]
        allowed = docs.product_name.isin(named).to_numpy() if named else np.ones(len(docs), dtype=bool)
        if question not in previous_boosts:
            previous_boosts[question] = np.array([
                app.rerank_score(row, 0., focus) if allowed[i] else 0. for i, row in enumerate(series)])
        boosts = previous_boosts[question]
        hits = np.zeros(len(docs))
        if explicit and docs.product_name.nunique() == 1:
            hits = np.array([sum(t in app.normalize_key(app.strip_import_metadata(body)) for t in explicit)
                             for body in docs.content])
        exact = np.array([r.product in named for r in rows])
        # Protect explicit products before the cold-start cut, without using
        # the annotated topic or inferring a product for anonymous follow-ups.
        rescue = np.argsort(unit_lex + 2 * exact)[::-1][:48]
        protected = app.combine_retrieval_scores(unit_lex[rescue], unit_dense[rescue]) + 2 * exact[rescue]
        result = dict(protected=ranks(protected, [unit_ids[i] for i in rescue], units[rescue]))
        for cap in [False, True]:
            candidates = np.argsort(lexical)[::-1][:48] if cap and len(docs) > 48 else np.arange(len(docs))
            shortlist = np.argsort(unit_lex)[::-1][:48] if cap and len(rows) > 48 else np.arange(len(rows))
            mix = app.combine_retrieval_scores(lexical[candidates], dense[candidates])
            score = .75 * mix + boosts[candidates]
            valid = allowed[candidates] & ((score > 0) | (hits[candidates] > 0))
            current = candidates[valid]
            scores = score[valid] + 10 * hits[current]
            hybrid = app.combine_retrieval_scores(unit_lex[shortlist], unit_dense[shortlist])
            # No oracle topic. Rank the explicitly named product first, then the hybrid score.
            hybrid += 2 * exact[shortlist]
            ranking = {
                "tfidf": ranks(lexical[candidates], [pages[i] for i in candidates], matches[candidates]),
                "e5": ranks(dense[candidates], [pages[i] for i in candidates], matches[candidates]),
                "current": ranks(scores, [pages[i] for i in current], matches[current]),
                "clause": ranks(hybrid, [unit_ids[i] for i in shortlist], units[shortlist]),
            }
            contexts = []
            for i in current[np.argsort(scores)[::-1][:2]]:
                body = app.strip_import_metadata(series[i].content)
                terms = [t for t in focus["terms"] if app.normalize_key(t) != app.normalize_key(series[i].product_name)]
                text = app.short_condition_row(body, explicit) or app.build_text_window(
                    body, explicit + terms + ["상품특징", "가입대상"], 320 if contexts else 620)
                contexts.append((pages[i], text))
            ranking["contexts"] = contexts
            ranking["input"] = any(i == doc and contains(t, case["anchors"]) for i, t in contexts)
            ranking["shortlist"] = [bool(matches[candidates].any()), bool(units[shortlist].any())]
            result["cap48" if cap else "full"] = ranking
        yield dict(case, ranks=result, elapsed_ms=round(1000 * (perf_counter() - start), 2))


def summarize(results):
    counts = defaultdict(lambda: np.zeros(8, dtype=int))
    for row in results:
        for limit in ("full", "cap48"):
            ranking = row["ranks"][limit]
            hits = [int((ranking[m]["rank"] or 9999) <= 5) for m in ("tfidf", "e5", "current", "clause")]
            counts[row["bank"], row["scope"], row["named"], limit] += [
                *hits, ranking["input"], ranking["shortlist"][1],
                (row["ranks"]["protected"]["rank"] or 9999) <= 5, 1]
    print("bank scope named limit tfidf e5 current clause input clause_pool protected N")
    for group, values in sorted(counts.items()):
        print(*group, *values)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf-dir", type=Path, default=STORE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    os.environ["RAG_RETRIEVAL_MODE"] = "hybrid"
    started = perf_counter()
    model = local_models.LocalEmbeddings()
    hashes = [digest((local_models.MODELS / "e5" / f).read_bytes()) for f in ("onnx/model_quantized.onnx", "tokenizer.json")]
    meta = dict(model=hashes, load_seconds=round(perf_counter() - started, 3),
                commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                cached=bool(args.cache), banks={})
    cache = args.cache / digest(str(hashes).encode()) if args.cache else None
    if cache:
        cache.mkdir(exist_ok=True, parents=True)
    results, losses, exploration = [], [], []
    for bank in (B, K):
        docs = app.fetch_documents(bank)
        if not (docs.source == app.LIVE_SOURCE).all() or not (docs.institution == bank).all():
            raise ValueError("unexpected catalog")
        start = perf_counter()
        catalog = index(bank, docs)
        rows = [r for product in catalog.values() for r in product.values()]
        bank_info = dict(pages=len(docs), clauses=len(rows), index_seconds=round(perf_counter() - start, 3),
                         snapshot=digest(docs.to_json(orient="records").encode()))
        meta["banks"][bank] = bank_info
        for slots in (dict(monthly=200000, months=6), dict(lump=1000000, months=12),
                      dict(monthly=2000, months=6), dict(monthly=200000, months=3)):
            selection = clauses.answer(bank, docs, [], ["기본금리"], dict(slots, compare=True), "")
            for citation in selection["citations"]:
                row = docs.loc[docs.id == citation["documentId"]].iloc[0]
                if (citation["institution"] != bank or row.product_name not in selection["products"]
                    or citation["title"] != row.title or citation["snippet"] not in row.content):
                    raise ValueError("unverified selection evidence")
            exploration.append(dict(bank=bank, slots=slots, **selection))
        cases = []
        for product in ("정기예금", "정기적금"):
            for i, gold in enumerate(audit(docs, bank, product, args.pdf_dir)):
                if gold["lost"]:
                    losses.append(gold)
                    continue
                for style, q in zip(("term", "spoken"), QUESTIONS[i][1:], strict=True):
                    for named in (True, False):
                        question = f"{product} {q}" if named else q
                        out = clauses.answer(bank, docs, [product], [gold["topic"]], {"months": 12}, question)
                        cites = [[c["documentId"], c["snippet"]] for c in out["citations"]]
                        covered = any(n == gold["document"] and contains(t, gold["anchors"]) for n, t in cites)
                        cases.append(dict(gold, question=question, style=style, named=named,
                                          id=f"{bank[3]}-{product[-2]}-{i:02}-{style}-{int(named)}",
                                          excerpts=cites, covered=covered, status=out["status"], answer=out["answer"]))
        query_text = sorted({r["question"] for r in cases})
        start = perf_counter()
        queries = dict(zip(query_text, [model.encode(["query: " + t])[0] for t in query_text], strict=True))
        bank_info["query_mean_ms"] = round(1000 * (perf_counter() - start) / len(query_text), 3)
        start = perf_counter()
        page_vectors = encode(model, app.build_embedding_texts(docs), cache)
        bank_info["page_seconds"] = round(perf_counter() - start, 3)
        print(bank, bank_info, flush=True)
        start = perf_counter()
        vectors = encode(model, ["passage: " + r.search_text() for r in rows], cache)
        bank_info["clause_seconds"] = round(perf_counter() - start, 3)
        for product in (None, "정기예금", "정기적금"):
            ix = [i for i, row in enumerate(rows) if not product or row.product == product]
            mask = docs.product_name == product if product else np.ones(len(docs), dtype=bool)
            chosen = [r for r in cases if not product or r["product"] == product]
            scope = "product" if product else "bank"
            for result in run_scope(docs.loc[mask], [rows[i] for i in ix], chosen,
                                    page_vectors[mask], vectors[ix], queries):
                results.append(dict(result, scope=scope))
        print(bank, bank_info, flush=True)
    print("losses", len(losses), "confirmed topic coverage", sum(r["covered"] for r in results), len(results))
    summarize(results)
    args.output.write_text(json.dumps(dict(meta=meta, losses=losses, results=results, exploration=exploration), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
