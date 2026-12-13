import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

import bench_embeddings as bench
from clause_index import Clause, Span


@patch.dict(os.environ, RAG_RETRIEVAL_MODE="hybrid")
class EmbeddingTests(unittest.TestCase):
    def test_protection_before_and_after_limit(self):
        exact = np.arange(50) == 0
        lexical = np.arange(50) / 50
        dense = -lexical
        order = bench.protected_order(lexical, dense, exact)
        self.assertEqual(len(order), 48)
        self.assertEqual(order[0], 0)
        self.assertEqual(set(order[1:]), set(range(3, 50)))
        self.assertEqual(order[1], 3)  # 55% dense, 45% lexical
        with self.assertRaises(ValueError):
            bench.protected_order(lexical, dense * np.nan, exact)

    def test_matches_original_protected_arm(self):
        docs = pd.DataFrame([dict(id=i, product_name="정기예금" if i < 8 else "저축상품",
                                  title="설명서", category="예금", product_type="예금",
                                  content=f"가입금액 {i}원") for i in range(55)])
        rows = [Clause("가입금액", "가입금액", r.content, (Span(r, 0, len(r.content)),))
                for r in docs.itertuples()]
        case = dict(question="정기예금 최소 가입금액은?", document=4, topic="가입금액", anchors="가입금액 4원")
        vectors = np.arange(55).reshape(-1, 1)
        query = np.ones((1, 1))
        expected = next(bench.dev.run_scope(docs, rows, [case], vectors, vectors,
                                            {case["question"]: query[0]}))["ranks"]["protected"]
        model = Mock()
        model.encode.return_value = query
        with (patch.object(bench.app, "fetch_documents", return_value=docs),
              patch.object(bench, "index", return_value={"p": dict(enumerate(rows))}),
              patch.object(bench.dev, "encode", return_value=vectors),
              patch.object(bench, "cases", return_value=[case.copy() for _ in range(40)])):
            _, actual = bench.measure(model, bench.dev.B, None)
        self.assertEqual({k: actual[0][k] for k in ("rank", "top5")}, expected)

    def test_missing_anchor_and_wrong_id_are_misses(self):
        span = Span(SimpleNamespace(id=3, content="가입기간 1개월 이상"), 0, 20)
        row = Clause("가입기간", "", "", (span,))
        case = dict(topic=row.topic, document=3, anchors="가입기간 1개월이상")
        self.assertEqual(bench.gold_rank([row], case), 1)
        for change in [dict(document=4), dict(topic="가입금액"), dict(anchors="1개월이상 60개월이하")]:
            self.assertIsNone(bench.gold_rank([row], case | change))

    def test_kosimcse_uses_cls_and_only_new_tokens_for_tail(self):
        model = bench.Encoder.__new__(bench.Encoder)
        model.name = "kosimcse"
        model.overlap = 2
        model.session = Mock()
        model.tokenizer = Mock()

        def window(n, *tails):
            return SimpleNamespace(ids=[0] * 6, attention_mask=[1] * 6, overflowing=tails,
                                   special_tokens_mask=[1] + [0] * n + [1] * (5 - n))

        model.tokenizer.encode_batch.return_value = [window(4, window(3)), window(4)]
        hidden = np.full((3, 6, 2), 50, dtype=np.float32)
        hidden[:, 0] = [[1, 0], [0, 1], [0, 2]]
        model.session.run.return_value = [hidden]
        vectors = model.encode(["a", "b"])
        np.testing.assert_allclose(vectors[0], np.array([4, 1]) / np.sqrt(17))
        np.testing.assert_allclose(vectors[1], [0, 1])

    def test_rank_five_inclusive_and_misses_counted(self):
        rows = [dict(rank=r, bank=bench.dev.B, style="spoken", query_ms=1, search_ms=2)
                for r in (5, 6, None)]
        summary = bench.summarize(rows)
        self.assertEqual((summary["hits"], summary["total"]), (1, 3))
        self.assertEqual(summary["by_group"]["spoken"], 1)


if __name__ == "__main__":
    unittest.main()
