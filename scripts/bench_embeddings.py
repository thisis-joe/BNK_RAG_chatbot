"""Experiment D follow-up. One process per local ONNX model, named bank-wide cases only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter

import numpy as np
import onnxruntime as ort
from sklearn.feature_extraction.text import TfidfVectorizer
from tokenizers import Tokenizer

import app
import bench_clauses as dev
from clause_index import index
from local_models import LocalEmbeddings


# Same ordered public catalogs as docs/08-retrieval.md. Do not silently shrink the denominator.
SNAPSHOTS = {
    dev.B: "97a2a787c0195767063d39218ceb212af285e8496786c42ba2beab5543454f0c",
    dev.K: "da692294308709678821950b84a77857a43f7f12ae90fb2b3621353ff888eedb",
}
# File name, model SHA-256, tokenizer SHA-256. Only local data files are read.
MODELS = {
    "e5": ("model_quantized.onnx", "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
           "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
    "kosimcse": ("model_quantized.onnx", "fdfd84a4c7c74f47776fbd3da5c7009e99db5f4e0c2d69a856ce8198e04e8e14",
                 "d607daae73f6a05440b09833097b34c3f6eea3a53d6ab010a6c0c07081f0a5ab"),
    "minilm": ("model_qint8_arm64.onnx", "783fea82d71a58179b830a4dbd2d58447e640609e98eedf9ffa12622d375a672",
               "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8"),
}


def checked_files(name, directory):
    filename, model_sha, tokenizer_sha = MODELS[name]
    model, tokenizer = directory / "onnx" / filename, directory / "tokenizer.json"
    for path, expected in ((model, model_sha), (tokenizer, tokenizer_sha)):
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != expected:
                raise ValueError(f"SHA-256 mismatch: {path}")
    return model, tokenizer


class Encoder(LocalEmbeddings):
    def __init__(self, name, model, tokenizer):
        self.name = name
        self.tokenizer = Tokenizer.from_file(str(tokenizer))
        self.tokenizer.enable_truncation(max_length=self.max_tokens, stride=self.overlap)
        self.tokenizer.enable_padding(pad_id=1, pad_token="[PAD]" if name == "kosimcse" else "<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        self.session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])

    def encode(self, texts, batch_size=8):
        if self.name != "kosimcse":
            return super().encode(texts, batch_size=batch_size)

        # KoSimCSE uses CLS instead of masked mean and has no token_type_ids input.
        # Aggregate overlapping windows by new token count as in LocalEmbeddings.
        encoded = self.tokenizer.encode_batch(texts)
        windows = [w for item in encoded for w in [item, *item.overflowing]]
        vectors = []
        for start in range(0, len(windows), batch_size):
            batch = windows[start:start + batch_size]
            inputs = {"input_ids": np.array([w.ids for w in batch], dtype=np.int64),
                      "attention_mask": np.array([w.attention_mask for w in batch], dtype=np.int64)}
            vectors.append(self.session.run(None, inputs)[0][:, 0, :].copy())
        counts = np.array([1 + len(item.overflowing) for item in encoded])
        starts = np.cumsum(counts) - counts
        weights = np.array([w.special_tokens_mask.count(0) for w in windows], dtype=np.float32)
        weights -= self.overlap
        weights[starts] += self.overlap
        sums = np.add.reduceat(np.vstack(vectors) * np.maximum(weights, 1)[:, None], starts, axis=0)
        return sums / np.maximum(np.linalg.norm(sums, axis=1, keepdims=True), 1e-9)


def cases(docs, bank, directory):
    if dev.digest(docs.to_json(orient="records").encode()) != SNAPSHOTS[bank]:
        raise ValueError(f"changed catalog: {bank}")
    for product in ("정기예금", "정기적금"):
        for i, gold in enumerate(dev.audit(docs, bank, product, directory)):
            if gold["lost"]:
                raise ValueError(f"lost evidence: {gold['document']} {gold['lost']}")
            for style, question in zip(("term", "spoken"), dev.QUESTIONS[i][1:], strict=True):
                yield dict(gold, id=f"{bank[3]}-{product[-2]}-{i:02}-{style}-1",
                           style=style, question=f"{product} {question}")


def protected_order(lexical, dense, exact):
    """Replicate run_scope's protected arm without computing unrelated page rankings."""
    if not np.isfinite(dense).all():
        raise ValueError("non-finite embedding scores")
    selected = np.argsort(lexical + 2 * exact)[::-1][:48]
    scores = app.combine_retrieval_scores(lexical[selected], dense[selected]) + 2 * exact[selected]
    return selected[np.argsort(scores)[::-1]]


def gold_rank(ordered, case):
    for rank, row in enumerate(ordered, 1):
        if (row.topic == case["topic"] and any(s.row.id == case["document"] for s in row.spans)
                and dev.contains("".join(s.text for s in row.spans), case["anchors"])):
            return rank
    return None


def measure(model, bank, directory):
    docs = app.fetch_documents(bank)
    questions = list(cases(docs, bank, directory))
    if len(questions) != 40:
        raise ValueError(f"expected 40 questions: {bank}")
    start = perf_counter()
    rows = [r for product in index(bank, docs).values() for r in product.values()]
    texts = [r.search_text() for r in rows]
    search = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), max_features=7000)
    matrix = search.fit_transform(texts)
    ready = perf_counter()
    passages = ["passage: " + t for t in texts] if model.name == "e5" else texts
    vectors = dev.encode(model, passages, cache=None)
    info = dict(snapshot=SNAPSHOTS[bank], clauses=len(rows), index_s=ready - start,
                embedding_s=perf_counter() - ready)
    for case in questions:
        question = case["question"]
        start = perf_counter()
        query = model.encode(["query: " + question if model.name == "e5" else question])[0]
        encoded = perf_counter()
        named = app.analyze_question(question, docs)["products"]
        exact = np.array([r.product in named for r in rows])
        lexical = (matrix @ search.transform([question]).T).toarray().flatten()
        dense = np.einsum("ij,j->i", vectors, query)
        order = protected_order(lexical, dense, exact)
        end = perf_counter()
        ordered = [rows[i] for i in order]
        case.update(rank=gold_rank(ordered, case), top5=[f"{r.spans[0].row.id}/{r.topic}" for r in ordered[:5]],
                    query_ms=(encoded - start) * 1000, search_ms=(end - start) * 1000)
    return info, questions


def summarize(rows):
    hits = [r for r in rows if r["rank"] is not None and r["rank"] <= 5]
    counts = {group: sum(r[key] == group for r in hits)
              for key, groups in (("style", ("term", "spoken")), ("bank", SNAPSHOTS)) for group in groups}
    times = {key: np.percentile([r[key] for r in rows], [50, 95]).tolist()
             for key in ("query_ms", "search_ms")}
    return dict(total=len(rows), hits=len(hits), by_group=counts, p50_p95=times)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--pdf-dir", type=Path, default=dev.STORE)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.environ["RAG_RETRIEVAL_MODE"] = "hybrid"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    files = checked_files(args.model, args.model_dir)
    start = perf_counter()
    model = Encoder(args.model, *files)
    meta = dict(load_s=perf_counter() - start, model=args.model, files=MODELS[args.model],
                commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(), banks={})
    results = []
    for bank in SNAPSHOTS:
        info, rows = measure(model, bank, args.pdf_dir)
        meta["banks"][bank] = info
        print(bank, info, flush=True)
        results.extend(rows)
    summary = summarize(results)
    print(args.model, meta["load_s"], summary)
    args.output.write_text(json.dumps(dict(meta=meta, summary=summary, results=results),
                                      ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
