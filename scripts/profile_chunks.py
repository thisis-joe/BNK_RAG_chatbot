"""Read-only profile of the current MySQL corpus against the local E5 tokenizer."""
from tokenizers import Tokenizer
import numpy as np

import app
from local_models import LocalEmbeddings, MODELS


def content_ids(item):
    return [token for token, active, special in zip(item.ids, item.attention_mask, item.special_tokens_mask)
            if active and not special]


def verify_windows(full, encoded, model):
    restored = []
    for i, window in enumerate([encoded, *encoded.overflowing]):
        if len(window.ids) > model.max_tokens:
            raise ValueError("oversized window")
        tokens = content_ids(window)
        if i and restored[-model.overlap:] != tokens[:model.overlap]:
            raise ValueError("invalid overlap")
        restored.extend(tokens[model.overlap:] if i else tokens)
    if restored != content_ids(full):
        raise ValueError("token sequence differs")


def main():
    full = Tokenizer.from_file(str(MODELS / "e5/tokenizer.json"))
    full.no_truncation()
    full.no_padding()
    model = LocalEmbeddings()
    for bank in ("BNK부산은행", "BNK경남은행"):
        docs = app.fetch_documents(bank)
        if docs.empty:
            print(bank, "no documents")
            continue
        chars = docs.content.map(app.strip_import_metadata).str.len()
        texts = app.build_embedding_texts(docs)
        originals = full.encode_batch(texts)
        lengths = np.array([len(t.ids) for t in originals])
        encoded = model.tokenizer.encode_batch(texts)
        for doc_id, original, item in zip(docs.id, originals, encoded, strict=True):
            try:
                verify_windows(original, item, model)
            except ValueError as error:
                raise ValueError(f"{bank} document {doc_id}: {error}") from error
        print(bank, "verified token sequences", len(encoded))
        windows = [1 + len(t.overflowing) for t in encoded]
        digests = docs.content.str.extract(r"\[SHA256\] (\w+)")[0]
        print(bank, "PDF hashes", digests.nunique(), "chunks", len(docs),
              "median chars", chars.median(), "median tokens", np.median(lengths),
              "over 256", int((lengths > 256).sum()), "windows", sum(windows))
        report = docs.assign(chars=chars, tokens=lengths, windows=windows)
        print(report.loc[docs.product_name == "정기예금", ["id", "title", "chars", "tokens", "windows"]].to_string(index=False))
        sample = model.encode(texts[:4])
        print("sample shape", sample.shape, "L2 norms", np.linalg.norm(sample, axis=1).round(5))


if __name__ == "__main__":
    main()
